"""
Makes the public web page (docs/index.html) with the open calls.

How to run:  python3 gerar_pagina.py     (it does not use the internet)
It reads:    data/chamadas.json     our results
             avisos.json            short texts about each call, written and reviewed by us
             modelo_pagina.html     the design of the page

Personal data: only the few fields used below go to the page, and the script
stops if it finds a CPF, an email or a phone number in the text.
"""

import html
import json
import re
from datetime import datetime, timedelta
from pathlib import Path

import buscar_pncp
from limpeza import clean_text

FOLDER = Path(__file__).parent
NOTES_FILE = FOLDER / "avisos.json"
TEMPLATE_FILE = FOLDER / "modelo_pagina.html"
PAGE_FILE = FOLDER / "docs" / "index.html"

LABELS = {"credenciamento": "Credenciamento - inscrições contínuas", "prazo": "Prazo único"}
OFFICIAL_SITES = ("https://pncp.gov.br/", "https://data.queridodiario.ok.org.br/")
# Used when a new call is open but nobody has written its texts yet
NO_NOTES = {"tipo": None, "produtos": "Veja a lista no documento oficial",
            "confira": "Tudo: ainda não lemos o documento desta chamada."}


def get_deadline(record, notes):
    """Return (date or None, text for the page)."""
    from_document = record.get("document_check", {}).get("deadline", "")
    found = re.match(r"(\d{4}-\d{2}-\d{2})(?: (\d{2}:\d{2}))?", from_document)
    if found:
        end = buscar_pncp.parse_time(f"{found.group(1)}T{found.group(2) or '23:59'}:00")
        if found.group(2):
            return end, f"{end:%d/%m/%Y, às %H:%M}"
        return end, f"{end:%d/%m/%Y} (horário não informado no edital)"
    end = buscar_pncp.parse_time(record["deadline"])
    if end and (end.hour, end.minute) == (0, 0):
        # Midnight confuses people: "30/03 at 00:00" really means the end of 29/03
        return end, f"até o fim do dia {end - timedelta(days=1):%d/%m/%Y} (segundo o PNCP)"
    if end:
        return end, f"{end:%d/%m/%Y, às %H:%M} (segundo o PNCP)"
    return None, notes.get("prazo", "Não encontramos a data final")


def get_link(record):
    """The official document. A corrected version ('retificado') comes first."""
    documents = sorted(record["documents"], key=lambda d: "retificad" not in d["title"].lower())
    if documents:
        return documents[0]["link"]
    return record["pncp_link"] or record["gazette_links"][0]


def make_card(record, notes):
    """The HTML of one call. html.escape() stops data from becoming page code."""
    end, deadline = get_deadline(record, notes)
    link = get_link(record)
    links = [link] + ([record["pncp_link"]] if record["pncp_link"] else [])
    if not all(address.startswith(OFFICIAL_SITES) for address in links):
        raise ValueError(f"This link is not from an official source: {links}")
    e = html.escape
    end_data = f' data-fim="{end.isoformat()}"' if end else ""
    read_on = buscar_pncp.parse_time(record.get("document_check", {}).get("read_on", "") + "T00:00:00")
    if not end and read_on:  # no closing date: an old page must not show this call forever
        hide_on = read_on + timedelta(days=buscar_pncp.DAYS_TO_TRUST)
        end_data = f' data-esconder="{hide_on.isoformat()}"'
    label = LABELS.get(notes["tipo"])
    label = f'<span class="etiqueta">{label}</span>' if label else ""
    portal = ""
    if record["pncp_link"] and record["pncp_link"] != link:
        portal = f'\n    <a class="portal" href="{e(record["pncp_link"])}">Ver no portal PNCP</a>'
    return f"""  <article{end_data}>
    <span class="etiqueta agora" hidden>Urgente</span> {label}
    <h2>{e(record["city"])}</h2>
    <p class="prazo">Prazo: {e(deadline)}<span class="falta"></span></p>
    <h3>Produtos</h3>
    <p>{e(notes["produtos"])}</p>
    <h3>Confira antes</h3>
    <p>{e(notes["confira"])}</p>
    <a class="botao" href="{e(link)}">Abrir o documento oficial</a>{portal}
  </article>"""


def make_page(records, all_notes, now):
    """Return the whole page as text."""
    open_calls = [r for r in records.values() if r["status"] == "open"]

    def closes_first(record):  # calls with no closing date go to the end
        end = get_deadline(record, {})[0]
        if end is None:  # an estimated date ("ordem") only decides the position in the list
            end = buscar_pncp.parse_time(all_notes.get(record["id"], {}).get("ordem", "") + "T00:00:00")
        return (end is None, end or now, record["city"], record["id"])

    cards = [make_card(r, all_notes.get(r["id"], NO_NOTES)) for r in sorted(open_calls, key=closes_first)]
    page = TEMPLATE_FILE.read_text(encoding="utf-8")
    page = page.replace("{{ATUALIZADO}}", f"{now:%d/%m/%Y}").replace("{{CHAMADAS}}", "\n".join(cards))

    # Last check: take out the HTML tags and look for personal data in what people read
    text = html.unescape(re.sub(r"<style>.*?</style>|<script>.*?</script>|<[^>]+>", " ", page, flags=re.S))
    text = " ".join(text.split())  # clean_text() also removes extra spaces, so do it first
    if clean_text(text) != text:
        raise ValueError("Found personal data in the page. Nothing was saved.")
    return page


def main():
    now = datetime.now(buscar_pncp.BRASILIA)
    # Calculate the statuses again, so calls that have closed leave the page
    records = buscar_pncp.save_records(buscar_pncp.load_json(buscar_pncp.OUTPUT_FILE, {}), now)
    notes = json.loads(NOTES_FILE.read_text(encoding="utf-8"))
    page = make_page(records, notes, now)
    PAGE_FILE.parent.mkdir(exist_ok=True)
    PAGE_FILE.write_text(page, encoding="utf-8")
    print(f"Saved {PAGE_FILE} with {page.count('<article')} open calls.")
    for record in records.values():
        if record["status"] == "open" and record["id"] not in notes:
            print(f"  No texts yet in avisos.json: {record['city']} ({record['id']})")


if __name__ == "__main__":
    main()
