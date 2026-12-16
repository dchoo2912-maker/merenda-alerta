"""Tests of the web page, with fake data. Run: python3 -m unittest"""

import unittest
from datetime import datetime

import buscar_pncp
import gerar_pagina as g

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=buscar_pncp.BRASILIA)
NOTES = {"tipo": "prazo", "produtos": "Banana", "confira": "O horário."}


def call(id_, deadline="2027-01-10T09:00:00", status="open", **more):
    site = "https://pncp.gov.br/"
    return {"id": id_, "city": f"Cidade {id_}", "deadline": deadline, "status": status,
            "documents": [{"title": "Edital", "link": site + id_}], "pncp_link": site + "app",
            "gazette_links": [], **more}


def page(*calls, notes=NOTES):
    return g.make_page({c["id"]: c for c in calls}, {c["id"]: notes for c in calls}, NOW)


class PageTests(unittest.TestCase):
    def test_only_open_calls_sorted_by_deadline(self):
        result = page(call("Sem", None), call("Longe"), call("Perto", "2026-12-17T17:00:00"),
                      call("Fechada", status="closed"), call("Duvida", status="unclear"))
        self.assertLess(result.index("Cidade Perto"), result.index("Cidade Longe"))
        self.assertLess(result.index("Cidade Longe"), result.index("Cidade Sem"))
        self.assertNotIn("Fechada", result)
        self.assertNotIn("Duvida", result)
        self.assertIn("Confirme sempre no documento oficial antes de se inscrever.", result)

    def test_document_deadline_comes_first(self):
        self.assertIn("20/12/2026, às 10:00", page(call("A", document_check={"deadline": "2026-12-20 10:00"})))
        self.assertIn("horário não informado", page(call("A", document_check={"deadline": "2027-12-31 (time not found)"})))
        self.assertIn("segundo o PNCP", page(call("A", document_check={"deadline": "not found"})))

    def test_midnight_is_shown_as_the_day_before(self):
        self.assertIn("até o fim do dia 29/03/2027", page(call("A", "2027-03-30T00:00:00")))

    def test_estimated_date_only_changes_the_position(self):
        calls = [call("Longe", "2030-01-01T09:00:00"), call("Estimada", None)]
        notes = {"Longe": NOTES, "Estimada": dict(NOTES, ordem="2027-11-04", prazo="cerca de novembro")}
        result = g.make_page({c["id"]: c for c in calls}, notes, NOW)
        self.assertLess(result.index("Cidade Estimada"), result.index("Cidade Longe"))
        self.assertNotIn("04/11/2027", result)

    def test_call_without_end_is_hidden_after_30_days(self):
        result = page(call("A", None, document_check={"deadline": "not found", "read_on": "2026-12-16"}))
        self.assertIn('data-esconder="2027-01-15T00:00:00-03:00"', result)

    def test_personal_data_stops_the_page(self):
        for secret in ("123.456.789-00", "ana@exemplo.com.br", "(11) 91234-5678"):
            with self.assertRaises(ValueError):
                page(call("A"), notes=dict(NOTES, confira=f"Fale com {secret}"))

    def test_other_fields_are_never_shown(self):
        self.assertNotIn("Ana Silva", page(call("A", object="Ana Silva", products=[{"name": "Ana Silva"}])))

    def test_strange_text_and_links(self):
        self.assertNotIn("<b>", page(call("A"), notes=dict(NOTES, produtos="<b>Banana</b>")))
        with self.assertRaises(ValueError):
            page(call("A", pncp_link="https://exemplo.com/"))

    def test_corrected_document_is_used(self):
        documents = [{"title": "EDITAL", "link": "https://pncp.gov.br/velho"},
                     {"title": "EDITAL RETIFICADO", "link": "https://pncp.gov.br/novo"}]
        result = page(call("A", documents=documents))
        self.assertIn("/novo", result)
        self.assertNotIn("/velho", result)


if __name__ == "__main__":
    unittest.main()
