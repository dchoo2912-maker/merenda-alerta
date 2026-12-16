"""
Searches Querido Diário for recent school-meal (PNAE) purchase calls
in cities of São Paulo state.

How to run:     python3 buscar_chamadas.py
Only one page:  python3 buscar_chamadas.py --one-page
Result:         data/chamadas_sp.json

Results are saved after every page. If some pages fail, run the script again:
it only asks for the missing pages. To start over, delete data/progress.json.

Important: each result is a gazette edition that MENTIONS the words we
searched for. It is not always a real, open purchase call.
"""

import json
import signal
import sys
import time
import urllib.parse
import urllib.request
from datetime import date, timedelta
from pathlib import Path

from limpeza import clean_text

# ---------- Settings (easy to change) ----------
API_URL = "https://api.queridodiario.org.br/gazettes"
STATE = "SP"
DAYS_BACK = 60
PAGE_SIZE = 50                # how many results we ask for each time
SECONDS_BETWEEN_REQUESTS = 2  # be polite: at most 30 requests per minute

REQUEST_TIMEOUT = 30          # give up if the server is silent for 30 seconds
RETRIES = 2                   # extra tries after the first one fails
RETRY_PAUSE = 3               # seconds to wait before trying again
MAX_FAILED_IN_A_ROW = 3       # after this many failed pages, the API is probably down
MAX_RUN_SECONDS = 300         # stop the whole script after 5 minutes, whatever happens

DATA_FOLDER = Path(__file__).parent / "data"
OUTPUT_FILE = DATA_FOLDER / "chamadas_sp.json"    # everything we have found
PROGRESS_FILE = DATA_FOLDER / "progress.json"     # which pages are already done

# "..." = exact phrase,  + = AND,  | = OR
# Cities use both names: "chamada pública" and "chamamento público"
SEARCH = (
    '("chamada pública" | "chamamento público")'
    ' + ("agricultura familiar" | "PNAE" | "alimentação escolar")'
)


# ---------- Reading and saving files ----------
def load_json(path, default):
    """Read a JSON file, or return 'default' if it does not exist yet."""
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def save_json(path, data):
    """Write to a temporary file first, so a crash never leaves a broken file."""
    path.parent.mkdir(exist_ok=True)
    temporary = path.with_suffix(".tmp")
    # ensure_ascii=False keeps accents readable (ã, ç, é)
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temporary.replace(path)


def load_progress():
    """Continue an unfinished search, or start a new one."""
    progress = load_json(PROGRESS_FILE, None)
    if progress and progress["search"] == SEARCH and progress["page_size"] == PAGE_SIZE:
        print(f"Continuing: {len(progress['done'])} page(s) already done.")
        return progress
    today = date.today()
    return {
        "search": SEARCH,
        "page_size": PAGE_SIZE,
        "since": (today - timedelta(days=DAYS_BACK)).isoformat(),
        "until": today.isoformat(),
        "total": None,  # we only know the total after the first page that works
        "done": [],     # the pages we have, by how many results come before them
    }


def add_results(gazettes):
    """Add the gazettes of our state to the saved file, without repeating any."""
    by_link = {result["pdf_link"]: result for result in load_json(OUTPUT_FILE, [])}
    for gazette in gazettes:
        if gazette["state_code"] == STATE:  # the API cannot filter by state
            by_link[gazette["url"]] = simplify(gazette)
    newest_first = sorted(by_link.values(), key=lambda r: r["date"], reverse=True)
    save_json(OUTPUT_FILE, newest_first)


def simplify(gazette):
    """Keep only the information we need from one result."""
    return {
        "city": gazette["territory_name"],
        "city_code": gazette["territory_id"],
        "date": gazette["date"],
        # clean_text removes CPF numbers, emails, phones and extra spaces
        "excerpts": [clean_text(text) for text in gazette["excerpts"]],
        "pdf_link": gazette["url"],
        "text_link": gazette["txt_url"],
    }


# ---------- Talking to the API ----------
def get_page(since, until, offset):
    """Ask the API for one page of results. 'offset' = how many to skip."""
    parameters = {
        "querystring": SEARCH,
        "published_since": since,
        "published_until": until,
        "excerpt_size": 500,
        "number_of_excerpts": 3,
        "size": PAGE_SIZE,
        "offset": offset,
        "sort_by": "descending_date",
    }
    # urlencode turns accents, spaces and symbols into a valid web address
    url = API_URL + "?" + urllib.parse.urlencode(parameters)
    request = urllib.request.Request(url, headers={"User-Agent": "python-script"})
    with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
        return json.load(response)


def get_page_with_retries(since, until, offset):
    """Try a page up to 3 times. Returns None if every try fails."""
    for attempt in range(1 + RETRIES):
        if attempt > 0:
            time.sleep(RETRY_PAUSE)
        try:
            return get_page(since, until, offset)
        except (OSError, ValueError) as error:  # timeout, no connection, bad answer
            print(f"  Try {attempt + 1} failed: {error}")
    return None


def download_pages(progress, only_one_page=False):
    """Download the missing pages, saving after each one."""
    failed_in_a_row = 0
    offset = 0
    while progress["total"] is None or offset < progress["total"]:
        if offset in progress["done"]:
            offset += PAGE_SIZE
            continue

        print(f"Asking for results {offset + 1} to {offset + PAGE_SIZE}...")
        page = get_page_with_retries(progress["since"], progress["until"], offset)
        if page is None:
            print("  Skipped this page.")
            failed_in_a_row += 1
        else:
            failed_in_a_row = 0
            add_results(page["gazettes"])  # save the results first...
            progress["total"] = page["total_gazettes"]
            progress["done"].append(offset)
            save_json(PROGRESS_FILE, progress)  # ...then mark the page as done
            print("  Saved.")

        if only_one_page:
            return
        if failed_in_a_row == MAX_FAILED_IN_A_ROW:
            print("The API seems to be down. Stopping here.")
            return
        offset += PAGE_SIZE
        time.sleep(SECONDS_BETWEEN_REQUESTS)


def is_complete(progress):
    """True when no page is missing."""
    if progress["total"] is None:
        return False
    return all(o in progress["done"] for o in range(0, progress["total"], PAGE_SIZE))


# ---------- Main program ----------
def stop_script(signal_number, frame):
    """Runs when MAX_RUN_SECONDS is over."""
    raise SystemExit("Time limit reached. Finished pages are saved; run again to continue.")


def print_summary(progress):
    """Show the saved results from the dates we searched."""
    results = [r for r in load_json(OUTPUT_FILE, [])
               if progress["since"] <= r["date"] <= progress["until"]]
    for result in results:
        print(f"\n{result['date']} | {result['city']}")
        if result["excerpts"]:
            print(f"  {result['excerpts'][0][:200]}...")
        print(f"  {result['pdf_link']}")

    cities = {result["city"] for result in results}
    print(f"\nSaved from {progress['since']} to {progress['until']}: "
          f"{len(results)} gazette editions in {len(cities)} cities of {STATE}.")
    print("Remember: an edition that mentions the words is not always an open call.")


def main():
    # Safety net: the computer calls stop_script when time runs out (Mac/Linux)
    signal.signal(signal.SIGALRM, stop_script)
    signal.alarm(MAX_RUN_SECONDS)

    progress = load_progress()
    download_pages(progress, only_one_page="--one-page" in sys.argv)
    print_summary(progress)

    if is_complete(progress):
        PROGRESS_FILE.unlink()  # finished: the next run starts a new search
        print("All pages downloaded.")
    else:
        print("INCOMPLETE: some pages are missing. Run the script again to get them.")


if __name__ == "__main__":
    main()
