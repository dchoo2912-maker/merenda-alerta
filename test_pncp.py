"""Tests with fake data. They never use the internet. Run: python3 -m unittest"""

import contextlib
import io
import tempfile
import unittest
import urllib.error
from datetime import datetime
from pathlib import Path
from unittest import mock

import buscar_pncp as b
import dados_publicos as d
from limpeza import clean_text

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=b.BRASILIA)


class TextTests(unittest.TestCase):
    def test_personal_data_is_removed(self):
        for secret in ["123.456.789-00", "123.***.***-00", "***.456.789-**", "12345678900",
                       "123.456.789 - 00", "ana@exemplo.com.br", "(11) 91234-5678", "(11) 1234 - 5678", "(11)12345678", "(11) 1234-",
                       "RG n.º 33.123.456-7"]:
            result = clean_text(f"Contato {secret} fim")
            self.assertIn("removido", result)
            self.assertNotIn(secret, result)
            self.assertTrue(result.endswith("fim"), result)

    def test_useful_numbers_stay(self):
        text = "CNPJ 46.582.185/0001-90, Chamada 003/2026, Lei 11.947, R$ 1.493.010,22"
        self.assertEqual(clean_text(text), text)

    def test_call_numbers(self):
        for text in ["Chamada Pública nº 003/2026", "CHAMADA PUBLICA N 003 2026",
                     "CHAMAMENTO PÚBLICO N°: 03/2026", "Chamada Publica 03-2026.pdf",
                     "Chamada Pública 03/26", "CHAMADA PÚBLICA Nº03/2026",
                     "Chamada Pública n.º 003/2026"]:
            self.assertEqual(b.call_numbers(text), {"3/2026"}, text)
        self.assertEqual(b.call_numbers("Pregão nº 003/2026"), set())

    def test_status(self):
        def status(deadline, published="2026-12-01T10:00:00", situation="Divulgada no PNCP"):
            return b.find_status(deadline, published, situation, NOW)[0]
        self.assertEqual(status("2026-12-17T09:00:00"), "open")
        self.assertEqual(status("2026-12-16T11:59:00"), "closed")
        self.assertEqual(status("2026-12-16T23:59:59"), "open")
        self.assertEqual(status(None), "unclear")
        self.assertEqual(status("2026-08-17T08:30:00"), "unclear")
        self.assertEqual(status("2027-01-01T09:00:00", situation="Revogada"), "closed")
        self.assertEqual(status("2027-01-01T09:00:00", situation="Suspensa"), "unclear")

    def test_status_from_document(self):
        pncp = "2026-12-23T09:00:00"

        def status(found, deadline, record_deadline=pncp, read_deadline=pncp,
                   situation="Divulgada no PNCP", now=NOW):
            check = {"status": found, "deadline": deadline,
                     "pncp_deadline": read_deadline, "read_on": "2026-12-16"}
            record = {"deadline": record_deadline, "published": "2026-12-01T10:00:00",
                      "situation": situation}
            return b.call_status(check, record, now)[0]
        later = datetime(2027, 2, 1, tzinfo=b.BRASILIA)
        # The document wins, even when PNCP shows a future deadline
        self.assertEqual(status("closed", "2026-01-23 09:00"), "closed")
        self.assertEqual(status("unclear", "not found"), "unclear")
        # An open call closes when its deadline passes
        self.assertEqual(status("open", "2026-12-16 12:01"), "open")
        self.assertEqual(status("open", "2026-12-16 12:00"), "closed")
        self.assertEqual(status("open", "2026-12-16 (time not found)"), "open")
        self.assertEqual(status("open", "2026-12-15 (time not found)"), "closed")
        # No date in the document: use PNCP's date
        self.assertEqual(status("open", "not found"), "open")
        self.assertEqual(status("open", "not found", now=later), "closed")
        # No date anywhere: trust the reading for a while only
        self.assertEqual(status("open", "not found", None, None), "open")
        self.assertEqual(status("open", "not found", None, None, now=later), "unclear")
        # PNCP changed the deadline after our reading: use PNCP again
        self.assertEqual(status("closed", "2026-01-23 09:00", "2027-03-01T09:00:00"), "open")
        self.assertEqual(status("open", "2027-01-01 09:00", situation="Revogada"), "closed")
        self.assertEqual(status("open", "2027-01-01 09:00", situation="Suspensa"), "unclear")

    def test_document_status_survives_a_new_save(self):
        folder = Path(tempfile.mkdtemp())
        record = {"id": "A", "city_code": "1", "call_numbers": [], "deadline": "2026-12-23T09:00:00",
                  "published": "2026-01-29T09:00:00", "situation": "Divulgada no PNCP"}
        check = {"status": "closed", "read_on": "2026-12-16",
                 "deadline": "2026-01-23 09:00", "pncp_deadline": "2026-12-23T09:00:00"}
        with mock.patch.multiple(b, OUTPUT_FILE=folder / "o.json", GAZETTE_FILE=folder / "g.json",
                                 NOTES_FILE=folder / "n.json"):
            self.assertEqual(b.save_records({"A": record}, NOW)["A"]["status"], "open")
            b.save_json(b.NOTES_FILE, {"A": {"document_check": check}})
            b.save_records({"A": record}, NOW)
            self.assertEqual(b.load_json(b.OUTPUT_FILE, {})["A"]["status"], "closed")

    def test_join_sources(self):
        def record(id_, number, links=()):
            return {"id": id_, "city_code": "1", "call_numbers": [number],
                    "gazette_links": list(links), "possible_duplicates": []}
        saved = {"A": record("A", "2/2026")}
        same = b.join_sources(saved, {"QD/1/2/2026": record("QD/1/2/2026", "2/2026", ["link"])})
        self.assertEqual(list(same), ["A"])
        self.assertEqual(same["A"]["gazette_links"], ["link"])
        doubt = b.join_sources(saved, {"QD/1/9/2026": record("QD/1/9/2026", "9/2026", ["link"])})
        self.assertEqual(len(doubt), 2)
        self.assertEqual(doubt["A"]["possible_duplicates"], ["QD/1/9/2026"])


