"""
Finds school-meal (PNAE) purchase calls from São Paulo state in PNCP, the
federal purchasing portal, and joins them with our Querido Diário results.

How to run:     python3 buscar_pncp.py
Shorter run:    python3 buscar_pncp.py --max-seconds 50
Result:         data/chamadas.json       everything, only on this computer
                publico/chamadas.json    open calls, only what the page needs

Progress is saved after every step. If it stops early, run it again to continue.

Important: deadlines on PNCP can be wrong. Always check the official document.
"""

import json
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

import dados_publicos
from limpeza import clean_text

# ---------- Settings (easy to change) ----------
SEARCH_URL = "https://pncp.gov.br/api/search/"           # the website's own search
CALL_URL = "https://pncp.gov.br/api/consulta/v1/orgaos"  # official: details of a call
FILES_URL = "https://pncp.gov.br/api/pncp/v1/orgaos"     # official: items and documents
PAGE_URL = "https://pncp.gov.br/app/editais"             # page for people to open

STATE = "SP"
PHRASES = [
    "agricultura familiar",
    "agricultura familiar PNAE",
    "agricultura familiar alimentação escolar",
    "agricultura familiar merenda",
    "agricultor familiar",
    "empreendedor familiar rural",
]
PAGE_SIZE = 100

REQUEST_TIMEOUT = 20          # seconds without an answer before giving up
SECONDS_BETWEEN_REQUESTS = 3
RETRIES = 2                   # extra tries after the first one fails
BUSY_WAITS = [15, 30]         # waits after "too many requests" (error 429)
MAX_SKIPPED_IN_A_ROW = 3      # then PNCP is probably down, so we stop
MAX_RUN_SECONDS = 600         # total time limit; change it with --max-seconds

DATA_FOLDER = Path(__file__).parent / "data"
OUTPUT_FILE = DATA_FOLDER / "chamadas.json"
NOTES_FILE = Path(__file__).parent / "avisos.json"  # our texts and what we read in the documents
DAYS_TO_TRUST = 30  # for open calls with no closing date anywhere
PROGRESS_FILE = DATA_FOLDER / "pncp_progress.json"
GAZETTE_FILE = DATA_FOLDER / "chamadas_sp.json"  # made by buscar_chamadas.py

# How a run ended. The daily job reads these numbers (1 is what Python uses for a crash)
COMPLETE, PARTIAL, NOTHING = 0, 2, 3

BRASILIA = timezone(timedelta(hours=-3))  # São Paulo time
WARNING = "Confirme o prazo no documento oficial."


class SkipItem(Exception):
    """One request failed too many times: skip it and go on."""


class NotFound(SkipItem):
    """PNCP answered that this address does not exist (error 404)."""


class StopRun(Exception):
    """Time is over or PNCP is down: save and stop."""


# ---------- Files ----------
def load_json(path, default):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def save_json(path, data):
    """Write to a temporary file first, so a crash never leaves a broken file."""
    path.parent.mkdir(exist_ok=True)
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


# ---------- Talking to PNCP ----------
class Client:
    """Makes requests slowly and stops when the time is over."""

    def __init__(self, max_seconds):
        self.end = time.monotonic() + max_seconds
        self.last_request = None

    def wait(self, seconds):
        # Never start a wait or a request that could pass the time limit
        if time.monotonic() + seconds + REQUEST_TIMEOUT > self.end:
            raise StopRun("Time limit reached.")
        time.sleep(seconds)

    def get(self, url, parameters=None):
        """Ask for one address. Tries up to 3 times, then raises SkipItem."""
        if parameters:
            url += "?" + urllib.parse.urlencode(parameters)
        for attempt in range(1 + RETRIES):
            self.wait(SECONDS_BETWEEN_REQUESTS if self.last_request else 0)
            self.last_request = time.monotonic()
            try:
                return self.download(url)
            except (OSError, ValueError) as error:  # includes timeouts and HTTP errors
                problem = str(error)
                print(f"    Try {attempt + 1} failed: {problem}")
                if isinstance(error, urllib.error.HTTPError) and error.code == 404:
                    raise NotFound(problem)  # asking again would give the same answer
                busy = isinstance(error, urllib.error.HTTPError) and error.code == 429
                if busy and attempt < RETRIES:
                    asked = error.headers.get("Retry-After", "") if error.headers else ""
                    self.wait(int(asked) if asked.isdigit() else BUSY_WAITS[attempt])
        raise SkipItem(problem)

    def download(self, url):
        request = urllib.request.Request(url, headers={"User-Agent": "python-script"})
        with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
            body = response.read()
        return json.loads(body) if body else []


