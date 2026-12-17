"""
Tests the page's script in a real browser (Google Chrome or Chromium, without a window).
If the computer has no Chrome, these tests are skipped. They are also skipped in the
daily job on GitHub, so a problem with Chrome there can never stop the page update.

The script asks the time with now(). The tests swap it for a fixed time,
and the page writes what it shows in its title, so the test can read it.
"""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_pagina import call, page, review

CHROME = next((path for path in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                                 shutil.which("google-chrome"), shutil.which("chromium"))
               if path and Path(path).exists()), None)
# Writes the report now and again every second, so a page left open is reported too
REPORT = """<script>function report() { document.title = [...document.querySelectorAll("article")].map(a =>
  a.querySelector("h2").textContent + ":" + (a.hidden ? "hidden" : "shown" + a.querySelector(".falta").textContent))
  .join("|") + "|empty:" + !document.getElementById("vazio").hidden
  + "|closed message:" + !document.getElementById("fechou").hidden; }
report(); setInterval(report, 1000);</script></body>"""

SOON = call(1, "Perto", "2026-12-17T17:00:00")
LATER = call(2, "Longe", "2027-03-01T09:00:00")
NO_END = call(3, "Sem", None)
CALLS = ((SOON, None), (LATER, None), (NO_END, review(NO_END)))


@unittest.skipIf(CHROME is None, "Chrome is not installed")
@unittest.skipIf(os.environ.get("GITHUB_ACTIONS") == "true", "only on our own computers")
class BrowserTests(unittest.TestCase):
    def open_page(self, html, *options, anchor=""):
        """Open the page in Chrome and return the page as Chrome left it."""
        folder = Path(tempfile.mkdtemp())
        (folder / "index.html").write_text(html, encoding="utf-8")
        answer = subprocess.run(
            [CHROME, "--headless=new", "--disable-gpu", "--no-sandbox", f"--user-data-dir={folder / 'chrome'}",
             *options, "--dump-dom", (folder / "index.html").as_uri() + anchor],
            capture_output=True, text=True, timeout=30)
        shutil.rmtree(folder, ignore_errors=True)
        return answer.stdout

    def show(self, moment, anchor="", seconds_open=1):
        """Open the page as if it were 'moment' (São Paulo time), keep it open for some seconds
        (Chrome makes the time pass fast) and return what the page reports."""
        clock = f'const start = Date.now(); function now() {{ return new Date(Date.parse("{moment}-03:00") + Date.now() - start); }}'
        html = page(*CALLS).replace("function now() { return new Date(); }", clock)
        result = self.open_page(html.replace("</body>", REPORT), f"--virtual-time-budget={seconds_open * 1000}",
                                anchor=anchor)
        return result.split("<title>")[1].split("</title>")[0]

    def test_before_the_deadline(self):
        self.assertEqual(self.show("2026-12-17T16:59:00"),
                         "Perto:shown – fecha hoje|Longe:shown|Sem:shown|empty:false|closed message:false")

    def test_after_the_deadline_the_call_is_hidden(self):
        self.assertEqual(self.show("2026-12-17T17:00:00"),
                         "Perto:hidden|Longe:shown|Sem:shown|empty:false|closed message:false")

    def test_page_left_open_changes_by_itself(self):
        self.assertTrue(self.show("2026-12-17T16:59:30", seconds_open=65).startswith("Perto:hidden"))

    def test_without_javascript_every_call_is_shown(self):
        # Without JavaScript, the browser shows the HTML file exactly as it is
        result = page(*CALLS)
        self.assertEqual(result.count("<article"), 3)
        self.assertNotRegex(result, r"<article[^>]*hidden")
        self.assertIn("Prazo: 17/12/2026, às 17:00", result)

    def test_shared_link_to_a_closed_call(self):
        result = self.show("2026-12-17T18:00:00", "#chamada-00000000000001-2026-1")
        self.assertTrue(result.endswith("closed message:true"), result)

    def test_everything_closed(self):
        self.assertEqual(self.show("2031-01-01T10:00:00"),
                         "Perto:hidden|Longe:hidden|Sem:hidden|empty:true|closed message:false")


if __name__ == "__main__":
    unittest.main()
