"""
The public data file: publico/chamadas.json. It has only the open calls.

Only the fields below are copied, and each one must have the exact format we
expect. Free text from PNCP (descriptions, file names) never goes into this
file, because a person's name could be hidden there.
"""

import json
import re
from pathlib import Path

from limpeza import clean_text

PUBLIC_FILE = Path(__file__).parent / "publico" / "chamadas.json"

DATE = r"\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}:\d{2})?"
PNCP_PAGE = r"https://pncp\.gov\.br/app/editais/\d{14}/\d{4}/\d+"
PNCP_FILE = r"https://pncp\.gov\.br/api/pncp/v1/orgaos/\d{14}/compras/\d{4}/\d+/arquivos/\d+"
GAZETTE_FILE = r"https://data\.queridodiario\.ok\.org\.br/\d{7}/\d{4}-\d{2}-\d{2}/[0-9a-f]+\.pdf"
FORMATS = {
    "id": r"\d{14}/\d{4}/\d+|QD/\d{7}/\d+/\d{4}",
    "city": r"[A-Za-zÀ-ÿ' -]{2,40}",
    "city_code": r"\d{7}",
    "published": DATE,
    "deadline": DATE,
    "situation": r"Divulgada no PNCP|Suspensa|Revogada|Anulada",
    "pncp_link": PNCP_PAGE,
    "document_link": f"{PNCP_PAGE}|{PNCP_FILE}|{GAZETTE_FILE}",
}
CAN_BE_EMPTY = ("deadline", "situation", "pncp_link")


def best_link(record):
    """The official document. A corrected version ('retificado') comes first."""
    documents = sorted(record["documents"], key=lambda d: "retificad" not in d["title"].lower())
    if documents:
        return documents[0]["link"]
    return record["pncp_link"] or record["gazette_links"][0]


def to_public(record):
    """Copy only the public fields of one call. Stops if something looks strange."""
    public = {field: record.get(field) for field in FORMATS}
    if not public["document_link"]:
        public["document_link"] = best_link(record)
    for field in ("published", "deadline"):
        public[field] = public[field][:19] if public[field] else None
    for field, value in public.items():
        if value is None and field in CAN_BE_EMPTY:
            continue
        if not re.fullmatch(FORMATS[field], str(value)):
            raise ValueError(f"The field '{field}' of {record['id']} has a strange value. Nothing was published.")
        # Links and ids have long official numbers (CNPJ), and their format was checked above
        if field in ("city", "situation") and clean_text(value) != value:
            raise ValueError(f"Personal data in the field '{field}' of {record['id']}. Nothing was published.")
    return public


def from_public(public):
    """Turn a public record into a full one, so the search can continue from it."""
    return dict(public, status="open", title="", call_numbers=[], products=[], documents=[],
                gazette_links=[], possible_duplicates=[])


def load_public():
    if not PUBLIC_FILE.exists():
        return {}
    return json.loads(PUBLIC_FILE.read_text(encoding="utf-8"))


def save_public(records):
    """Save the open calls. The order is always the same, so git only sees real changes."""
    public = {id_: to_public(r) for id_, r in sorted(records.items()) if r["status"] == "open"}
    PUBLIC_FILE.parent.mkdir(exist_ok=True)
    PUBLIC_FILE.write_text(json.dumps(public, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return public
