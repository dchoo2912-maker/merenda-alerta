"""Tests of the public file and the web page, with fake data. Run: python3 -m unittest"""

import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

import buscar_pncp
import dados_publicos as d
import gerar_pagina as g

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=buscar_pncp.BRASILIA)
SITE = "https://pncp.gov.br/"


def call(number, city, deadline="2027-01-10T09:00:00", **more):
    path = f"00000000000001/2026/{number}"
    return {"id": path, "city": city, "city_code": "3500001", "published": "2026-12-01T09:00:00",
            "deadline": deadline, "situation": "Divulgada no PNCP",
            "pncp_link": SITE + "app/editais/" + path,
            "document_link": f"{SITE}api/pncp/v1/orgaos/00000000000001/compras/2026/{number}/arquivos/1", **more}


def review(record, deadline="not found", status="open", **texts):
    """Our texts and reading of one call, as in avisos.json."""
    return {"tipo": "prazo", "produtos": "Banana", "confira": "O local.", **texts,
            "document_check": {"status": status, "deadline": deadline, "read_on": "2026-12-16",
                               "pncp_deadline": record["deadline"]}}


def page(*pairs, now=NOW):
    """Make a page from (call, notes) pairs. Notes can be None."""
    return g.make_page({c["id"]: c for c, _ in pairs}, {c["id"]: n for c, n in pairs if n}, now, "16/12/2026")


def one(deadline="2027-01-10T09:00:00", read="not found", **texts):
    record = call(1, "Cidade")
    record["deadline"] = deadline
    return page((record, review(record, read, **texts)))


class PublicFileTests(unittest.TestCase):
    def setUp(self):
        folder = Path(tempfile.mkdtemp())
        for patch in (mock.patch.object(d, "PUBLIC_FILE", folder / "publico" / "chamadas.json"),
                      mock.patch.object(buscar_pncp, "NOTES_FILE", folder / "avisos.json")):
            patch.start()
            self.addCleanup(patch.stop)

    def test_only_open_calls_and_public_fields(self):
        d.save_public({"1": call(1, "Aberta", status="open", object="Ana Silva"),
                       "2": call(2, "Fechada", status="closed")})
        self.assertEqual(list(d.load_public()), ["1"])
        self.assertEqual(set(d.load_public()["1"]), set(d.FORMATS))

    def test_strange_values_stop_the_file(self):
        for field, value in (("city", "Ana 123.456.789-00"), ("city", "ana@exemplo.com.br"),
                             ("deadline", "amanhã"), ("situation", "Falar com Ana"),
                             ("document_link", "https://exemplo.com/a.pdf"),
                             ("pncp_link", SITE + "app/editais/Ana")):
            with self.assertRaises(ValueError, msg=value):
                d.to_public(dict(call(1, "Cidade"), **{field: value}))

    def test_corrected_document_comes_first(self):
        record = {"documents": [{"title": "EDITAL", "link": "old"}, {"title": "EDITAL RETIFICADO", "link": "new"}]}
        self.assertEqual(d.best_link(record), "new")

    def test_sudden_drop_stops_everything(self):
        before = {str(n): call(n, "Cidade", status="open") for n in range(1, 5)}
        d.save_public(before)
        old_file = d.PUBLIC_FILE.read_text()
        with self.assertRaises(RuntimeError):
            buscar_pncp.publish({"1": before["1"]}, NOW)
        self.assertEqual(d.PUBLIC_FILE.read_text(), old_file)
        # When the deadlines have passed, leaving the list is normal
        buscar_pncp.publish({}, NOW + timedelta(days=60))
        self.assertEqual(d.load_public(), {})


class PageTests(unittest.TestCase):
    def test_sorted_by_deadline_and_closed_calls_leave(self):
        none, late, soon = call(1, "Sem", None), call(2, "Longe"), call(3, "Perto", "2026-12-17T17:00:00")
        past, closed = call(4, "Passada", "2026-12-16T11:00:00"), call(5, "Fechada")
        pairs = [(none, review(none)), (late, None), (soon, None), (past, None),
                 (closed, review(closed, "2026-01-01 09:00", "closed"))]
        result = page(*pairs)
        self.assertLess(result.index("<h2>Perto"), result.index("<h2>Longe"))
        self.assertLess(result.index("<h2>Longe"), result.index("<h2>Sem"))
        self.assertNotIn("Passada", result)
        self.assertNotIn("Fechada", result)
        self.assertIn("Confirme sempre no documento oficial antes de se inscrever.", result)

    def test_new_calls_are_marked_until_someone_reads_them(self):
        self.assertIn(g.NOT_REVIEWED, page((call(1, "Nova"), None)))
        self.assertNotIn(g.NOT_REVIEWED, one())

    def test_changed_deadline_is_marked_again(self):
        record = call(1, "Cidade")
        notes = review(record, "2027-01-10 09:00")
        result = page((dict(record, deadline="2027-02-20T10:00:00"), notes))
        self.assertIn(g.NOT_REVIEWED, result)
        self.assertIn(g.DEADLINE_CHANGED, result)
        self.assertIn("20/02/2027, às 10:00 (segundo o PNCP)", result)
        self.assertNotIn("10/01/2027", result)

    def test_document_deadline_comes_first(self):
        self.assertIn("20/12/2026, às 10:00<", one(read="2026-12-20 10:00"))
        self.assertIn("horário não informado", one(read="2027-12-31"))
        self.assertIn("segundo o PNCP", one())

    def test_midnight_is_shown_as_the_day_before(self):
        self.assertIn("até o fim do dia 29/03/2027", one("2027-03-30T00:00:00"))

    def test_estimated_date_only_changes_the_position(self):
        late, estimated = call(1, "Longe", "2030-01-01T09:00:00"), call(2, "Estimada", None)
        result = page((late, None), (estimated, review(estimated, ordem="2027-11-04", prazo="cerca de novembro")))
        self.assertLess(result.index("<h2>Estimada"), result.index("<h2>Longe"))
        self.assertNotIn("04/11/2027", result)

    def test_call_without_end_is_hidden_after_30_days(self):
        self.assertIn('data-esconder="2027-01-15T00:00:00-03:00"', one(None))

    def test_personal_data_stops_the_page(self):
        for secret in ("123.456.789-00", "ana@exemplo.com.br", "(11) 91234-5678"):
            with self.assertRaises(ValueError):
                one(confira=f"Fale com {secret}")

    def test_text_cannot_become_page_code(self):
        self.assertNotIn("<b>", one(produtos="<b>Banana</b>"))

    def test_page_is_saved_only_when_something_changed(self):
        record = call(1, "Cidade")
        tomorrow = NOW + timedelta(days=1)
        with mock.patch.object(g, "PAGE_FILE", Path(tempfile.mkdtemp()) / "index.html"):
            self.assertTrue(g.update_page({"1": record}, {}, NOW))
            first = g.PAGE_FILE.read_text()
            self.assertFalse(g.update_page({"1": record}, {}, tomorrow))
            self.assertEqual(g.PAGE_FILE.read_text(), first)
            self.assertTrue(g.update_page({"1": record, "2": call(2, "Nova")}, {}, tomorrow))
            self.assertIn("Última mudança na lista: 17/12/2026", g.PAGE_FILE.read_text())
            # A problem leaves the old page as it was
            second = g.PAGE_FILE.read_text()
            with self.assertRaises(ValueError):
                g.update_page({"1": dict(record, city="ana@exemplo.com.br")}, {}, tomorrow)
            self.assertEqual(g.PAGE_FILE.read_text(), second)


if __name__ == "__main__":
    unittest.main()
