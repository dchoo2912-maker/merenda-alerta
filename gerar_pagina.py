"""
Makes the public web page (docs/index.html) with the open calls.

How to run:  python3 gerar_pagina.py     (it does not use the internet)
It reads:    publico/chamadas.json  the open calls (made by buscar_pncp.py)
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
from urllib.parse import quote

import buscar_pncp
import dados_publicos
from limpeza import clean_text

FOLDER = Path(__file__).parent
NOTES_FILE = FOLDER / "avisos.json"
TEMPLATE_FILE = FOLDER / "modelo_pagina.html"
PAGE_FILE = FOLDER / "docs" / "index.html"

PAGE_URL = "https://dchoo2912-maker.github.io/merenda-alerta/"
CHANNEL_URL = "https://whatsapp.com/channel/0029VbENBpc0G0XYG9VaL33S"

LABELS = {"credenciamento": "Credenciamento - inscrições contínuas", "prazo": "Prazo único"}
# Used when a new call is open but nobody has written its texts yet
NO_NOTES = {"tipo": None, "produtos": "Veja a lista no documento oficial",
            "confira": "Leia o documento oficial com atenção. Esta chamada foi encontrada automaticamente "
                       "e ninguém leu o documento ainda."}
NOT_REVIEWED = "Ainda não revisado — confira o documento oficial"
DEADLINE_CHANGED = "O prazo mudou no PNCP depois que lemos o documento. Confira a nova data no documento oficial."
DATE_IN_PAGE = r"(Última mudança na lista: )(\d{2}/\d{2}/\d{4})"


def get_deadline(record, notes):
    """Return (date or None, text for the page)."""
    check = notes.get("document_check")
    from_document = check["deadline"] if buscar_pncp.is_reviewed(check, record) else ""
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


def check_personal_data(text):
    """Stop everything if the text has a CPF, email or phone number."""
    text = " ".join(text.split())  # clean_text() also removes extra spaces, so do it first
    if clean_text(text) != text:
        raise ValueError("Found personal data in a public text. Nothing was saved.")


def anchor(record):
    """The name of a call inside the page, used at the end of its link."""
    return "chamada-" + record["id"].replace("/", "-")


def share_text(record, notes):
    """The message that a visitor sends on WhatsApp. Stars make the text bold there."""
    lines = [f"*Chamada da merenda escolar: {record['city']}*", "",
             f"Produtos: {notes.get('produtos', 'veja a lista no documento oficial')}",
             f"Prazo: {get_deadline(record, notes)[1]}", ""]
    if not buscar_pncp.is_reviewed(notes.get("document_check"), record):
        lines.append("Ainda não revisado: confira tudo no documento oficial.")
    lines += ["Confirme no documento oficial antes de se inscrever.",
              f"Veja mais: {PAGE_URL}#{anchor(record)}", "", f"Siga o canal: {CHANNEL_URL}"]
    text = "\n".join(lines)
    check_personal_data(text)
    return text


def make_card(record, notes):
    """The HTML of one call. html.escape() stops data from becoming page code."""
    check = notes.get("document_check")
    reviewed = buscar_pncp.is_reviewed(check, record)
    texts = {**NO_NOTES, **notes}
    if check and not reviewed:
        texts["confira"] = DEADLINE_CHANGED
    end, deadline = get_deadline(record, notes)
    link = record["document_link"]
    e = html.escape
    end_data = f' data-fim="{end.isoformat()}"' if end else ""
    if not end and reviewed:  # no closing date: an old page must not show this call forever
        read_on = buscar_pncp.parse_time(check["read_on"] + "T00:00:00")
        hide_on = read_on + timedelta(days=buscar_pncp.DAYS_TO_TRUST)
        end_data = f' data-esconder="{hide_on.isoformat()}"'
    label = LABELS.get(texts["tipo"])
    label = f'<span class="etiqueta">{label}</span>' if label else ""
    if not reviewed:
        label += f' <span class="etiqueta nova">{NOT_REVIEWED}</span>'
    portal = ""
    if record["pncp_link"] and record["pncp_link"] != link:
        portal = f'\n    <a class="portal" href="{e(record["pncp_link"])}">Ver no portal PNCP</a>'
    # quote() turns accents, spaces and symbols into a format that works inside a link
    share = "https://wa.me/?text=" + quote(share_text(record, notes), safe="")
    return f"""  <article id="{anchor(record)}"{end_data}>
    <span class="etiqueta agora" hidden>Urgente</span> {label}
    <h2>{e(record["city"])}</h2>
    <p class="prazo">Prazo: {e(deadline)}<span class="falta"></span></p>
    <h3>Produtos</h3>
    <p>{e(texts["produtos"])}</p>
    <h3>Confira antes</h3>
    <p>{e(texts["confira"])}</p>
    <a class="botao" href="{e(link)}">Abrir o documento oficial</a>
    <a class="botao compartilhar" href="{e(share)}">Compartilhar no WhatsApp</a>{portal}
  </article>"""


def make_page(records, all_notes, now, date):
    """Return the whole page as text. 'date' is the last day the list changed."""
    open_calls = []
    for record in records.values():
        dados_publicos.to_public(record)  # checks the format of every field again
        check = all_notes.get(record["id"], {}).get("document_check")
        if buscar_pncp.call_status(check, record, now)[0] == "open":
            open_calls.append(record)

    def closes_first(record):  # calls with no closing date go to the end
        notes = all_notes.get(record["id"], {})
        end = get_deadline(record, notes)[0]
        if end is None:  # an estimated date ("ordem") only decides the position in the list
            end = buscar_pncp.parse_time(notes.get("ordem", "") + "T00:00:00")
        return (end is None, end or now, record["city"], record["id"])

    cards = [make_card(r, all_notes.get(r["id"], {})) for r in sorted(open_calls, key=closes_first)]
    page = TEMPLATE_FILE.read_text(encoding="utf-8")
    page = page.replace("{{ATUALIZADO}}", date).replace("{{CANAL}}", CHANNEL_URL).replace("{{CHAMADAS}}", "\n".join(cards))

    # Last check: take out the HTML tags and look for personal data in what people read
    text = html.unescape(re.sub(r"<style>.*?</style>|<script>.*?</script>|<[^>]+>", " ", page, flags=re.S))
    check_personal_data(text)
    return page


def update_page(records, notes, now):
    """Save the page only if something changed. Returns True if it was saved."""
    old_page = PAGE_FILE.read_text(encoding="utf-8") if PAGE_FILE.exists() else ""
    old_date = re.search(DATE_IN_PAGE, old_page)
    # Same date and same content: nothing new, so leave the file alone
    if old_date and make_page(records, notes, now, old_date.group(2)) == old_page:
        return False
    page = make_page(records, notes, now, f"{now:%d/%m/%Y}")
    PAGE_FILE.parent.mkdir(exist_ok=True)
    PAGE_FILE.write_text(page, encoding="utf-8")
    return True


def main():
    now = datetime.now(buscar_pncp.BRASILIA)
    records = dados_publicos.load_public()
    if not records:
        raise SystemExit("There are no calls in publico/chamadas.json. The page was not changed.")
    notes = json.loads(NOTES_FILE.read_text(encoding="utf-8"))
    changed = update_page(records, notes, now)
    print("The page was updated." if changed else "Nothing changed, so the page stays the same.")
    for record in records.values():
        if not buscar_pncp.is_reviewed(notes.get(record["id"], {}).get("document_check"), record):
            print(f"  Not reviewed yet: {record['city']} ({record['id']})")


if __name__ == "__main__":
    main()
