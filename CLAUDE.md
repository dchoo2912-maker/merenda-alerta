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
   by email and a Telegram bot.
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

Done: `buscar_chamadas.py` searches Querido Diário for the last 60 days and saves city, date, excerpts and
links to `data/chamadas_sp.json`. It saves after every page; run it again to get the pages that failed.

What we learned (16 Dec 2026):
- The search API sometimes hangs or answers 503 (reason unknown: down or limiting us). Downloading gazette
  files still worked. Every request needs a timeout, and no command should run longer than 60 seconds.
- Cities use both "chamada pública" and "chamamento público". Searching only the first one missed real calls
  (Monte Mor, Penápolis, Vera Cruz, Charqueada). Jaú uses "chamamento eletrônico", which we don't search yet.
- Most results are not open calls: they are contracts, results of finished calls, or unrelated texts.
- Coverage: 112 of 645 São Paulo cities are marked level "3" in the API, which seems to mean their gazettes are
  collected. São Paulo city is not one of them.
- Possible open call: Monte Mor, Chamamento Público 24/2026 (fruit and vegetables). The notice says registration
  stays open for 12 months from Nov 2026. Confirm with the city before sharing:
  https://data.queridodiario.ok.org.br/3531803/2026-11-05/a673aa802e38abf7698f76b5e19bc3dfda5bac4f.pdf
- `data/` is not in git because some excerpts contain personal data (CPF numbers).

Next:
1. Run `python3 buscar_chamadas.py` again until it says "All pages downloaded".
2. Sort the results into open calls, finished calls and unrelated, and extract the deadlines.
3. Hide CPF numbers before publishing any excerpt.
4. Look for other sources for the cities that Querido Diário does not cover.
