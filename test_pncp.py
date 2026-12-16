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
        self.assertEqual(status("2026-12-16T23:59:59"), "unclear")
        self.assertEqual(status(None), "unclear")
        self.assertEqual(status("2026-08-17T08:30:00"), "unclear")
        self.assertEqual(status("2027-01-01T09:00:00", situation="Revogada"), "closed")
        self.assertEqual(status("2027-01-01T09:00:00", situation="Suspensa"), "unclear")

    def test_status_from_document(self):
        pncp = "2026-12-23T09:00:00"

        def status(found, deadline, record_deadline=pncp, read_deadline=pncp,
                   situation="Divulgada no PNCP", now=NOW):
            check = {"status": found, "status_reason": "from the document", "deadline": deadline,
                     "pncp_deadline": read_deadline, "read_on": "2026-12-16"}
            record = {"deadline": record_deadline, "published": "2026-12-01T10:00:00",
                      "situation": situation}
            return b.status_from_document(check, record, now)[0]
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
        # News from PNCP
        self.assertEqual(status("closed", "2026-01-23 09:00", "2027-03-01T09:00:00"), "unclear")
        self.assertEqual(status("open", "2027-01-01 09:00", situation="Revogada"), "closed")
        self.assertEqual(status("open", "2027-01-01 09:00", situation="Suspensa"), "unclear")

    def test_document_status_survives_a_new_save(self):
        folder = Path(tempfile.mkdtemp())
        record = {"id": "A", "city_code": "1", "call_numbers": [], "deadline": "2026-12-23T09:00:00",
                  "published": "2026-01-29T09:00:00", "situation": "Divulgada no PNCP"}
        check = {"status": "closed", "status_reason": "from the document", "read_on": "2026-12-16",
                 "deadline": "2026-01-23 09:00", "pncp_deadline": "2026-12-23T09:00:00"}
        with mock.patch.multiple(b, OUTPUT_FILE=folder / "o.json", GAZETTE_FILE=folder / "g.json",
                                 DOCUMENT_FILE=folder / "d.json"):
            self.assertEqual(b.save_records({"A": record}, NOW)["A"]["status"], "open")
            b.save_json(b.DOCUMENT_FILE, {"A": check})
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


class FullRunTests(unittest.TestCase):
    def test_skip_then_resume(self):
        folder = Path(tempfile.mkdtemp())
        broken = {"2"}  # details of call 2 fail in the first run
        asked = []

        def download(client, url):
            asked.append(url)
            if "/search/" in url:
                def item(n):
                    return {"item_url": f"/compras/9/2026/{n}", "municipio_nome": "Cidade",
                            "codigo_ibge": "1", "title": f"Edital de Chamamento Público nº {n}/2026",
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
                    "dataPublicacaoPncp": "2026-12-01T09:00:00", "situacaoCompraNome": "Divulgada"}

        def run():
            asked.clear()
            with contextlib.redirect_stdout(io.StringIO()) as screen:
                b.main()
            return screen.getvalue().strip().splitlines()[-1]

        with mock.patch.multiple(b, OUTPUT_FILE=folder / "o.json", PROGRESS_FILE=folder / "p.json",
                                 GAZETTE_FILE=folder / "g.json", DOCUMENT_FILE=folder / "d.json"), \
                mock.patch.object(b.Client, "download", download), \
                mock.patch.object(b.time, "sleep"), mock.patch.object(b.sys, "argv", ["x"]):
            self.assertIn("INCOMPLETE", run())
            self.assertEqual(list(b.load_json(b.OUTPUT_FILE, {})), ["9/2026/1"])
            broken.clear()
            self.assertEqual(run(), "COMPLETE.")
            self.assertTrue(asked and all("/2026/2" in url for url in asked))  # only call 2
            text = b.OUTPUT_FILE.read_text()
            self.assertEqual(len(b.load_json(b.OUTPUT_FILE, {})), 2)
            self.assertNotIn("123.456", text)
            self.assertNotIn("Ana Silva", text)
            self.assertFalse(b.PROGRESS_FILE.exists())


if __name__ == "__main__":
    unittest.main()
