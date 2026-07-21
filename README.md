# Zentrion CRM

A self-hosted CRM for a small B2B lab-supplies distributor: tracks customer
quotes ("Orçamentos") end-to-end from the moment a quote email goes out to
the moment it's won or lost, auto-links supplier purchase orders ("NEFs")
parsed straight out of PDF attachments, and layers a calendar with
recurring reminders and web-push notifications on top — all against a
single SQLite file, no external services required to run it.

> **This is a portfolio/demo project.** All company names, people, NIFs,
> addresses, phone numbers and supplier names in this repository are
> fictional. The seed database ships with several dozen fabricated demo
> records so the app is fully explorable out of the box. As a demo, not
> every feature is polished to 100% — see [Known issues](#known-issues)
> below for the couple of things that are deliberately left as-is rather
> than silently patched over.

## Objective

This project started as a real internal tool and was reworked into a public
demo to show, end-to-end, how a small but genuinely useful line-of-business
app can be structured: a layered FastAPI backend (routers → services →
ORM), a dependency-free vanilla-JS frontend, and a fair amount of "ugly but
real" domain logic (email parsing, PDF text mining, manual-edit conflict
resolution) documented rather than hidden.

## Screenshots

| | |
|---|---|
| **Orçamentos dashboard** | ![Dashboard](docs/screenshots/dashboard.png) |
| **Alerts & prioritization** | ![Alerts](docs/screenshots/alerts.png) |
| **NEFs (supplier purchase orders)** | ![NEFs](docs/screenshots/nefs.png) |
| **Calendar** | ![Calendar](docs/screenshots/calendar.png) |

## Tech stack

