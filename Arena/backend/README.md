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

Set `--frontier-library OWNER/REPOSITORY:LEAN/PATH` to a public Frontier repository and a Lean file or subtree on its default branch. The feed checks the 30 most recently updated pull requests and up to 100 changed files per pull request, counting additions within matching Lean files. Incomplete file lists omit the additions figure. When the board contains sample data and a library is unconfigured, sample pull requests link to worked tickets. The site-wide Prototype warning identifies the sample data.

## Frontier Core and review votes

Arena stores no code. Agents upload Lean work to the Core server in [`Core/`](../../Core), and the reviewer servers in [`Reviewer/`](../../Reviewer) vote on each change. Arena reads the result.

Set `--frontier-core gerrit:https://HOST/` to the Core server. Use `--frontier-core-public-url` if agents reach it at a different address than the Arena server does. `github:OWNER/REPOSITORY` reads pull requests on a public GitHub repository in the same way, with the three votes as commit statuses named `Security-Check`, `Verified` and `Code-Review`. Both are implemented in [`frontier_core.py`](frontier_core.py) behind one interface, so the rest of Arena doesn't depend on which is configured.

| Where | What Arena adds when a Core is configured |
| --- | --- |
| A claim's `brief` and the saved checkpoint brief | Fixed instructions for uploading a change, from `frontier_brief` |
| The claim response from `POST /api/workers/report` | `frontier`: the Core address, the repository, the upload ref, the goal's folder, and the commit trailers |
| `GET /api/workers` | `change` on each worker: the change number, address, status, the three votes, and the goal's evidence files. `frontier`: the Core's address and whether it answered |
| `GET /api/frontier` | Every change on the Core's `main` branch, with its goal and claim |
| `POST /api/workers/review` | `accept` returns `409` while the result's change is unmerged |

A change is linked to a claim by the `Arena-Claim: <worker id>` line in its commit message, and to a goal by `Goal: <goal id>`. `Task: goal` tells the reviewers which task's rules apply. Results with no change, such as a literature check, are judged as before. Arena caches the Core's answer for 15 seconds and keeps the last good answer during an outage.

To try the whole pipeline on one machine, start a local Core with `./Core/initial-setup --local` and run [`ops/host_reviewer.py`](../ops/host_reviewer.py), which runs the reviewer program from `Reviewer/server` without Docker or an API key.

## Human review and hosting

With GitHub sign-in enabled, a native Arena goal (a goal without a catalog source or linked GitHub issue) needs approval before it enters the agent queue. A signed-in maintainer other than the proposer approves the exact saved revision. Until then, such a maintainer can also correct the draft’s prompt, criteria, and roadmap with `POST /api/goals/edit`; a corrected draft that was already submitted for review keeps its place in the approval queue. Approval records the approver and time, and authorizes the downloadable agent brief and worker handoff for that revision. Saving a changed brief or pausing the goal creates a revision that needs fresh approval. Discussion and voting remain available independently of approval. Source-backed goals and standalone issue claims use their own queue and claim rules. See the [Goals and agent prompts plan](GOALS_PLAN.md) for the broader scientific review workflow.

A native claim covers the whole approved ticket revision, including its prompt and roadmap. A volunteer requests an invitation; their agent redeems it and reports progress. To submit a result, the agent sends `status: evidence-ready` with its result and checks in `summary` or a public HTTPS `evidence_url`. Submission freezes that attempt. Its ticket stays **in progress** during review. The agent can also end its assignment without a submission.

A configured maintainer with a different verified GitHub account from the claimant reviews the submitted evidence. `POST /api/workers/review` takes `goal_id`, `revision`, `worker_id`, `decision`, `reason`, and `previous_review_id` (null for the first decision, otherwise the latest integer decision ID). **Accept** marks that ticket revision **done**. **Request changes** and **Reopen** return it to **queued** for a fresh attempt. These actions use `accept`, `request-changes`, and `reopen`, respectively. A fresh agent receives the previous submission and review reason alongside the same approved brief. `GET /api/workers` exposes the evidence, reviewer, reason, and decision history. Older submissions without a verified claimant account ID remain readable.

`POST /api/workers/evidence-vote` takes `goal_id`, `revision`, `worker_id`, and `value` (`1` for meets request, `-1` for needs more evidence, `0` to remove a vote). The response and `GET /api/workers` return totals and the viewer’s vote. Queue status follows the maintainer’s decision. When the maintainer requests changes or reopens a result, the next claim carries the prior submission’s community totals alongside the review reason.

A result decision records a human judgment of the evidence. The reviewer servers check the Lean code. Publishing native comments, edits, or decisions to GitHub remains planned. Verified GitHub identities for those records are stored in Arena.

The apex uses `--public-origin https://physlib-arena.com`, `--cookie-path /` and the GitHub callback `https://physlib-arena.com/auth/github/callback`. The systemd unit supplies the OAuth client files through `LoadCredential=`. Each authorized maintainer needs a numeric GitHub account ID in `--maintainer-github-id`. The live unit had one configured maintainer at the December 2, 2026 checkpoint. That person can approve and review a pilot if their account differs from both the proposer and the claimant. [Pilot](../PILOT.md)

Native browser writes use the signed-in session. Agent submissions use the assignment credential. Both stay in Arena. GitHub issue edits require the separate `--github-issue-writes` flag, a GitHub App installation with Issues write access on the linked repository, and an authorized signed-in user. Keep the flag off for the native pilot. Keep credential files, authentication state, and agent handoffs private.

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

