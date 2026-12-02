# Imported hosted Arena source

This directory follows Joseph Tooby-Smith’s proposed `Arena/` placement in
PhyslibFrontier-meta PR #2. The frontend is here; its existing Goals API is in
`backend/`. `Core/`, `Reviewer/`, and `Writer/` retain their existing roles.

Initially imported from the exact revisions serving https://physcode.org/arena/:

- Frontend: physlib-community/PhyslibArena, `codex/port-physlib-arena`,
  `3c7eab9e15c05a065e2f5fc75face50a88d2ec20`.
- Backend: physlib-community/PhyslibArena_goals, `codex/arena-goals-backend`,
  `bceb86ed1693ad1ce9425698dc13b3a077ce14bc`.

These revisions identify the original import. The current PhysCode beta serves
the combined frontend and backend from Frontier-meta. Its release includes the
original licenses and vendor attribution. Credentials, production databases and
caches live outside the repository. See `WORKFLOW_DESIGN.md` for the current
ticket, discussion, roadmap and agent workflow.

## Run the combined app

From this repository root, with Python 3.10 or later:

```sh
python3 Arena/backend/server.py --frontend-dir Arena/public
```

Open http://127.0.0.1:8876/. SQLite state is created locally under
`Arena/backend/.local/`. Local edits and votes use that local database.
Public Physlib/GitHub feeds still require internet access. GitHub issue writes
remain opt-in as described in `backend/README.md`.

## Package the current PhysCode beta

From this checkout, prepare a new directory using the branch that serves both
`/arena/` and `/arena/roadmap-preview/`:

```sh
python3 Arena/backend/prepare_release.py /new/release --meta-branch codex/arena-roadmap-activity
```

The builder resolves the published branch tip once, exports the backend, frontend
and attribution files from that commit, and records its full SHA in
`.frontier-revision`. SQLite state lives outside the release directory. Preparing
the directory leaves the running service alone. The original split-repository
branch options remain available for older review deployments.