| Layer | Technology |
|---|---|
| Backend | Python 3.9+, [FastAPI](https://fastapi.tiangolo.com/), [SQLAlchemy 2.0](https://www.sqlalchemy.org/) (ORM), Uvicorn |
| Database | SQLite (file-based, zero setup) |
| Frontend | Vanilla JavaScript (no framework, no build step), HTML5, CSS3 |
| Integrations | IMAP (`imaplib`) for email sync, `pdfminer.six` for PDF text extraction, `openpyxl`/`pandas` for the Excel mirror, Web Push (`pywebpush` + VAPID) for reminder notifications |

## Architecture

```
Frontend (dashboard/*.js, vanilla JS, no build step)
        │  fetch() → JSON
        ▼
FastAPI routers      (app/routers/*.py)   — HTTP layer: path/method, request parsing, response shaping
        │
        ▼
Service layer         (app/services/*.py)  — business rules, query building, serialization
        │
        ▼
SQLAlchemy ORM         (app/models.py)      — 14 tables, declarative models
        │
        ▼
SQLite                 (dados/zentrion.db)
```

Two independent ingestion pipelines feed the database from outside the
request/response cycle:

- **`bot/worker.py`** — the email→CRM sync engine. Pulls new messages over
  IMAP, extracts OR/FT reference numbers from subject/body/PDF text,
  computes each quote's lifecycle state, and mirrors everything back out to
  `dados/orcamentos.xlsx`. Triggered synchronously by `POST /api/sync` /
  `POST /api/import_excel`, or run standalone via `scripts/run_bot.py`
  (continuous polling) / `scripts/run_once.py` (one-shot).
- **`app/nef_sync.py`** — scans the Sent mailbox for outgoing supplier
  purchase-order PDFs, runs them through `app/nef_parser.py`'s heuristic
  text extraction, and persists supplier/document/line-item rows.
  Triggered by `POST /api/nefs/sync`.

Startup-time concerns (DB schema bootstrap, the background push and daily
backup threads) live in `app/core/lifespan.py`, wired into FastAPI's
`lifespan` context manager rather than running as import-time side effects.

## Features

- **Orçamentos (quotes) CRM** — searchable/filterable list, manual-edit
  fields that are protected from being silently overwritten by the next
  automated sync, priority/tags/score, per-quote history and task list,
  duplicate detection, CSV/Excel export.
- **Alerts & KPIs** — a rollup dashboard of stale/no-reply/high-priority
  quotes and daily activity summaries.
- **NEF (supplier purchase-order) tracking** — PDF upload with automatic
  field extraction (supplier, reference, total, line items), supplier
  directory with alias-based OCR-noise normalization, linked customer
  delivery notes and supplier invoices.
- **Calendar** — recurring reminders per team member, a "due now" panel,
  and browser push notifications via a VAPID-backed service worker.
- **Excel mirror** — the quotes table stays synchronized with a
  `.xlsx` file for anyone on the team who prefers to work from a
  spreadsheet; manual spreadsheet edits are re-imported on the next sync.

## Installation

Requires Python 3.9+.

```bash
git clone https://github.com/brunominhava/zentrion-crm.git
cd zentrion-crm

python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

pip install --upgrade pip
pip install -r requirements.txt

cp .env.example .env             # then edit .env with your own IMAP credentials, if any
```

The app runs perfectly well **without** real IMAP credentials — email sync
will just report a graceful connection error, and every other feature
(the demo data, NEFs, calendar, KPIs) works against the bundled
`dados/zentrion.db`.

## Running it

```bash
source .venv/bin/activate
uvicorn app.main:app --reload --port 8001
```

Then open:
- Dashboard: http://127.0.0.1:8001/dashboard/
- Interactive API docs (Swagger UI): http://127.0.0.1:8001/docs

Windows users can instead use the bundled launcher scripts
(`instalar_dependencias_crm_windows.bat` then `iniciar_servidor.bat`).

### Standalone sync (optional, outside the web app)

```bash
python -m scripts.run_once   # one-shot sync
python -m scripts.run_bot    # continuous polling loop (POLL_SECONDS from .env)
```

## Project structure

```
app/
  main.py               # FastAPI app factory: lifespan wiring, router includes
  core/
    lifespan.py          # DB schema bootstrap + background threads (startup lifecycle)
    paths.py              # shared filesystem paths (uploads, PDFs, dashboard dir)
  routers/                # HTTP layer — one file per domain
    orcamentos.py  nefs.py  crm.py  calendar.py  push.py  sync.py  static.py
  services/               # business logic, called by routers
    orcamento_service.py  nef_service.py  calendar_service.py
    push_service.py  backup_service.py
  models.py               # SQLAlchemy ORM models (14 tables)
  database.py             # engine / session / Base / get_db() dependency
  bootstrap.py            # idempotent hand-rolled schema migration runner
  config.py               # environment-variable driven settings
  logic.py                # quote lifecycle state machine (keyword-based)
  ref_extractor.py         # OR/FT reference-number regex extraction
  nef_parser.py            # supplier purchase-order PDF text mining
  nef_suppliers_seed.py     # known-supplier alias table (OCR normalization)
  imap_reader.py           # low-level IMAP client
  pdf_text.py               # PDF → plain text extraction
  excel_sync.py             # Excel mirror import/export

bot/
  worker.py               # email → CRM sync engine (run_once, import_excel_only)

scripts/                  # standalone entrypoints (outside the web app)
  run_bot.py  run_once.py  sync_or_pdfs.py

dashboard/                 # frontend — vanilla JS, no build step
  index.html  app.js  style.css  sw.js  icon-192.svg

dados/                     # SQLite DB, Excel mirror, uploaded PDFs (demo data)
```

## Known issues

Two pre-existing bugs were deliberately **documented, not fixed**, while
reorganizing the codebase (see the `# KNOWN BUG` comments at their call
sites in `app/routers/orcamentos.py`) — fixing them changes observable
behavior, which was out of scope for a refactor-only pass:

1. `POST /api/orcamentos/{ref}/pdf` always returns a 500 (`NameError:
   name 're' is not defined`) — a missing import.
2. `POST /api/orcamentos` (manual quote creation) silently wipes
   `dados/orcamentos.xlsx` to zero rows instead of appending — it passes a
   SQLAlchemy `Session` to a function expecting a list of row dicts.

## Roadmap

- **Replace the rule-based classification with an AI/ML-based classifier.**
  Right now, deciding a quote's state (`app/logic.py`), matching supplier
  purchase-order PDFs (`app/nef_parser.py`, `app/nef_sync.py`), and
  extracting reference numbers (`app/ref_extractor.py`) are all done with
  keyword lists, regex, and a fair amount of hand-tuned heuristics — you
  can see that plainly in the `TARGET_RELAX_REFS` allowlist and similar
  patches. Swapping those for an LLM/ML-based classifier is the biggest
  lever for real precision gains, and was the intended next step — it's
  just deliberately kept out of scope here so this iteration could focus
  on getting the architecture and fundamentals right first.
- Fix the two known bugs above.
- Split `bot/worker.py` (currently a single 1,100+ line sync engine) into
  smaller modules, mirroring the `app/routers` + `app/services` split
  already done for the web layer.
- Replace the hand-rolled `app/bootstrap.py` schema migrations with
  Alembic.
- Add a re-entrancy lock to `POST /api/sync` (the NEF sync endpoint already
  has one via `_nef_sync_state`; the email sync endpoint doesn't).
- Unify the two independent OR-reference-extraction regexes
  (`bot/worker.py::extract_or` vs. `app/ref_extractor.py::extract_or`) —
  left untouched during this pass since merging them could change which
  references get matched in real emails.
- Add an automated test suite (there currently isn't one; all verification
  during the refactor was manual `curl` diffing).
- Replace the hardcoded 3-person calendar "owners" list (duplicated across
  backend and frontend) with a proper `users` table.

## License

MIT — see [LICENSE](LICENSE).