# ---------- Understanding the texts ----------
def simple(text):
    """Lower case and no accents, to compare words easily."""
    text = unicodedata.normalize("NFD", text or "")
    return "".join(c for c in text if unicodedata.category(c) != "Mn").lower()


def is_school_meal_call(text):
    """True if the text mentions family farming AND school meals."""
    text = simple(text)
    farming = re.search(r"(agricult\w*|empreendedor\w*)\s+familiar", text)
    school = re.search(r"pnae|escola|merenda|11\.947|rede (municipal|publica) de ensino", text)
    return bool(farming and school)


def call_numbers(text):
    """Find numbers of calls: 'Chamada Pública nº 003/2026' gives {'3/2026'}."""
    pattern = (r"(?:chamada|chamamento)(?:\s+public[ao])?(?:\s+eletronic[ao])?"
               r"[\s:.\-–]*(?:n\s?[.ºo°]*\s?[.:]*)?\s*(\d{1,4})\s*[/\-_ ]\s*(20\d{2}|\d{2})(?!\d)")
    # 'nº' loses its accent mark in simple(), so it can appear as 'nº' or 'no'
    found = re.findall(pattern, simple(text))
    return {f"{int(n)}/{year if len(year) == 4 else '20' + year}" for n, year in found}


def parse_time(text):
    """Turn PNCP's date text into a date with São Paulo time, or None."""
    try:
        moment = datetime.fromisoformat(text[:19])
    except (TypeError, ValueError):
        return None
    return moment.replace(tzinfo=BRASILIA)


def find_status(deadline, published, situation, now):
    """Return (status, reason). Status is open, closed or unclear."""
    if re.search(r"revogad|anulad|cancelad", simple(situation)):
        return "closed", f"PNCP: {situation}"
    if "suspens" in simple(situation):
        return "unclear", f"PNCP: {situation}"
    end, start = parse_time(deadline), parse_time(published)
    if end is None:
        return "unclear", "no deadline found"
    if start and end.date() < start.date():
        return "unclear", "deadline is earlier than the publication date"
    if end <= now:
        return "closed", "deadline has passed"
    if end.date() == now.date() and (end.hour, end.minute) == (23, 59):
        return "open", "ends today at 23:59, but the real time can be earlier"
    return "open", "deadline is in the future"


def is_reviewed(check, record):
    """True if the document was read and PNCP has not changed the deadline since then."""
    return bool(check) and record["deadline"] == check["pncp_deadline"]


def call_status(check, record, now):
    """Return (status, reason). 'check' is what we read in the document, or None."""
    from_pncp = find_status(record["deadline"], record["published"], record["situation"], now)
    # News from PNCP can be more recent than our reading, so it comes first
    stopped = re.search(r"revogad|anulad|cancelad|suspens", simple(record["situation"]))
    if stopped or not is_reviewed(check, record):
        return from_pncp
    reason = f"from the document, read on {check['read_on']}"
    if check["status"] != "open":
        return check["status"], reason

    # An open call closes when its deadline passes. The document's date is better than PNCP's
    date = re.match(r"(\d{4}-\d{2}-\d{2})(?: (\d{2}:\d{2}))?", check["deadline"])
    if date:
        end = parse_time(f"{date.group(1)}T{date.group(2) or '23:59'}:00")
    else:
        end = parse_time(record["deadline"])
    if end and end <= now:
        return "closed", "deadline has passed"
    # With no date at all, an old reading cannot be trusted forever
    if end is None and now - parse_time(check["read_on"] + "T00:00:00") > timedelta(days=DAYS_TO_TRUST):
        return "unclear", f"no closing date, and the document was read on {check['read_on']}: read it again"
    return "open", reason


