# merenda-alerta (working name)

Free, open-source social-impact tool.
The author is still learning to code: explain what you do in simple terms, keep code simple and well commented,
and show a plan before writing code.

## The problem
In Brazil, cities and states must spend at least 45% of federal school-meal (PNAE) money on food from family
farmers (Lei 15.226/2025, from 2026), bought through "chamadas públicas" (public purchase calls).
Each of ~5,570 cities publishes its calls in its own official gazette or website, so family farmers and
cooperatives often miss them or find out too late, and middlemen win.

## What the product does (long term)
Every day, automatically:
1. Collect official documents
   - Querido Diário public API (aggregates municipal official gazettes): https://api.queridodiario.org.br/docs
     Keep well under 60 requests/minute.
   - Later: Contrata+Brasil (federal platform; PNAE calls can be published there since FNDE Resolution 6/2026,
     optional), MDA public-call lists, city websites.
2. Filter for PNAE / family-farming purchase calls ("chamada pública", "agricultura familiar", "PNAE",
   "alimentação escolar", "gêneros alimentícios").
3. Use AI to extract: city, deadline, products and quantities, delivery location, required documents, contact,
   plus a plain-Portuguese summary.
4. Store everything in a database.
5. Publish a simple free public website (one page per call, searchable by region/product/deadline) with alerts
   by email and a WhatsApp channel.
Possible extension: public accountability dashboard (which cities meet the 45% rule).

## Rules
- Free for farmers. Never handle farmers' logins (gov.br), money, or applications on their behalf.
- Always link to the original official document so errors can be checked.
- Start with São Paulo state only, then expand.
- Keep running costs near zero (free hosting/database tiers; AI extraction is the only real cost).

## Users
Family-farmer cooperatives and associations (main), rural extension technicians (CATI, Emater, Sampa+Rural),
individual farmers, city school-meal departments, journalists/researchers.

## Current step
Step 2 of the roadmap: build the data core for São Paulo state (collect -> filter -> store).

Done:
- `buscar_pncp.py` (main source): finds open PNAE calls on PNCP, the federal purchasing portal, with products,
  deadline and documents. It joins them with the gazette results and marks each call open, closed or unclear.
  Saves to `data/chamadas.json`.
- `buscar_chamadas.py` (second source): searches Querido Diário gazettes. Saves to `data/chamadas_sp.json`.
- `limpeza.py`: removes CPF, RG, emails and phones before saving. It cannot find people's names.
- Document reading prototype: Claude read the documents of 25 calls by hand (there is no script for this yet).
  Quotes and contacts are in `data/extracao.json` (private). What the scripts use is in `avisos.json`.
- Public page: https://dchoo2912-maker.github.io/merenda-alerta/ (GitHub Pages publishes the `docs/` folder).
  - `publico/chamadas.json`: the open calls, written only by `buscar_pncp.py`. `dados_publicos.py` has the list of
    allowed fields and their formats. Never add free text from PNCP to it.
  - `avisos.json`: written by people. It has our texts for farmers and `document_check` (what the document says and
    when we read it). A call without it, or whose deadline changed on PNCP, is shown as "Ainda não revisado".
  - `gerar_pagina.py`: makes `docs/index.html` from these two files and `modelo_pagina.html`.
  - Write for farmers: simple Portuguese, explain acronyms, and no past dates that could look like deadlines.
    Estimated dates must say they are estimated (field `prazo`). The field `ordem` only sets the position in the list.
- WhatsApp (no Telegram: people in Brazil use WhatsApp). Channel: https://whatsapp.com/channel/0029VbENBpc0G0XYG9VaL33S
  A person posts there by hand, because Channels have no official way to post automatically.
  - Each card has a "Compartilhar no WhatsApp" link (`share_text` in `gerar_pagina.py`).
  - `gerar_post.py` writes `publico/post_whatsapp.txt` when there are new calls, and the job opens an issue with it.
  - Pushing a change in `avisos.json` updates the page, the post and the open issue, without searching PNCP.