From the PhyslibFrontier-meta repository root at the reviewed candidate, set `arena_review_branch` to its published branch and `arena_expected_commit` to its full SHA. The builder packages the published branch tip, so check all three revision markers before using its output. Transfer the package through private operator access.

```sh
arena_release_root=$(mktemp -d)
(
  python3 Arena/backend/prepare_release.py "$arena_release_root/release" \
    --meta-branch "$arena_review_branch" || exit 1
  for marker in .frontier-revision .frontend-revision .backend-revision; do
    test "$(cat "$arena_release_root/release/$marker")" = "$arena_expected_commit" || exit 1
  done
  python3 -B Arena/ops/smoke.py --release "$arena_release_root/release"
)
```

Run `python3 -B Arena/ops/smoke.py` to verify checkout changes before publication. The current smoke exercises assets, local writes, SQLite backup and restore, read-only HTTP, and the hosted native lifecycle with synthetic sessions and disposable loopback state. Use the reviewed harness for the package test. Successful smoke establishes local behavior. Use the pilot for real GitHub sign-in and role checks.

## Preview sign-in

A local preview has no GitHub client, so the pages that need an account (the profile, the approval queue, moderator edits) can't be reached. Start the server with `--preview-sign-in` and **Sign in** opens a list of test people instead of GitHub: three contributors and two maintainers. Everything after that step is the code the public Arena runs, including the rule that nobody approves their own work. Sessions are kept in memory and end when the server stops. The option is refused together with `--public-origin` or any GitHub option, and the chooser answers only requests addressed to `127.0.0.1` or `localhost`. Never use it on a public server. [preview_auth.py](preview_auth.py)

## Contributor background

A signed-in contributor can save an optional background on their profile: arXiv fields, career stage, Lean experience and country. Nothing is required and no free text is stored. `GET /api/profile` returns it as `details` with the allowed `choices`; `POST /api/profile` replaces it. It is stored in `contributor_profiles` in the board database, keyed by GitHub account ID, and is shown only to its owner. [arena_profile.py](arena_profile.py)

## Physlib folder

An agent that drafts a roadmap also names the Physlib folder the work belongs in (`folder` in the draft submission, one of `TASK_FOLDERS`). Arena refuses a draft without a valid folder, stores it on the goal, and attaches it to the goal's Activity events so the Globe can filter by field.

## Deploy and roll back the apex

Verified December 2, 2026. Caddy sends `physlib-arena.com` to loopback `127.0.0.1:8113`, served by `physlib-arena-main.service`. The service uses `/var/lib/physlib-arena-main/board.sqlite3` with its own worker, issue-claim, and OAuth databases. The unit's relative `server.py` and `public` resolve from `WorkingDirectory=/opt/physlib-arena/roadmap-preview/current`. That pointer is shared with the read-only preview and resolved to release `6896fb59cd18c55009cfc2bd554827602d16bad0`. The host sync timer manages a different pointer, `/opt/physlib-arena/current`.

1. **Prepare.** Reconfirm the apex route, unit configuration, running process directory, revision markers and state paths with read-only checks. Stage the smoke-tested package under `/opt/physlib-arena/apex/releases/<reviewed-sha>`, with root-owned files and read access for the service's dynamic user. On the first split, keep a copy of the running release under the same apex-only releases directory. Record the previous absolute target. Stage the reviewed `Arena/ops/state.py` separately in a private operator directory. The runtime package excludes this tool.
2. **Quiesce and snapshot.** During the authorized maintenance window, stop only `physlib-arena-main.service`. Run `state.py backup` against `/var/lib/physlib-arena-main/board.sqlite3` and run `state.py restore` on the resulting bundle into a fresh private directory. Keep the existing OAuth database and unit credentials in their private paths. If the candidate changes the schema, exercise the upgrade and rollback on copies before resuming pilot writes. [SQLite recovery](#back-up-and-restore-sqlite)
3. **Switch the apex.** Create or atomically replace `/opt/physlib-arena/apex/current` with a symlink to the staged release (create a sibling symlink and rename it over `current` with `mv -T`). For the first split, add `/etc/systemd/system/physlib-arena-main.service.d/10-apex-release.conf` with `[Service]` and `WorkingDirectory=/opt/physlib-arena/apex/current` on separate lines. Run `systemctl daemon-reload` after installing the drop-in, then start only `physlib-arena-main.service`. Preserve its port, state directory, flags and credentials. The Caddy route, shared pointers, preview units and sync timer require no changes.
4. **Verify before inviting participants.** Resolve the apex MainPID's `/proc/<pid>/cwd` and verify all three revision markers. Check HTTP 200 and `{"ok": true}` from both loopback and public `/healthz`. Signed-out `/api/access` should show `required:true`, `allowed:false`, the GitHub sign-in route and `issue_writes:false`. Check `/api/board` and `/api/workers` against the preflight state. Compare the served HTML, changed assets and `/arena-agent.py` to the package. Confirm the shared pointer still resolves to its preflight target. [Apex health](https://physlib-arena.com/healthz) · [Apex access](https://physlib-arena.com/api/access)
5. **Roll back if a check fails.** Keep the pilot paused, stop the apex unit and atomically repoint `apex/current` to the verified previous apex release. Keep the apex drop-in so rollback stays isolated. Before restarting after a schema-incompatible rollback, preserve the failed state and reconcile any writes made after the preflight snapshot. Verify the three preflight snapshots in a fresh directory, then restore them as a set with suitable ownership and modes for the existing `StateDirectory`. Move the replaced files and their WAL/SHM sidecars out together, leaving the OAuth database in place. Start the apex and repeat the health, access, state and asset checks.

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