def load_checks():
    """What we read in the documents, from avisos.json."""
    notes = load_json(NOTES_FILE, {})
    return {id_: n["document_check"] for id_, n in notes.items() if "document_check" in n}


# ---------- Building one record ----------
def call_id(item_url):
    """'/compras/CNPJ/2026/68' becomes 'CNPJ/2026/68'."""
    return item_url.replace("/compras/", "").strip("/")


def get_products(client, id_):
    """Get all products, page by page, until no new ones appear."""
    cnpj, year, number = id_.split("/")
    products = {}
    page = 1
    while True:
        items = client.get(f"{FILES_URL}/{cnpj}/compras/{year}/{number}/itens",
                           {"pagina": page, "tamanhoPagina": PAGE_SIZE})
        new = [i for i in items if i["numeroItem"] not in products]
        for item in new:
            products[item["numeroItem"]] = {
                "name": clean_text(item["descricao"])[:300],
                "quantity": item.get("quantidade"),
                "unit": item.get("unidadeMedida"),
                "estimated_unit_price": item.get("valorUnitarioEstimado") or None,
            }
        if not new:
            return list(products.values())
        page += 1


def get_record(client, id_, found):
    """Get everything about one call. Only the fields below are ever saved."""
    cnpj, year, number = id_.split("/")
    path = f"{cnpj}/compras/{year}/{number}"
    details = client.get(f"{CALL_URL}/{path}")
    files = client.get(f"{FILES_URL}/{path}/arquivos")
    products = get_products(client, id_)

    # Other files can have farmers' names (results, proposals), so we only count them
    useful = ("edital", "aviso de contratacao", "termo de referencia")
    documents = [f for f in files if simple(f.get("tipoDocumentoNome")).startswith(useful)]

    object_ = clean_text(details["objetoCompra"])
    numbers = call_numbers(object_)
    for document in documents:
        numbers |= call_numbers(document.get("titulo"))
    title_number = re.search(r"n[ºo°]\s*(\d{1,4})(?:/(\d{4}))?(?!\d)", found["title"])
    if title_number and "chamamento" in simple(found["title"]):
        numbers.add(f"{int(title_number.group(1))}/{title_number.group(2) or year}")

    return {
        "id": id_,
        "city": found["city"],
        "city_code": found["city_code"],
        "title": found["title"],
        "call_numbers": sorted(numbers),
        "object": object_,
        "published": details.get("dataPublicacaoPncp"),
        "deadline": details.get("dataEncerramentoProposta"),
        "situation": details.get("situacaoCompraNome"),
        "products": products,
        "documents": [{"title": clean_text(f.get("titulo")),
                       "link": f"{FILES_URL}/{path}/arquivos/{f['sequencialDocumento']}"}
                      for f in documents],
        "other_documents": len(files) - len(documents),
        "pncp_link": f"{PAGE_URL}/{id_}",
        "gazette_links": [],
        "possible_duplicates": [],
        "warning": WARNING,
    }


# ---------- Querido Diário ----------
def gazette_calls():
    """Read our gazette results and group them by city and call number."""
    calls = {}
    for gazette in load_json(GAZETTE_FILE, []):
        for excerpt in gazette["excerpts"]:
            if not is_school_meal_call(excerpt):
                continue
            for number in call_numbers(excerpt):
                id_ = f"QD/{gazette['city_code']}/{number}"
                call = calls.setdefault(id_, {
                    "id": id_, "city": gazette["city"], "city_code": gazette["city_code"],
                    "call_numbers": [number], "published": gazette["date"], "deadline": None,
                    "situation": None, "products": [], "documents": [], "pncp_link": None,
                    "gazette_links": [], "possible_duplicates": [], "warning": WARNING,
                })
                call["published"] = min(call["published"], gazette["date"])
                if gazette["pdf_link"] not in call["gazette_links"]:
                    call["gazette_links"].append(gazette["pdf_link"])
    return calls


