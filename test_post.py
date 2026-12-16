"""Tests of the WhatsApp messages, with fake data. Run: python3 -m unittest"""

import html
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlsplit

import gerar_pagina as g
import gerar_post as p
from test_pagina import NOW, call, page, review

FIRST, SECOND, THIRD = call(1, "São José & Cia"), call(2, "Cidade Dois"), call(3, "Cidade Três")
CHANNEL = "Siga o canal: https://whatsapp.com/channel/0029VbENBpc0G0XYG9VaL33S"


def by_id(*records):
    return {r["id"]: r for r in records}


class ShareButtonTests(unittest.TestCase):
    def test_link_has_the_whole_message(self):
        record = dict(FIRST, city="São José d'Oeste")
        result = page((record, review(record, "2026-12-20 10:00", produtos="Maçã & pão: 100% #1")))
        link = html.unescape(re.search(r'href="(https://wa\.me/[^"]*)"', result).group(1))
        message = parse_qs(urlsplit(link).query)["text"][0]
        self.assertEqual(message, g.share_text(record, review(record, "2026-12-20 10:00",
                                                              produtos="Maçã & pão: 100% #1")))
        for part in ("São José d'Oeste", "Maçã & pão: 100% #1", "20/12/2026, às 10:00",
                     "Confirme no documento oficial"):
            self.assertIn(part, message)
        self.assertNotIn("Ainda não revisado", message)
        self.assertTrue(message.endswith(CHANNEL))
        # The link in the message points to a card that exists in the page
        name = re.search(r"#(chamada-\S+)", message).group(1)
        self.assertIn(f'<article id="{name}"', result)

    def test_not_reviewed_call_says_so(self):
        message = g.share_text(FIRST, {})
        self.assertIn("Ainda não revisado", message)
        self.assertIn("veja a lista no documento oficial", message)

    def test_personal_data_is_blocked(self):
        for secret in ("123.456.789-00", "ana@exemplo.com.br", "(11) 91234-5678"):
            notes = review(SECOND, produtos=f"Banana, fale com {secret}")
            with self.assertRaises(ValueError):
                g.share_text(SECOND, notes)
            with self.assertRaises(ValueError):
                p.make_post([SECOND], {SECOND["id"]: notes})

    def test_channel_button_is_in_the_page(self):
        self.assertIn(f'href="{g.CHANNEL_URL}">📲 Siga o canal Merenda Alerta SP no WhatsApp</a>',
                      page((SECOND, None)))


class PostTests(unittest.TestCase):
    def setUp(self):
        patch = mock.patch.object(p, "POST_FILE", Path(tempfile.mkdtemp()) / "post.txt")
        patch.start()
        self.addCleanup(patch.stop)

    def update(self, records, before, notes=None, **more):
        return p.update_post(by_id(*records), by_id(*before), notes or {}, NOW, **more)

    def test_only_new_calls_are_in_the_post(self):
        self.assertEqual(self.update([FIRST, SECOND], [FIRST]), "new")
        post = p.POST_FILE.read_text()
        self.assertIn("*Nova chamada", post)
        self.assertIn("Cidade Dois", post)
        self.assertNotIn("São José", post)
        self.assertTrue(post.endswith(CHANNEL + "\n"))

    def test_many_new_calls_in_one_post(self):
        self.update([FIRST, SECOND, THIRD], [FIRST])
        self.assertIn("*2 novas chamadas", p.POST_FILE.read_text())

    def test_nothing_new(self):
        self.assertEqual(self.update([FIRST], [FIRST]), "none")
        self.assertFalse(p.POST_FILE.exists())
        self.update([FIRST, SECOND], [FIRST])
        self.assertEqual(self.update([FIRST, SECOND], [FIRST, SECOND]), "none")
        # A changed deadline in another call, or a closed call, is not new
        self.assertEqual(self.update([dict(FIRST, deadline="2027-03-01T09:00:00")], [FIRST, SECOND]), "none")

    def test_new_products_reach_the_last_post(self):
        self.update([FIRST, SECOND], [FIRST])
        notes = {SECOND["id"]: {"tipo": "prazo", "produtos": "Banana e alface"}}
        self.assertEqual(self.update([FIRST, SECOND], [FIRST, SECOND], notes), "changed")
        post = p.POST_FILE.read_text()
        self.assertIn("Produtos: Banana e alface", post)
        self.assertIn("Ainda não revisado", post)  # products alone do not make it reviewed
        self.assertNotIn("São José", post)

    def test_closed_new_call_is_not_posted(self):
        past = dict(SECOND, deadline="2026-12-16T11:00:00")
        self.assertEqual(self.update([FIRST, past], [FIRST]), "none")

    def test_choose_calls_by_hand(self):
        self.assertEqual(self.update([FIRST, SECOND], [FIRST, SECOND], chosen=[SECOND["id"]]), "new")


if __name__ == "__main__":
    unittest.main()
