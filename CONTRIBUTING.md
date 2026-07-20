# Contributing

This started as a personal/portfolio project, but pull requests are
welcome — bug fixes, documentation improvements, and the items on the
[Roadmap](README.md#roadmap) are all fair game.

## Getting set up

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload --port 8001
```

The app works fully against the bundled demo SQLite database
(`dados/zentrion.db`) without any real IMAP credentials.

## Ground rules

- **Don't break the frontend contract.** `dashboard/app.js` is plain JS
  with no build step and calls the backend by exact route path/method —
  if you change a route's path, method, or response shape, update the
  matching `fetch()` call(s) in the same PR.
- **No test suite exists yet** (see the Roadmap). Until one does, verify
  changes manually: boot the server and exercise the affected flow in the
  browser, and/or `curl` the affected endpoint(s) before/after your change.
- **Keep the layering.** New endpoints go in `app/routers/<domain>.py`;
  business logic/query-building goes in `app/services/<domain>_service.py`.
  Routers should stay thin (request parsing + calling the service +
  shaping the response).
- **Match the existing docstring/type-hint style** (see any file under
  `app/services/` for the template) when touching a function that doesn't
  have them yet.
- **Don't add real personal data.** This is a public demo — any new seed
  data, examples, or fixtures must stay fictional.

## Commit messages

Short, imperative, and scoped (`fix: ...`, `feat: ...`, `docs: ...`,
`refactor: ...`) — see `git log` for the existing convention.

## Reporting bugs

Open an issue with: what you expected, what happened instead, and the
exact request (route + payload) or UI steps that trigger it. If it's one
of the two documented [known issues](README.md#known-issues), no need to
re-report — link the fix instead.