def join_sources(saved, gazettes):
    """Join PNCP and gazette records that have the same city, year and number."""
    records = {id_: dict(r, gazette_links=[], possible_duplicates=[])
               for id_, r in saved.items() if not id_.startswith("QD/")}
    pncp = list(records.values())
    for id_, gazette in gazettes.items():
        same_city = [r for r in pncp if r["city_code"] == gazette["city_code"]]
        matches = [r for r in same_city if set(r["call_numbers"]) & set(gazette["call_numbers"])]
        if len(matches) == 1:  # sure: one record with both links
            links = matches[0]["gazette_links"]
            links += [link for link in gazette["gazette_links"] if link not in links]
        else:                  # not sure: keep both and show the doubt
            records[id_] = dict(gazette, possible_duplicates=[r["id"] for r in same_city])
            for record in same_city:
                record["possible_duplicates"].append(id_)
    return records


def save_records(saved, now):
    """Join the sources, calculate each status again and save everything."""
    gazettes = gazette_calls()
    records = join_sources(saved, gazettes)
    if not gazettes:  # the daily job has no gazette results: keep the calls we already know
        records.update({id_: r for id_, r in saved.items() if id_.startswith("QD/")})
    checks = load_checks()
    for id_, record in records.items():
        record["status"], record["status_reason"] = call_status(checks.get(id_), record, now)
    save_json(OUTPUT_FILE, records)
    return records


# ---------- The steps ----------
def new_progress(now):
    return {"started": now.isoformat(), "pages_done": [], "searches_done": [],
            "found": {}, "details_done": [], "not_school_meals": {}}


def remember(progress, item):
    """Keep a search result if it is a school-meal call."""
    id_ = call_id(item["item_url"])
    summary = {"city": item["municipio_nome"], "city_code": item["codigo_ibge"],
               "title": clean_text(item["title"])}
    if is_school_meal_call(item["description"]):
        progress["found"][id_] = summary
    else:
        progress["not_school_meals"][id_] = summary


def search(client, phrase, page, status):
    return client.get(SEARCH_URL, {
        "q": phrase, "tipos_documento": "edital", "ordenacao": "-data", "pagina": page,
        "tam_pagina": PAGE_SIZE, "ufs": STATE, "status": status})


def run_steps(client, progress, saved, now):
    """Do everything that is still missing. Returns the skipped things."""
    skipped = []
    not_ready = []
    in_a_row = 0

    def attempt(name, action):
        """Run one step. Save if it works, skip it if it fails."""
        nonlocal in_a_row
        print(f"  {name}")
        try:
            action()
        except (SkipItem, KeyError, TypeError) as error:
            skipped.append(name)
            in_a_row += 1
            print(f"    Skipped: {error}")
            if in_a_row == MAX_SKIPPED_IN_A_ROW:
                raise StopRun("PNCP is not answering well.")
            return False
        in_a_row = 0
        save_json(PROGRESS_FILE, progress)
        return True

    try:
        # Step 1: calls that are accepting proposals now
        for phrase in PHRASES:
            page = 1
            while phrase not in progress["searches_done"]:
                key = f"{phrase}|{page}"
                if key not in progress["pages_done"]:
                    def one_page():
                        answer = search(client, phrase, page, "recebendo_proposta")
                        for item in answer["items"]:
                            remember(progress, item)
                        progress["pages_done"].append(key)
                        if page * PAGE_SIZE >= answer["total"]:
                            progress["searches_done"].append(phrase)
                    if not attempt(f"Search '{phrase}', page {page}", one_page):
                        break
                page += 1

        # Step 2: look in PNCP for the calls we know from the gazettes
        known = {}
        for call in gazette_calls().values():
            known.setdefault((call["city"], call["city_code"]), set()).update(call["call_numbers"])
        for (city, code), numbers in sorted(known.items()):
            key = f"city|{code}"
            if key in progress["searches_done"]:
                continue

            def one_city():
                answer = search(client, f"{city} agricultura familiar", 1, "todos")
                for item in (answer["items"] if answer else []):
                    number = re.search(r"n[ºo°]\s*(\d{1,4})(?:/(\d{4}))?(?!\d)", item["title"])
                    if item["codigo_ibge"] == code and number:
                        if f"{int(number.group(1))}/{number.group(2) or item['ano']}" in numbers:
                            remember(progress, item)
                progress["searches_done"].append(key)
            attempt(f"Look for {city} in PNCP", one_city)

        # Step 3: details of each call, and of saved calls that were not closed
        todo = dict(progress["found"])
        for id_, record in saved.items():
            if record["status"] != "closed" and not id_.startswith("QD/"):
                todo.setdefault(id_, record)
        for id_, found in todo.items():
            if id_ in progress["details_done"]:
                continue

            def one_call():
                try:
                    saved[id_] = get_record(client, id_, found)
                except NotFound:
                    # A new call can take hours to appear in PNCP's details. The next run tries again
                    print("    Not in PNCP's details yet.")
                    not_ready.append(f"{found['city']} ({id_})")
                    return
                save_records(saved, now)
                progress["details_done"].append(id_)
            attempt(f"Details of {found['city']} ({id_})", one_call)
    except StopRun as reason:
        print(f"Stopping: {reason}")
        skipped.append("the steps that are still missing")
    if not_ready:
        print(f"Waiting for PNCP: {', '.join(not_ready)}")
        if not progress["details_done"]:  # not even one worked: the problem is not the calls
            skipped.append("the details of all calls")
    return skipped


