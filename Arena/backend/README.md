# PhyslibArena_goals

This backend supplies the Physlib Arena data API. It joins the public Physlib and GitHub catalogues with local goals, votes, briefs, and worker claims stored in SQLite. It also supplies the Activity and timeline feeds. The two additions datasets come from public Physlib pull requests.

## Run the API

Use Python 3.10 or later. The server uses the Python standard library and listens on loopback.

```sh
python3 server.py
```

Check [health](http://127.0.0.1:8876/healthz) or the [board API](http://127.0.0.1:8876/api/board). The server creates state and public-feed caches under `.local/`. Use `--database /path/to/state/board.sqlite3` to move that state, or `--port` to choose a different port. The local mode supports SQLite writes for review. An optional `ARENA_GITHUB_TOKEN` authenticates upstream reads and enables GraphQL metadata such as linked PRs and additional issue history.

To review the complete application, check out the frontend next to this repository and open [the Arena](http://127.0.0.1:8876/) after running the following command. [Frontend repository](https://github.com/physlib-community/PhyslibArena)

```sh
python3 server.py --frontend-dir ../PhyslibArena/public
```

## Service boundaries

| Browser or client path | Responsibility |
| --- | --- |
| `/api/board`, `/api/goals*`, `/api/vote`, `/api/source-*`, `/api/directions*`, `/briefs/*` | Goal and vote state, revisions, discussions, and brief delivery |
| `/api/task-sources`, `/api/issues`, `/api/issue-detail`, `/api/activity`, `/api/timeline` | Physlib and GitHub reads, task catalogue, and Activity |
| `/api/access`, `/auth/github/*`, `/api/issue-write` | Browser sign-in, session capabilities, and optional issue edits |
| `/api/workers*`, `/api/issue-claims*` | Ticket minting, reservation, lease, and reporting |

With GitHub sign-in enabled, browser invitations use the Arena session. Agent or CLI clients redeem and report with the Arena bearer credential. The backend uses a shared assignment lock for goal pairing, reporting, and revision checks. Standalone issue claims use a separate SQLite reservation path, with unification proposed in the [Goals and agent prompts plan](GOALS_PLAN.md). The intended `PhyslibArena_agents` runner and `PhyslibArena_CLI` are API clients. Agent execution lives with the runner.

## Human review and hosting

The current backend preserves the beta's author-controlled queue and revision checks. The [Goals and agent prompts plan](GOALS_PLAN.md) describes maintainer approval of the exact brief before dispatch. The public read-only mode is available for review while that approval path is being developed.

Run the public review API behind the same HTTPS origin as the frontend. Use `--public-read-only --public-origin https://your-host`. Forward `/api/*`, `/auth/github/*`, and `/briefs/*` to the API, preserving the request Origin and authorization headers and the response cookies and redirects. At an `/arena/` mount, strip that prefix before forwarding.

For a controlled sign-in test, use `--public-origin https://your-host`, `--github-client-id-file /path/to/client-id`, and `--github-client-secret-file /path/to/client-secret`. Register `https://your-host/auth/github/callback`. At `/arena/`, set `--cookie-path /arena/` and register `https://your-host/arena/auth/github/callback`. Add `--github-issue-writes` only for tests expressly authorized to write to GitHub. It requires a GitHub App with Issues read and write access installed on the linked repository, and GitHub applies the signed-in user's permissions. Keep credential files and authentication databases in private state.

## PhysCode preview releases

Publish Arena changes to the community review branches before preparing a PhysCode release. The release builder reads both branch tips from GitHub, packages the committed files, and records the exact pair in `.frontend-revision` and `.backend-revision`. Pending edits, local databases, caches, and credential files stay in their existing locations. Use `--frontend-branch` and `--backend-branch` to select different published branches once the project moves off the draft branches. [Frontend review](https://github.com/physlib-community/PhyslibArena/pull/1) · [Backend review](https://github.com/physlib-community/PhyslibArena_goals/pull/1)

From the Goals checkout next to `PhyslibArena`, build to a new directory and run a read-only smoke test with disposable state.

```sh
python3 prepare_release.py /tmp/arena-preview-release
arena_test_state=$(mktemp -d)
python3 -B /tmp/arena-preview-release/server.py --port 8877 \
  --database "$arena_test_state/board.sqlite3" --public-read-only \
  --public-origin https://arena.example.invalid
```

Open [the local preview](http://127.0.0.1:8877/) and check the splash, Goals, Activity, and `/healthz`. A prepared release serves its bundled `public/` directory with the existing sidecar command. Keep the release package private because it includes the Goals source.

For an approved activation, copy the complete package into a new root-owned release directory under `/opt/physlib-arena/releases/` on PhysCode. Verify it on a separate loopback port with disposable state before repointing `/opt/physlib-arena/current`. Restart only `physlib-arena.service`. The unit keeps its read-only flags and persistent SQLite at `/var/lib/physlib-arena/board.sqlite3`. Check public `/arena/healthz`, `/arena/api/access`, and the page and versioned assets against the recorded frontend revision. Roll back by restoring the previous release pointer and restarting the same unit. [Hosted preview](https://physcode.org/arena/)
