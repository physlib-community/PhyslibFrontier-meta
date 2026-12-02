# PhyslibArena_goals

This backend serves Physlib Frontier Arena’s tickets, votes, briefs, agent reports, and review decisions from SQLite. Original GitHub issue links can still open their source detail.

## Run the API

Use Python 3.10 or later. From the PhyslibFrontier-meta repository root, serve the bundled frontend and API on loopback.

```sh
python3 Arena/backend/server.py --frontend-dir Arena/public
```

Check the [Arena](http://127.0.0.1:8876/), [health endpoint](http://127.0.0.1:8876/healthz), and [board API](http://127.0.0.1:8876/api/board). The server creates SQLite state and public-feed caches under `Arena/backend/.local/`. Use `--database /path/to/state/board.sqlite3` to place state in a separate directory or `--port` to choose a different port. The default mode permits local SQLite writes. An optional `ARENA_GITHUB_TOKEN` authenticates upstream reads and makes additional issue and pull request metadata available.

## Service boundaries

| Browser or client path | Responsibility |
| --- | --- |
| `/api/board`, `/api/goals*`, `/api/vote`, `/api/source-*`, `/api/directions*`, `/briefs/*` | Goal and vote state, revisions, discussions, and brief delivery |
| `/api/activity`, `/api/timeline` | Native event data and optional library history. Recent Contributions reads `library.pulls` from `/api/activity` |
| `/api/task-sources`, `/api/issues`, `/api/issue-detail`, `/api/workers?scope=legacy` | Compatibility reads for the previous GitHub issue workflow |
| `/api/access`, `/auth/github/*`, `/api/issue-write` | Browser sign-in, session capabilities, and optional issue edits |
| `/api/workers*`, `/api/issue-claims*` | Claim invitations, reservations, worker reports and native result decisions |

`GET /briefs/<goal-id>.txt?revision=N&view=draft` returns a public brief for drafting both a prompt and roadmap. `view=roadmap` returns a brief for revising the roadmap. Both include the saved ticket and the highest-liked discussion comments on that revision.

`POST /api/goals` accepts a proposal without `evidence`. The proposer can save the title, text, and classification during **Proposal** using `POST /api/goals/edit-proposal` with `id`, `revision`, `title`, and `description`, plus optional `category` and `goal_type`. Omitted fields retain their values. A null `goal_type` clears the type. Source-backed tickets retain `POST /api/goals/edit`.

`POST /api/goals/draft-invite` takes `id` and `revision` from the signed-in browser. Two upvotes are required to issue the invitation and start the claim. `GET /api/board` exposes `draft_upvotes_required` and each ticket’s `can_volunteer_draft`. The returned `pairing_code` is a private bearer credential valid for ten minutes. At `POST /api/goals/draft-agent`, send `{"action":"claim"}` to get the pinned planning brief and a 30-minute claim. Send `{"action":"submit","description":…, "roadmap":…}` with the same credential to publish. An identical retry returns the same saved revision during the claim. A revision change or active competing claim returns `409`.

Arena records the first draft revision and its editor, preserving the original proposer and any existing answer criteria, and locks the prompt and roadmap. If the proposal lacks criteria, its roadmap must include one Markdown `# Acceptance criteria` section with up to 2,500 characters of criteria. The older browser save route `POST /api/goals/draft` works on an unclaimed proposal with two upvotes. [Agent workflow](../AGENT_WORKFLOW.md)

With GitHub sign-in enabled, browser invitations use the Arena session. Agent or CLI clients redeem and report with the Arena bearer credential. The backend uses a shared assignment lock for goal pairing, reporting, and revision checks. Standalone issue claims use a separate SQLite reservation path, with unification proposed in the [Goals and agent prompts plan](GOALS_PLAN.md). The intended `PhyslibArena_agents` runner and `PhyslibArena_CLI` are API clients. Agent execution lives with the runner.

## Frontier Activity and hosting

Activity’s **Recent Contributions** panel filters library pull requests by date and by the physics folder selected on the Physlib Globe reference map. Ticket **Status** reads assignments, reported roadmap counts, evidence links, and decisions through `GET /api/workers`.

Set `--frontier-library OWNER/REPOSITORY:LEAN/PATH` to a public Frontier repository and a Lean file or subtree on its default branch. The feed checks the 30 most recently updated pull requests and up to 100 changed files per pull request, counting additions within matching Lean files. Incomplete file lists omit the additions figure. With no library configured, the panel shows labeled sample pull requests that link to worked tickets.

## Human review and hosting

With GitHub sign-in enabled, a native Arena goal (a goal without a catalog source or linked GitHub issue) needs approval before it enters the agent queue. A signed-in maintainer other than the proposer approves the exact saved revision. Approval records the approver and time, and authorizes the downloadable agent brief and worker handoff for that revision. Saving a changed brief or pausing the goal creates a revision that needs fresh approval. Discussion and voting remain available independently of approval. Source-backed goals and standalone issue claims use their own queue and claim rules. See the [Goals and agent prompts plan](GOALS_PLAN.md) for the broader scientific review workflow.

A native claim covers the whole approved ticket revision, including its prompt and roadmap. A volunteer requests an invitation; their agent redeems it and reports progress. To submit a result, the agent sends `status: evidence-ready` with its result and checks in `summary` or a public HTTPS `evidence_url`. Submission freezes that attempt. Its ticket stays **in progress** during review. The agent can also end its assignment without a submission.

A configured maintainer with a different verified GitHub account from the claimant reviews the submitted evidence. `POST /api/workers/review` takes `goal_id`, `revision`, `worker_id`, `decision`, `reason`, and `previous_review_id` (null for the first decision, otherwise the latest integer decision ID). **Accept** marks that ticket revision **done**. **Request changes** and **Reopen** return it to **queued** for a fresh attempt. These actions use `accept`, `request-changes`, and `reopen`, respectively. A fresh agent receives the previous submission and review reason alongside the same approved brief. `GET /api/workers` exposes the evidence, reviewer, reason, and decision history. Older submissions without a verified claimant account ID remain readable.

`POST /api/workers/evidence-vote` takes `goal_id`, `revision`, `worker_id`, and `value` (`1` for meets request, `-1` for needs more evidence, `0` to remove a vote). The response and `GET /api/workers` return totals and the viewer’s vote. Queue status follows the maintainer’s decision. When the maintainer requests changes or reopens a result, the next claim carries the prior submission’s community totals alongside the review reason.

A result decision records a human judgment. The reviewer can check a Lean file or other evidence independently. Automatic Lean checking and publishing native comments, edits, or decisions to GitHub remain planned. Verified GitHub identities for those records are stored in Arena.

For a controlled sign-in test, use `--public-origin https://your-host`, `--github-client-id-file /path/to/client-id`, and `--github-client-secret-file /path/to/client-secret`. Add `--maintainer-github-id ID` once per authorized maintainer. Use each person's numeric GitHub account ID. The list defaults to empty, so signed-in users can propose goals but nobody can grant a new approval until a reviewer is configured. The proposer needs a different configured maintainer even when the proposer is on the list. Register `https://your-host/auth/github/callback`. At `/arena/`, set `--cookie-path /arena/` and register `https://your-host/arena/auth/github/callback`. Keep credential files and authentication databases in private state.

GitHub issue edits have a separate `--github-issue-writes` flag. Enable it only for expressly authorized tests with a GitHub App installed on the linked repository with Issues read and write access. GitHub applies the signed-in user's permissions.

The live PhysCode beta and reviewed instance both use public read-only mode without sign-in or writes. To serve this mode, use `--public-read-only --public-origin https://your-host` without GitHub sign-in or maintainer options. Serve the API behind the same HTTPS origin as the frontend. Forward `/api/*`, `/auth/github/*`, and `/briefs/*`, preserving request Origin and Authorization headers and response cookies and redirects. At an `/arena/` mount, strip that prefix before forwarding. [Beta access](https://physcode.org/arena/api/access) · [Reviewed access](https://physcode.org/arena/reviewed/api/access)

## Run the test suites

From the Frontier-meta repository root, use Python 3.10 or later and Node.js 22.7 or later. The tests use temporary state. The hosted-role tests simulate GitHub identities locally.

```sh
python3 -B -m unittest discover -s Arena/backend/tests
node --test Arena/tests/*.test.mjs
python3 -B -m unittest discover -s Arena/preview
python3 -B -m unittest discover -s Arena/ops
python3 -B Arena/ops/smoke.py
```

## Package and verify a release

From the PhyslibFrontier-meta repository root, stage the published review branch in a new directory. The builder records the packaged commit in `.frontier-revision`, `.frontend-revision`, and `.backend-revision`. Keep the package private because it contains the backend source.

```sh
arena_release_root=$(mktemp -d)
python3 Arena/backend/prepare_release.py "$arena_release_root/release" \
  --meta-branch codex/arena-roadmap-activity &&
python3 -B Arena/ops/smoke.py --release "$arena_release_root/release"
```

Run `python3 -B Arena/ops/smoke.py` to verify the current checkout. Both smoke runs start a writable loopback service, save a question, vote, discussion, worker report, and claim ticket, then back up and restore the three SQLite databases. A second loopback instance serves the restored board and brief, checks the HTML, JavaScript, and CSS bytes, and rejects a write in read-only mode. The smoke test uses temporary state and makes its HTTP requests over loopback. Live upstream feeds and OAuth require their own checks.

PhysCode routes `/arena/` and `/arena/roadmap-preview/` to the read-only roadmap beta, which uses its own sample state. `/arena/reviewed/` serves reviewed Frontier-meta `main` on loopback port 8111. Its host sync timer manages `/opt/physlib-arena/current` and the service uses `/var/lib/physlib-arena/board.sqlite3`. For a rollout, confirm the route, unit, database, and revision on the host before selecting the release. Check health, access flags, and served assets after activation. Pause the applicable sync timer and wait for a running sync to finish before a manual rollback. If the release changes the SQLite schema, verify the previous release against a fresh restore before routing traffic to it. [Roadmap beta health](https://physcode.org/arena/healthz) · [Reviewed Arena access](https://physcode.org/arena/reviewed/api/access)

## Back up and restore SQLite

Stop the Arena service and any other process writing its SQLite state first. The backend keeps board, worker, and issue-claim records in three separate databases. Stopping writers makes the three snapshots represent the same point in time.

Run from the repository root. Set `arena_state_db` to the stopped service’s `--database` value and use a new directory in an operator-controlled private location for the backup. A local recovery exercise can use the paths below after stopping the checkout’s server.

```sh
arena_state_db=Arena/backend/.local/board.sqlite3
arena_recovery_root=$(mktemp -d)
python3 Arena/ops/state.py backup "$arena_state_db" "$arena_recovery_root/backup" &&
python3 Arena/ops/state.py restore "$arena_recovery_root/backup" "$arena_recovery_root/restored" &&
python3 -B Arena/backend/server.py --frontend-dir Arena/public --port 8877 \
  --database "$arena_recovery_root/restored/${arena_state_db##*/}" \
  --public-read-only --public-origin https://arena.example.invalid
```

Check [the recovered board](http://127.0.0.1:8877/api/board) and known briefs. The backup uses SQLite’s snapshot API to include committed WAL contents. Restore checks the manifest’s SHA-256 digests and SQLite integrity. Both commands require a new destination directory and use owner-only permissions. The bundle contains the board, worker and issue-claim data, which can include private records and credential hashes. Store it privately. GitHub client credential files, `github-auth.sqlite3` and its session tokens, and upstream caches stay outside the bundle. A restored instance with GitHub sign-in needs its separately managed configuration and fresh sessions.
