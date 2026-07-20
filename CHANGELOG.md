# Changelog

All notable changes to this project are documented in this file.
Format loosely follows [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).

## [2.0.0] — 2026-07-20

Full architecture and documentation pass turning the original internal tool
into a portfolio-ready demo. No functional behavior was changed except
where explicitly noted below.

### Changed
- **Architecture**: split the 2,819-line `app/main.py` god-file into a
  layered structure — `app/routers/*` (HTTP layer), `app/services/*`
  (business logic), `app/core/lifespan.py` (startup lifecycle). `main.py`
  is now a 28-line app factory. All 71 original routes preserved with
  identical paths, methods, and response shapes.
- Startup side effects (DB schema bootstrap, background push/backup
  threads) moved from module-import time into a FastAPI `lifespan` context
  manager.
- All routes switched from manual `SessionLocal()`/`try`/`finally` to
  FastAPI's `Depends(get_db)` dependency injection.
- Rebranded the demo company to the fictional "Zentrion" throughout the
  codebase, UI, and documentation.
- Standalone scripts (`run_bot.py`, `run_once.py`, `sync_or_pdfs.py`) moved
  into a dedicated `scripts/` folder.
- Deduplicated a terminal-quote-state check that was repeated near-verbatim
  at 6 call sites in `bot/worker.py` into one `_is_terminal_estado()` helper.

### Added
- Comprehensive module headers and docstrings across the entire Python
  backend and the frontend `dashboard/app.js` (JSDoc).
- Type hints throughout the backend.
- Structured `logging` module usage, replacing scattered `print()` calls
  and silencing-by-omission `except` blocks with logged warnings.
- User-visible error toasts for previously-silent frontend failure paths
  (push subscription, calendar permission requests).
- A missing push-notification icon asset (`dashboard/icon-192.svg`) that
  was referenced but never existed in the repo.
- `README.md`, `CHANGELOG.md`, `CONTRIBUTING.md`, `LICENSE`,
  `.env.example`.

### Fixed
- Removed dead code: an unreferenced `app/classifier.py` module, an
  unreachable code block in `app/imap_reader.py`, a shadowed duplicate
  JS function definition, and an orphaned duplicate frontend copy
  (`app/static/dashboard/`).
- Hardened several HTML-attribute interpolations in `dashboard/app.js`
  that were missing the existing `esc()` escaping helper.

### Security
- Fixed `.env.example`, which previously contained real-looking IMAP
  credentials instead of placeholders.
- Removed the committed VAPID private key from the repository (the app
  already self-regenerates it on first run) and added `*.pem`/`.env` to
  `.gitignore`.
- Replaced hardcoded real company/owner names, NIF, address, phone
  numbers, and supplier list (used internally for PDF text matching) with
  fictional equivalents.

### Known issues (documented, not fixed — see `README.md`)
- `POST /api/orcamentos/{ref}/pdf` always 500s (missing `import re`).
- `POST /api/orcamentos` (manual creation) silently wipes the Excel mirror
  instead of appending to it.

## [1.0.0] — prior internal tool

Original internal CRM used to track customer quotes, supplier purchase
orders, and follow-up reminders. Not published; history not preserved in
this repository.
