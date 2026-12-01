# Imported hosted Arena source

This directory follows Joseph Tooby-Smith’s proposed `Arena/` placement in
PhyslibFrontier-meta PR #2. The frontend is here; its existing Goals API is in
`backend/`. `Core/`, `Reviewer/`, and `Writer/` retain their existing roles.

Initially imported from the exact revisions serving https://physcode.org/arena/:

- Frontend: physlib-community/PhyslibArena, `codex/port-physlib-arena`,
  `3c7eab9e15c05a065e2f5fc75face50a88d2ec20`.
- Backend: physlib-community/PhyslibArena_goals, `codex/arena-goals-backend`,
  `bceb86ed1693ad1ce9425698dc13b3a077ce14bc`.

The hosted deployment combines these at `/opt/physlib-arena/current`.
Credentials, production databases, caches, and local runtime files are excluded.
Original licenses and vendor attribution are preserved.

The frontend has since been refined for native physics questions and approach
discussion. The revisions above identify the import baseline, not the current
frontend tree. See `WORKFLOW_DESIGN.md`.

## Run the combined app

From this repository root, with Python 3.10 or later:

```sh
python3 Arena/backend/server.py --frontend-dir Arena/public
```

Open http://127.0.0.1:8876/. SQLite state is created locally under
`Arena/backend/.local/`. Local edits and votes use that local database.
Public Physlib/GitHub feeds still require internet access. GitHub issue writes
remain opt-in as described in `backend/README.md`.

The original repository READMEs and release builder describe the previous
sibling-checkout layout. For this combined layout, pass the frontend path
explicitly. `backend/prepare_release.py` continues to build from the original
published repositories; it does not publish edits made in this meta repository.