class RequestTests(unittest.TestCase):
    def setUp(self):
        self.waits = []
        for patch in (mock.patch.object(b.time, "sleep", self.waits.append),
                      contextlib.redirect_stdout(io.StringIO())):
            patch.__enter__()
            self.addCleanup(patch.__exit__, None, None, None)

    def test_busy_waits_then_skips(self):
        client = b.Client(1000)
        busy = urllib.error.HTTPError("u", 429, "busy", {}, None)
        client.download = mock.Mock(side_effect=busy)
        with self.assertRaises(b.SkipItem):
            client.get("u")
        self.assertEqual(client.download.call_count, 3)
        self.assertEqual([w for w in self.waits if w > 3], [15, 30])

    def test_time_limit(self):
        client = b.Client(5)  # less than one request could take
        client.download = mock.Mock()
        with self.assertRaises(b.StopRun):
            client.get("u")
        client.download.assert_not_called()


    def test_not_found_is_not_repeated(self):
        client = b.Client(1000)
        client.download = mock.Mock(side_effect=urllib.error.HTTPError("u", 404, "not found", {}, None))
        with self.assertRaises(b.NotFound):
            client.get("u")
        self.assertEqual(client.download.call_count, 1)


class NewCallTests(unittest.TestCase):
    def steps(self, missing):
        """Run the steps with two known calls. 'missing' are the ones PNCP does not have yet."""
        progress = dict(b.new_progress(NOW), searches_done=list(b.PHRASES),
                        found={id_: {"city": id_} for id_ in ("1", "2")})

        def get_record(client, id_, found):
            if id_ in missing:
                raise b.NotFound("404")
            return {"id": id_}
        with mock.patch.object(b, "get_record", get_record), mock.patch.object(b, "save_records"), \
                mock.patch.object(b, "save_json"), mock.patch.object(b, "gazette_calls", return_value={}), \
                contextlib.redirect_stdout(io.StringIO()):
            saved = {}
            return b.run_steps(None, progress, saved, NOW), list(saved)

    def test_new_call_not_ready_does_not_stop_the_others(self):
        self.assertEqual(self.steps({"1"}), ([], ["2"]))

    def test_all_calls_missing_is_a_failure(self):
        skipped, saved = self.steps({"1", "2"})
        self.assertTrue(skipped)


class PartialRunTests(unittest.TestCase):
    """Two calls: one we already know, and a new one that the search can find."""
    KNOWN, NEW = "00000000000009/2026/1", "00000000000009/2026/2"

    def run_main(self, broken_phrases):
        """Run everything with some searches failing. Returns (how it ended, public calls, file changed)."""
        folder = Path(tempfile.mkdtemp())

        def record(id_):
            return {"id": id_, "city": "Cidade", "city_code": "3500001", "call_numbers": [], "products": [],
                    "documents": [], "gazette_links": [], "published": "2026-12-01T09:00:00",
                    "deadline": "2099-01-01T09:00:00", "situation": "Divulgada no PNCP",
                    "pncp_link": f"https://pncp.gov.br/app/editais/{id_}"}

        def search(client, phrase, page, status):
            if phrase in broken_phrases:
                raise b.SkipItem("connection reset")
            return {"total": 1, "items": [{"item_url": f"/compras/{self.NEW}", "municipio_nome": "Cidade",
                                           "codigo_ibge": "3500001", "title": "Edital", "ano": "2026",
                                           "description": "Agricultura Familiar para o PNAE"}]}
        with mock.patch.multiple(b, OUTPUT_FILE=folder / "o.json", PROGRESS_FILE=folder / "p.json",
                                 GAZETTE_FILE=folder / "g.json", NOTES_FILE=folder / "n.json", search=search,
                                 get_record=lambda client, id_, found: record(id_)), \
                mock.patch.object(d, "PUBLIC_FILE", folder / "publico.json"), \
                mock.patch.object(b.sys, "argv", ["x"]), contextlib.redirect_stdout(io.StringIO()):
            d.save_public({self.KNOWN: dict(record(self.KNOWN), status="open")})
            before = d.PUBLIC_FILE.read_text()
            result = b.main()
            return result, list(d.load_public()), d.PUBLIC_FILE.read_text() != before

    def test_some_pages_worked_publishes_them(self):
        # The new call is added and the known one is not lost
        self.assertEqual(self.run_main(b.PHRASES[1:3]), (b.PARTIAL, [self.KNOWN, self.NEW], True))
        # Even when the search has to stop before the details: the known call stays
        self.assertEqual(self.run_main(b.PHRASES[1:]), (b.PARTIAL, [self.KNOWN], False))

    def test_no_page_worked_is_a_failure(self):
        self.assertEqual(self.run_main(b.PHRASES), (b.NOTHING, [self.KNOWN], False))

    def test_everything_worked(self):
        self.assertEqual(self.run_main([]), (b.COMPLETE, [self.KNOWN, self.NEW], True))