def print_summary(records, progress):
    def nearest(record):
        return record["deadline"] or "9999"
    for status in ("open", "unclear", "closed"):
        group = sorted((r for r in records.values() if r["status"] == status), key=nearest)
        print(f"\n===== {status.upper()}: {len(group)} =====")
        for r in group:
            deadline = (r["deadline"] or "unknown")[:16].replace("T", " ")
            print(f"{r['city']} {', '.join(r['call_numbers'])} | deadline: {deadline} | "
                  f"{len(r['products'])} products | {r['status_reason']}")
            print(f"  {r['pncp_link'] or r.get('document_link') or r['gazette_links'][0]}")
    both = sum(1 for r in records.values() if r["pncp_link"] and r["gazette_links"])
    print(f"\nIn both PNCP and Querido Diário: {both}")
    ignored = [f"{x['city']} ({id_})" for id_, x in progress["not_school_meals"].items()]
    print(f"Ignored, not school meals: {', '.join(ignored) or 'none'}")
    print(WARNING)


def publish(records, now):
    """Save the public file, unless too many calls disappeared at once."""
    checks = load_checks()
    expected = [id_ for id_, r in dados_publicos.load_public().items()
                if call_status(checks.get(id_), r, now)[0] == "open"]
    still_open = [id_ for id_ in expected if id_ in records and records[id_]["status"] == "open"]
    if len(still_open) < len(expected) / 2:
        raise RuntimeError(f"Only {len(still_open)} of {len(expected)} calls are still open. "
                           "PNCP may have a problem, so nothing was published.")
    dados_publicos.save_public(records)


def main():
    """Returns COMPLETE, PARTIAL (some search pages worked) or NOTHING (none worked)."""
    max_seconds = MAX_RUN_SECONDS
    if "--max-seconds" in sys.argv:
        max_seconds = int(sys.argv[sys.argv.index("--max-seconds") + 1])

    now = datetime.now(BRASILIA)
    progress = load_json(PROGRESS_FILE, None)
    if progress is None or now - datetime.fromisoformat(progress["started"]) > timedelta(days=1):
        progress = new_progress(now)  # nothing to continue, or it is too old
    else:
        print("Continuing the last run.")

    # Start from the public file. Our private file, if it exists, has more details
    saved = {id_: dados_publicos.from_public(r) for id_, r in dados_publicos.load_public().items()}
    saved.update(load_json(OUTPUT_FILE, {}))
    skipped = run_steps(Client(max_seconds), progress, saved, now)
    records = save_records(saved, now)
    print_summary(records, progress)

    if skipped:
        # Publish what worked. Calls we already knew stay in the list until their deadline
        some_worked = bool(progress["pages_done"])
        if some_worked:
            publish(records, now)
        print(f"INCOMPLETE. Missing: {'; '.join(skipped)}. Run again to continue.")
        return PARTIAL if some_worked else NOTHING
    publish(records, now)
    PROGRESS_FILE.unlink(missing_ok=True)  # finished: next run starts again
    print("COMPLETE.")
    return COMPLETE


if __name__ == "__main__":
    sys.exit(main())
