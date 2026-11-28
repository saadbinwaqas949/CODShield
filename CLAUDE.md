# CLAUDE.md

Read `codshield-finale.md` first: Part A is the mission and process, Part B is the context, and Part B section 11 ("Rules") applies to every change.

Short version of the rules:
- Code is truth. Never invent tables, test results, market numbers or integration status.
- Only `set_status()` in `handlers.py` changes order status, along `events.TRANSITIONS`. Change the map only with tests and a note in `docs/STATUS_MAP.md`.
- Prices and stock come from database rows, never from the model or the customer.
- `%s` parameters for SQL values. Never print, log or commit secrets or customer data. `.env` stays out of git.
- Fake/sandbox providers are the default for tests and demos. Never call a live integration "working" without a real-credential test (see `docs/HONESTY.md`).
- Tests: `.venv\Scripts\python -m unittest` (needs `npm ci` in `tools\pglite` once). Keep the app runnable after every commit, one concern per commit.
- Run: `.venv\Scripts\python run.py --demo` (local throwaway database) or `run.py` (database from `.env`).

Where things are: `docs/FILE_MAP.md`. What changed: `docs/PROGRESS.md`. What needs the owner: `docs/OWNER_TODO.md`. How to operate it: `docs/RUNBOOK.md`.