class FullRunTests(unittest.TestCase):
    def test_skip_then_resume(self):
        folder = Path(tempfile.mkdtemp())
        broken = {"2"}  # details of call 2 fail in the first run
        asked = []

        def download(client, url):
            asked.append(url)
            if "/search/" in url:
                def item(n):
                    return {"item_url": f"/compras/00000000000009/2026/{n}", "municipio_nome": "Cidade",
                            "codigo_ibge": "3500001", "title": f"Edital de Chamamento Público nº {n}/2026",
                            "description": "Agricultura Familiar para o PNAE", "ano": "2026"}
                return {"total": 2, "items": [item(1), item(2)]}
            number = url.split("/2026/")[1][0]
            if number in broken:
                raise TimeoutError("fake timeout")
            if "/arquivos" in url:
                return [{"titulo": "EDITAL", "tipoDocumentoNome": "Edital", "sequencialDocumento": 1},
                        {"titulo": "Ana Silva", "tipoDocumentoNome": "Outros Documentos",
                         "sequencialDocumento": 2}]
            if "/itens" in url:
                return [{"numeroItem": 1, "descricao": "Banana", "quantidade": 5}]
            return {"objetoCompra": "Agricultura familiar PNAE, CPF 123.456.789-00",
                    "dataEncerramentoProposta": "2099-01-01T09:00:00",
                    "dataPublicacaoPncp": "2026-12-01T09:00:00", "situacaoCompraNome": "Divulgada no PNCP"}

        def run():
            asked.clear()
            with contextlib.redirect_stdout(io.StringIO()) as screen:
                b.main()
            return screen.getvalue().strip().splitlines()[-1]

        with mock.patch.multiple(b, OUTPUT_FILE=folder / "o.json", PROGRESS_FILE=folder / "p.json",
                                 GAZETTE_FILE=folder / "g.json", NOTES_FILE=folder / "n.json"), \
                mock.patch.object(d, "PUBLIC_FILE", folder / "publico.json"), \
                mock.patch.object(b.Client, "download", download), \
                mock.patch.object(b.time, "sleep"), mock.patch.object(b.sys, "argv", ["x"]):
            self.assertIn("INCOMPLETE", run())
            self.assertEqual(list(d.load_public()), ["00000000000009/2026/1"])  # what worked is published
            self.assertEqual(list(b.load_json(b.OUTPUT_FILE, {})), ["00000000000009/2026/1"])
            broken.clear()
            self.assertEqual(run(), "COMPLETE.")
            self.assertTrue(asked and all("/2026/2" in url for url in asked))  # only call 2
            text = b.OUTPUT_FILE.read_text()
            self.assertEqual(len(b.load_json(b.OUTPUT_FILE, {})), 2)
            self.assertNotIn("123.456", text)
            self.assertNotIn("Ana Silva", text)
            self.assertFalse(b.PROGRESS_FILE.exists())
            public = d.PUBLIC_FILE.read_text()
            self.assertEqual(len(d.load_public()), 2)
            for private in ("123.456", "Ana Silva", "Agricultura", "Banana"):
                self.assertNotIn(private, public)

            # The daily job starts without the private file. Same answers, same public file.
            # A call that only exists in a gazette must stay there too
            gazette = {"id": "QD/3500002/24/2026", "city": "Outra", "city_code": "3500002", "pncp_link": None,
                       "published": "2026-12-01", "deadline": None, "situation": None, "status": "open",
                       "document_link": "https://data.queridodiario.ok.org.br/3500002/2026-12-01/ab12.pdf"}
            b.save_json(b.NOTES_FILE, {gazette["id"]: {"document_check": {
                "status": "open", "deadline": "not found", "pncp_deadline": None,
                "read_on": f"{datetime.now(b.BRASILIA):%Y-%m-%d}"}}})
            d.save_public({**{i: dict(r, status="open") for i, r in d.load_public().items()},
                           gazette["id"]: gazette})
            public = d.PUBLIC_FILE.read_text()
            self.assertIn("QD/3500002", public)
            b.OUTPUT_FILE.unlink()
            self.assertEqual(run(), "COMPLETE.")
            self.assertEqual(d.PUBLIC_FILE.read_text(), public)


if __name__ == "__main__":
    unittest.main()
