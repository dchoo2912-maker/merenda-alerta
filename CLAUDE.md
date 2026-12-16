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

Done:
- `buscar_pncp.py` (main source): finds open PNAE calls on PNCP, the federal purchasing portal, with products,
  deadline and documents. It joins them with the gazette results and marks each call open, closed or unclear.
  Saves to `data/chamadas.json`.
- `buscar_chamadas.py` (second source): searches Querido Diário gazettes. Saves to `data/chamadas_sp.json`.
- `limpeza.py`: removes CPF, RG, emails and phones before saving. It cannot find people's names.
- `test_pncp.py`: tests with fake data. Run `python3 -m unittest`.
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
- `data/` is not in git because it can contain personal data, such as people's names.

Next:
1. Run `python3 buscar_chamadas.py` until it says "All pages downloaded", then `python3 buscar_pncp.py` again.
2. Reduce the "unclear" group: use gazette words such as "homologação" and "extrato de contrato" as hints that a
   call is finished, and read deadlines from the call documents.
3. Run the search every day automatically.
4. Review for people's names before publishing any text on a website.