- Daily job: `.github/workflows/atualizar.yml`, about 05:17 and 14:07 in Brasília. It tests, searches PNCP, makes the page and
  commits only if something changed. If it fails, the page stays the same and it opens an issue.
  Run `git pull` before working, because the job also commits.
- `test_pncp.py`, `test_pagina.py`, `test_post.py` and `test_navegador.py` (the page script in Chrome, only
  on our computers): tests with fake data. Run `python3 -m unittest`.
- Both searches save progress. If one stops early, run it again to continue.

What we learned (16 Dec 2026):
- PNCP has a free public API with no login. The first run found 10 open calls in 9 cities, the same 10 found by hand.
- PNCP's website search is not in the official documentation and often drops the connection. Going too fast gives
  error 429. Every request needs a timeout, and no command should run longer than 60 seconds.
- PNCP deadlines can be wrong (Martinópolis: 23:59 on the portal, 09:00 in the document). Always tell people to
  check the official document.
- Not every city publishes on PNCP. Monte Mor (Chamamento Público 24/2026, open for 12 months from Nov 2026
  according to its gazette) was only found in Querido Diário.
- Cities use both "chamada pública" and "chamamento público". Call numbers can differ between sources.
- Querido Diário seems to cover 112 of the 645 São Paulo cities, and its API sometimes hangs or answers 503.
- Gazette notices often have no deadline, so most gazette-only calls are "unclear", even if already finished.
- Reading documents (25 calls): full documents work well, gazette notices rarely have products, delivery place or
  required documents. Only 7 of the 25 gave a deadline with date and time.
- Tables can come out scrambled when a PDF becomes text (Salto, Santa Cruz das Palmeiras, Cananéia): names and
  quantities get separated. Compare them with the PNCP product list, and look at the PDF when they disagree.
- PNCP products can be wrong too: 25 Cananéia items had no real name, one Guarulhos quantity was zero, and Vargem
  Grande Paulista's 2 products were split into 8 lines.
- Some texts are ambiguous. Guarulhos accepts registration until 31/12/2027 but also mentions an "established day
  and time" it never gives. Others say "open for 12 months" with no closing date. Never calculate or guess a
  date: write "not found" and quote the text.
- A signed contract does not prove a call is closed, because some calls keep registering farmers. Save whether a
  status was stated in the document or only deduced.
- A quote check proves the text exists, not that it was understood correctly. A person should still review it.
- PNCP answers GitHub's computers, but drops many connections: so the job searches in rounds for up to 20 minutes.
  If some searches still fail, it publishes what worked. It only fails if no search page worked, or if the code
  crashes or a safety check stops it.
  With only 4 rounds, 1 of the first 2 complete tests failed.
- New calls appear in PNCP's search before its details service knows them (error 404). The job tries again next day.
- 17 Dec 2026: GitHub started the scheduled job 7 hours late. That is normal for GitHub, so the job now runs twice
  a day.
- The page's script hides closed calls in the visitor's browser and checks again every minute, so a closed call
  disappears without waiting for the job. Without JavaScript, every call stays visible with its full deadline.
- When a city publishes two similar calls (Águas de Lindóia 001 and 002/2026: municipal and state schools),
  compare the documents word by word. Then read only what differs, and check numbers that look like small changes:
  one date (14 to 15 January) was hidden among the quantities.
- `data/` is not in git because it can contain personal data, such as people's names.

Next:
1. Run `python3 buscar_chamadas.py` until it says "All pages downloaded", then `python3 buscar_pncp.py` again.
2. Turn the document reading into a script (AI extraction with quote checks), and look for the full documents of
   the 5 calls that are still unclear and of Monte Mor.
3. Read the calls marked "Ainda não revisado" and add them to `avisos.json`.
4. Review for people's names before publishing any text on a website.
