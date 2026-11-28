# Cleanup log (2026-11-29)

**Backup first.** Before anything was moved or deleted, the pending work was committed (`4375c65 Snapshot uncommitted work before repo cleanup`) and the whole old workspace was zipped, including both `.git` folders and `.env`, to:

`C:\Users\Saad\Desktop\CODShield_backups\NVIDIA_Project_before_cleanup_2026-11-29.zip` (outside the repo, 398 entries; the `uv/` virtual environment and `__pycache__` were left out because they are regenerable).

Everything deleted below is also still in git history, except the items marked *(not in git)*.

## Folder layout

| Before | After |
|---|---|
| `COD_Sheild\NVIDIA_Project\codshield\<app files>` | `COD_Sheild\<app files>` |
| `COD_Sheild\NVIDIA_Project\codshield-finale.md` | `COD_Sheild\codshield-finale.md` |

The app's own `.git` moved up with the files, so no tracked path changed and GitHub history (`saadbinwaqas949/CODShield`) continues without a rewrite.

## KEEP / DELETE

| File or folder | Decision | Reason |
|---|---|---|
| `NVIDIA_Project/` (wrapper folder) | DELETE | Only held the app folder, `.clinerules` and the brief; contents moved up |
| `NVIDIA_Project/.git` *(not in git: it was its own repo)* | DELETE (local only) | Old `Chimera_Sim` repo with 0 tracked files after "Remove retired Chimera project files"; fully pushed, still on GitHub as `saadbinwaqas949/Chimera_Sim` |
| `.clinerules` *(not in git)* | DELETE | Old Cline agent persona ("output instructions for Codex"); no project facts |
| `AGENTS.md` | DELETE | Old agent guide. Still-true facts moved into `README.md` (known limitations, schema provenance) and `codshield-finale.md` Part B (verification notes) |
| `CODShield_Complete_Study_Guide.pdf` | DELETE | Old study guide; nothing references it; copy in backup zip and git history |
| `uv/` *(not in git: ignored)* | DELETE | Old virtual environment named `uv`; replaced by `.venv/` built from `requirements.txt` |
| `test.py` | already deleted by the owner | Removal was pending in the working tree; committed in the snapshot |
| `.env` | KEEP (never opened or printed) | Local secrets; ignored by git |
| `.env.example`, `.gitignore`, `LICENSE`, `README.md`, `requirements.txt` | KEEP | Needed by every developer |
| All `.py` source, `call_providers/`, `web/`, `data/` | KEEP | Source code |
| `db/schema.sql`, `migrations/`, `migrate.py` | KEEP | Schema and migrations |
| `tests/` | KEEP | Tests |
| `seed.py`, `fake_order.py`, `simulate_courier.py`, `smoke_test.py`, `chat_cli.py`, `scripts/` | KEEP | Demo and check scripts still referenced by the README |
| `uploads/products/*.png` *(not in git: ignored)* | KEEP | Runtime product image, may be referenced by a product row |
| `codshield-finale.md` | KEEP | Owner brief; never delete |

## Reference check

`AGENTS.md` was referenced only by `codshield-finale.md` (as an example of a file to remove). The study guide, `.clinerules` and `uv/` were referenced by nothing in code or docs (`uv/` only by `.gitignore`).

## Facts rescued from AGENTS.md

- `db/schema.sql` was rebuilt from the live Supabase (PostgreSQL 17) catalog on 2026-11-25; schema plus migrations 002–005 matched the live database. The live database already has 002–005.
- `call_sessions` and `schema_migrations` had row security off while Supabase API roles had grants (fixed in the Supabase cleanup, see `docs/PROGRESS.md`).
- `confirmation_calls` has no unique rule on (order, attempt).
- `order_items` cannot store a size or variant.
- Orders in `needs_human` had no staff action.
- Last recorded test run before this cleanup: 60 passed on 2026-11-25 (Python 3.14, Windows, old `uv/` environment).
