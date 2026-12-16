"""
Makes the text of a WhatsApp Channel post: publico/post_whatsapp.txt

How to run:  python3 gerar_post.py              (it does not use the internet)
             python3 gerar_post.py ID [ID ...]  to choose the calls by hand

With new calls (not in the last version saved in git), it writes a post about them.
With no new calls, it writes the last post again, so new texts in avisos.json
(such as the products) also reach the post.
"""

import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import buscar_pncp
import dados_publicos
import gerar_pagina as g

FOLDER = Path(__file__).parent
POST_FILE = FOLDER / "publico" / "post_whatsapp.txt"


def saved_in_git():
    """The open calls in the last commit, to know which ones are new."""
    answer = subprocess.run(["git", "show", "HEAD:publico/chamadas.json"], cwd=FOLDER,
                            capture_output=True, check=True, timeout=20)
    return json.loads(answer.stdout)


def make_post(records, all_notes):
    """Return the text of the post about these calls."""
    if len(records) == 1:
        lines = ["*Nova chamada da merenda escolar em São Paulo*", ""]
    else:
        lines = [f"*{len(records)} novas chamadas da merenda escolar em São Paulo*", ""]
    for record in records:
        notes = all_notes.get(record["id"], {})
        lines += [f"*{record['city']}*",
                  f"Produtos: {notes.get('produtos', 'veja a lista no documento oficial')}",
                  f"Prazo: {g.get_deadline(record, notes)[1]}"]
        if not buscar_pncp.is_reviewed(notes.get("document_check"), record):
            lines.append("Ainda não revisado: confira tudo no documento oficial.")
        lines += [f"{g.PAGE_URL}#{g.anchor(record)}", ""]
    lines += ["Confirme sempre no documento oficial antes de se inscrever.",
              f"Todas as chamadas abertas: {g.PAGE_URL}", "", f"Siga o canal: {g.CHANNEL_URL}"]
    text = "\n".join(lines) + "\n"
    g.check_personal_data(text)
    return text


def update_post(records, before, all_notes, now, chosen=()):
    """Save the post. Returns 'new', 'changed' or 'none'."""
    old_post = POST_FILE.read_text(encoding="utf-8") if POST_FILE.exists() else ""
    is_open = {id_: r for id_, r in records.items() if buscar_pncp.call_status(
        all_notes.get(id_, {}).get("document_check"), r, now)[0] == "open"}
    new = [r for id_, r in is_open.items() if (id_ in chosen if chosen else id_ not in before)]
    # No new calls: find the calls of the last post by the links inside it
    links = old_post.split()
    calls = new or [r for r in is_open.values() if f"{g.PAGE_URL}#{g.anchor(r)}" in links]
    if not calls:
        return "none"
    calls.sort(key=lambda r: (r["deadline"] or "9999", r["id"]))
    post = make_post(calls, all_notes)
    if post == old_post:
        return "none"
    POST_FILE.write_text(post, encoding="utf-8")
    return "new" if new else "changed"


def main():
    notes = json.loads(g.NOTES_FILE.read_text(encoding="utf-8"))
    result = update_post(dados_publicos.load_public(), saved_in_git(), notes,
                         datetime.now(buscar_pncp.BRASILIA), sys.argv[1:])
    print(f"WhatsApp post: {result}")
    if "GITHUB_OUTPUT" in os.environ:  # tells the next steps of the daily job
        with open(os.environ["GITHUB_OUTPUT"], "a") as output:
            output.write(f"post={result}\n")


if __name__ == "__main__":
    main()
