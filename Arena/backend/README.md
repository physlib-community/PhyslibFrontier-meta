# PhyslibArena_goals

This backend serves Physlib Frontier Arena’s tickets, votes, briefs, agent reports, and review decisions from SQLite. Original GitHub issue links can still open their source detail.

## Run the API

Use Python 3.10 or later. From the PhyslibFrontier-meta repository root, serve the bundled frontend and API on loopback.

```sh
python3 Arena/backend/server.py --frontend-dir Arena/public
```

Check the [Arena](http://127.0.0.1:8876/), [health endpoint](http://127.0.0.1:8876/healthz), and [board API](http://127.0.0.1:8876/api/board). The server creates SQLite state and public-feed caches under `Arena/backend/.local/`. Use `--database /path/to/state/board.sqlite3` to place state in a separate directory or `--port` to choose a different port. The default mode permits local SQLite writes. An optional `ARENA_GITHUB_TOKEN` authenticates upstream reads and makes additional issue and pull request metadata available.

## Service boundaries

This section is the contract between the frontend, agents and the backend. A replacement backend that serves these routes with these fields can be swapped in without changing `public/`. It is derived from [`server.py`](server.py) and the `request("api/...")` calls in `public/*.js`.

### Who owns which state

| State | Owner | Store |
| --- | --- | --- |
| Tickets, saved revisions, approvals, draft pairing tickets, discussion, votes, roadmap endorsements, verified upvoter logins | `Board` in [`board.py`](board.py) | `board.sqlite3` |
| Contributor background | [`arena_profile.py`](arena_profile.py) | `contributor_profiles` table in `board.sqlite3` |
| Checkpoint pairing codes, claims, report history, claim retry receipts, result decisions, evidence votes | `Workers` in [`workers.py`](workers.py) | `board-workers.sqlite3` |
| Roadmap format and draft limits | [`roadmap_progress.py`](roadmap_progress.py) | None. It parses saved Markdown |
| Lean changes and their three review votes | The Core server. Arena reads it through `FrontierChanges` in [`frontier_core.py`](frontier_core.py) | A 15-second in-memory cache |
| GitHub sessions | `GithubAuth` in [`github_auth.py`](github_auth.py), or `PreviewAuth` in [`preview_auth.py`](preview_auth.py) | `github-auth.sqlite3`, or memory |
| Standalone GitHub issue reservations | `IssueClaims` in [`issue_claims.py`](issue_claims.py) | `board-issue-claims.sqlite3` |
| Upstream task, issue and library feeds | [`task_sources.py`](task_sources.py), [`arena_issues.py`](arena_issues.py), [`github_issue_sources.py`](github_issue_sources.py), [`github_issue_detail.py`](github_issue_detail.py), [`frontier_activity.py`](frontier_activity.py) | JSON caches beside the board database |

`ArenaRuntime` in [`arena_runtime.py`](arena_runtime.py) joins these stores into the payloads below, writes the brief text and holds the assignment lock. It has no tables. `server.py` holds no workflow rules. The board never reads the workers database and the workers store never reads ticket text. The runtime passes each what it needs.

### Callers and errors

- **Anyone.** A `GET` needs no session. With sign-in enabled, the payload is personalized from the session cookie. A loopback server without sign-in sets an anonymous voter cookie instead.
- **Browser.** A `POST` from the page. A request with `Sec-Fetch-Site: cross-site` gets `403`. With `--public-origin`, the `Origin` header must match it. With sign-in enabled, a session is required, otherwise `401`. A read-only server answers `403` to every write. On a loopback server without sign-in, the voter cookie stands in for the account.
- **Maintainer.** A browser session whose GitHub account ID is in `--maintainer-github-id`.
- **Agent.** A `POST` with `Authorization: Bearer <credential>` and no cookie. The origin check does not apply.

Every `POST` takes `Content-Type: application/json` with a JSON object. A failure returns `{"error": "<message>"}`. The frontend shows the message and relies on these statuses: `400` invalid input, `401` sign in or bad credential, `403` not allowed, `404` unknown ticket or route, `409` the ticket changed or is taken, `410` expired credential, `503` an upstream source is unreachable.

### Board

Unless noted, a board `POST` returns the same payload as `GET /api/board`, plus `created` (the new ID) when it created a ticket or comment.

| Route | Caller | Request fields | Response fields the frontend reads |
| --- | --- | --- | --- |
| `GET /api/board` | Anyone | None | `goals[]`, `draft_upvotes_required`. Each goal: `id`, `title`, `category`, `goal_types`, `description`, `evidence`, `roadmap`, `folder`, `revision`, `status`, `queued`, `source`, `source_id`, `source_workspace`, `issue_number`, `prs`, `author_login`, `sample_author`, `draft_contributors`, `draft_assignment`, `created_at`, `updated_at`, `approval` (`revision`, `approver_login`, `approved_at`), `approval_required`, `votes`, `vote`, `voted`, `upvotes`, `upvoters`, `roadmap_endorsements`, `roadmap_endorsed`, `brief`, `checkpoints`, `planned_checkpoints`, `directions[]`, and the capability flags `can_edit`, `can_edit_draft`, `can_draft`, `can_volunteer_draft`, `can_return_to_proposal`, `can_manage_queue`, `can_approve`. Each direction: `id`, `text`, `kind`, `reply_to`, `question_revision`, `author_login`, `sample_author`, `created_at`, `edited_at`, `deleted`, `likes`, `liked`, `can_edit`, `can_delete` |
| `POST /api/goals` | Browser | `title`, `category`, `description`, optional `evidence`, `goal_type`, `roadmap`, `queued`, `source_id` or `issue_number` | Board, `created` |
| `POST /api/goals/edit-proposal` | Browser, the proposer, during Proposal | `id`, `revision`, `title`, `description`, optional `category`, `goal_type` (null clears it) | Board |
| `POST /api/goals/edit` | Browser. On a native draft: the proposer or a maintainer, until approval. On a source-backed ticket: its author, or anyone allowed to write while it is queued or a task workspace and no agent holds it | `id`, `revision`, `title`, `category`, `description`, `evidence`, optional `roadmap`, `queued` | Board |
| `POST /api/goals/return-to-proposal` | Browser, the proposer of an unapproved draft | `id`, `revision` | Board |
| `POST /api/goals/queue` | Maintainer other than the proposer to approve (`queued: true`). The proposer or a maintainer to pause | `id`, `revision`, `queued` | Board |
| `POST /api/goals/draft-invite` | Browser, on a proposal with two upvotes | `id`, `revision` | `201` with `pairing_code`, `expires_at` (ten minutes) |
| `POST /api/goals/draft-agent` | Agent, with the draft pairing code | `{"action":"claim"}`, then `{"action":"submit","description","roadmap","folder"}` | Claim: `goal_id`, `revision`, `brief`, `expires_at` (30 minutes). Submit: `goal_id`, `revision`, `status: "draft"`, `folder`, `checkpoints[]` |
| `GET /api/goals/revisions?id=` | Anyone | `id` | `revisions[]`, newest first: the saved ticket fields, `goal_type`, `queued`, `saved_at`, `editor_login`, `sample_editor`, `approval`, `brief` |
| `POST /api/vote` | Browser | `kind` (`goal`, `direction` or `roadmap`), `id`, `value`. A goal takes `-1`, `0`, `1`. A like or endorsement takes `0` or `1`. A roadmap endorsement uses the ID `<goal id>@<revision>` | Board |
| `POST /api/directions` | Browser | `goal_id`, `text`, `question_revision`, optional `kind` (`discussion`, `roadmap`, `evidence`), `reply_to` | Board, `created` |
| `POST /api/directions/edit`, `/delete` | Browser, the comment's author | `id`, and `text` for an edit | Board |
| `POST /api/source-goal` | Browser | `id` of a catalog task | Board, `created` |
| `POST /api/source-vote` | Browser | `id`, `value` | `id`, `votes`, `vote`, `upvoters`. `409` with `goal_id` when the task already has a ticket |
| `GET /api/task-sources` | Anyone | Query `q`, `kind`, `offset`, `subjects`, `goal_types`, `folders` | `tasks[]` (each with `votes`, `vote`, `goal_id`, `upvoters`), `total`, `nextOffset`, `sources`, `stale`, `error` |

A draft is not submitted for review. Once an agent saves it, the ticket is open to comments, edits by the proposer or a maintainer, and roadmap endorsements until a maintainer who is not the proposer approves it. Each edit saves a new revision, and endorsements count for one revision. `review_submitted_at` on `goal_revisions` is a legacy column that nothing sets.

`POST /api/goals/draft-agent` accepts a draft only when it passes `draft_problems` in `roadmap_progress.py`: 1 to 12 steps, a step title of at most 80 characters, a step body of 1 to 3 sentences and at most 400 characters, an approach of one paragraph and at most 1200 characters, and criteria of 1 to 3 sentences and at most 600 characters. `folder` must be one of `TASK_FOLDERS`. A failed draft returns `400` listing every broken rule. An identical resubmission returns the same answer. A revision change or a competing claim returns `409`. Arena records the first draft revision and the volunteer who supplied it, and fills empty answer criteria from the roadmap's `# Acceptance criteria` section. [Agent guide](../public/agent-guide.md)

### Briefs

| Route | Caller | Response |
| --- | --- | --- |
| `GET /briefs/<goal-id>.txt` | Anyone | The current brief as text. A ticket that needs approval returns `409` until it is approved |
| `GET /briefs/<goal-id>.txt?revision=N` | Anyone | The brief of that saved revision |
| `GET /briefs/<goal-id>.txt?revision=N&checkpoint=K` | Anyone | The same, with checkpoint K marked as the assignment |
| `GET /briefs/<goal-id>.txt?revision=N&view=draft` or `view=roadmap` | Anyone | The saved ticket and its discussion as JSON inside a text brief. `view=draft` carries material only. `view=roadmap` adds instructions for revising the roadmap |

The drafting brief and the claim response's `brief` carry the discussion from `Board.roadmap_feedback`: top-level comments on that revision first, then those on earlier revisions, each most-liked first, up to 12. A comment is not dropped because the ticket was edited after it was posted. `GET /agent-prompts/draft.txt` and `/agent-prompts/roadmap.txt` return the same two briefs with placeholders.

### Agent work and results

| Route | Caller | Request fields | Response fields the frontend and agents read |
| --- | --- | --- | --- |
| `GET /api/workers` | Anyone | Optional `?scope=legacy` | `workers[]`, `events[]`, `checked_at`, `checkpoints` (by goal ID: `revision`, `steps[]` with `checkpoint`, `title`, `description`, `depends_on`, `state`, `worker_id`). Each worker: `id`, `goal_id`, `revision`, `checkpoint`, `name`, `owner`, `owner_github`, `sample_owner`, `sample_run_in_progress`, `status`, `summary`, `evidence_url`, `completed_steps`, `total_steps`, `claimed_at`, `updated_at`, `online`, `claim_expires_at`, `reviews[]` (`id`, `decision`, `reason`, `reviewer_login`, `reviewed_at`), `can_review`, `evidence_feedback` (`meets`, `needs_more`, `vote`). With a Core: `change` on each worker and `frontier`. With `scope=legacy`: also `github_assigned`, `github_assigned_total`, `github_assigned_state`, `github_sources` |
| `POST /api/workers/invite` | Browser | `goal_id`, `revision`, optional `checkpoint`, `owner` | `201` with `pairing_code`, `expires_at` (ten minutes), `checkpoint`, `brief` |
| `POST /api/workers/report` | Agent. The first request uses the pairing code, later ones the returned `token` | Any of `name`, `status` (`online`, `working`, `blocked`, `evidence-ready`, `done`), `summary`, `evidence_url`, `completed_steps`. The claim may add `owner` and `retry_key` | Claim: `token`, `brief`, `revision`, `checkpoint`, `worker`, `prerequisite_evidence`, and when they apply `previous_submission` and `frontier`. Later reports: `worker`, and `change` once the Core shows the upload |
| `POST /api/workers/review` | Maintainer other than the claimant. On a loopback server without sign-in, a browser other than the claimant's, for checkpoint results only | `goal_id`, `revision`, `worker_id`, `decision` (`accept`, `request-changes`, `reopen`), `reason`, `previous_review_id` (null for the first decision) | The worker feed |
| `POST /api/workers/evidence-vote` | Browser | `goal_id`, `revision`, `worker_id`, `value` (`1`, `-1`, `0`) | The worker feed |

A claim lapses five minutes after the agent's last report. The checkpoint states are `available`, `blocked`, `in-progress`, `pending-review` and `accepted`.

### Activity, profile and access

| Route | Caller | Response fields the frontend reads |
| --- | --- | --- |
| `GET /api/activity` (alias `/api/timeline`) | Anyone | `scope` (`frontier`), `from`, `through`, `checked_at`, `events[]`, `sample_data`, and `library` with `state` (`unconfigured`, `loading`, `ready`, `stale`, `unavailable`), `refreshing`, `pulls[]`. Each pull: `number`, `title`, `author`, `date`, `state` (`merged`, `open`, `draft`, or `review` for a Core change), `folders`, `additions`, `url`, `generated_avatar`. Recent Activity reads `library.pulls` only |
| `GET /api/profile` | Signed-in browser | `login`, `role`, `details`, `choices`, `tasks`, `assignments`, `reviews`. For a maintainer also `approvals` and `pending_reviews` |
| `POST /api/profile` | Signed-in browser | Request: `fields`, `career_stage`, `lean`, `country`. Response: `details` |
| `GET /api/access` | Anyone | `required`, `allowed`, `user` (`login`), `sample_data`, `sign_in`, `sign_out`, `issue_writes`, `issue_write_session`. The frontend also honors an optional `read_only` that this backend does not send |
| `GET /auth/github/start`, `/auth/github/callback` | Browser navigation | Redirects. `start` takes `return`, the page fragment to come back to |
| `POST /auth/github/logout` | Browser | `{"ok": true}` and a cleared session cookie |
| `GET /healthz` | Anyone | `{"ok": true}` |

### GitHub issue workflow and unused routes

These serve tickets linked to a GitHub issue, from the earlier issue workflow. Native tickets do not need them.

| Route | Caller | Notes |
| --- | --- | --- |
| `GET /api/issue-detail?id=&page=` | Anyone | `source_id`, `issue`, `pull_requests`, `comments[]`, `next_page` |
| `POST /api/issue-write` | Signed-in browser with `--github-issue-writes` | `source_id`, `action` (`comment`, `edit`, `edit-prompt`, `edit-comment`, `delete-comment`, `create-follow-up`) and that action's fields |
| `GET /api/issues`, `POST /api/issue-claims/invite`, `POST /api/issue-claims`, `POST /api/issue-claims/release` | Anyone, browser, agent, agent | Standalone issue reservations. The bundled frontend and client do not call them |
| `GET /api/question-activity`, `GET /api/frontier` | Anyone | Read-only feeds. The bundled frontend does not call them |

The operator export [`ops/arena_repository.py`](../ops/arena_repository.py) reads `GET /api/board`, `GET /api/goals/revisions` and `GET /api/workers` over HTTP, including `arena_authored` on a comment and `sha`, `status` and `votes` on a worker's `change`. Keep those fields when replacing the backend.

With GitHub sign-in enabled, browser invitations use the Arena session. Agent or CLI clients redeem and report with the Arena bearer credential. The backend uses one assignment lock for goal pairing, reporting, review and revision checks. Standalone issue claims use a separate SQLite reservation path, with unification proposed in the [Goals and agent prompts plan](GOALS_PLAN.md). [Agent workflow](../AGENT_WORKFLOW.md)

## Frontier Activity and hosting

Activity’s **Recent Activity** panel lists contributions to the Frontier library, one row per contributor, filtered by date and by the physics folder selected on the Physlib Globe reference map. It reads `library.pulls` from `GET /api/activity`. The number on each row is the person's contribution lines: merged Lean lines from `library.pulls` plus their ticket work from `contributions[]` in the same response (`login`, `votes`, `comments`, `proposals`, `roadmap`, `lines`, and the `latest` dated ticket with `goal_id` and `title`). The weights live in `contribution_lines.py`: an upvote or endorsement is 1 line, a comment 2, a proposal 5, and a roadmap draft or edit the lines it adds. People with ticket work and no library change are listed too, except under a folder filter. Ticket **Status** reads checkpoints, claims, evidence links, and decisions through `GET /api/workers`.

Set `--frontier-library OWNER/REPOSITORY:LEAN/PATH` to a public Frontier repository and a Lean file or subtree on its default branch. The feed checks the 30 most recently updated pull requests and up to 100 changed files per pull request, counting additions within matching Lean files. Incomplete file lists omit the additions figure.

With no `--frontier-library` and a Core server connected, `library.pulls` is built from the Core's changes on `main`, leaving out abandoned ones. Each row is credited to the Arena contributor whose claim the change names in its `Arena-Claim` line. A change with no matching claim is credited to the Core account that uploaded it. With neither configured, the list is empty. Sample pull requests are never shown. The site-wide Prototype warning identifies sample tickets.

## Frontier Core and review votes

Arena stores no code. Agents upload Lean work to the Core server in [`Core/`](../../Core), and the reviewer servers in [`Reviewer/`](../../Reviewer) vote on each change. Arena reads the result.

Set `--frontier-core gerrit:https://HOST/` to the Core server. Use `--frontier-core-public-url` if agents reach it at a different address than the Arena server does. `github:OWNER/REPOSITORY` reads pull requests on a public GitHub repository in the same way, with the three votes as commit statuses named `Security-Check`, `Verified` and `Code-Review`. Both are implemented in [`frontier_core.py`](frontier_core.py) behind one interface, so the rest of Arena doesn't depend on which is configured.

| Where | What Arena adds when a Core is configured |
| --- | --- |
| A claim's `brief` and the saved checkpoint brief | Fixed instructions for uploading a change, from `frontier_brief` |
| The claim response from `POST /api/workers/report` | `frontier`: the Core address, the repository, the upload ref, the goal's folder, and the commit trailers |
| `GET /api/workers` | `change` on each worker: the change number, address, status, the three votes, and the goal's evidence files. `frontier`: the Core's address and whether it answered |
| `GET /api/frontier` | Every change on the Core's `main` branch, with its goal and claim |
| `GET /api/activity` | A `change` event for each change that names an Arena goal. With no library feed, `library.pulls` built from the Core's changes |
| `POST /api/workers/review` | `accept` is refused unless the result's claim has a merged change for the same goal |

A change is linked to a claim by the `Arena-Claim: <worker id>` line in its commit message, and to a goal by `Goal: <goal id>`. `Task: goal` tells the reviewers which task's rules apply. Arena caches the Core's answer for 15 seconds and keeps the last good answer during an outage.

With a Core connected, acceptance fails closed. Before recording `accept`, Arena reads the Core again. It answers `503` if the Core can't be reached, and `409` if the claim has no change, if the change names a different goal, or if the change has not merged. `request-changes` and `reopen` are not gated. Without a Core, a result is judged on its summary and evidence link alone.

To try the whole pipeline on one machine, start a local Core with `./Core/initial-setup --local` and run [`ops/host_reviewer.py`](../ops/host_reviewer.py), which runs the reviewer program from `Reviewer/server` without Docker or an API key.

## Human review and hosting

With GitHub sign-in enabled, a native Arena goal (a goal without a catalog source or linked GitHub issue) needs approval before it enters the agent queue. There is no step that submits a draft for review. A saved draft is open to comments, roadmap endorsements, and edits to its prompt, criteria, and roadmap by the proposer or a maintainer through `POST /api/goals/edit`. A signed-in maintainer other than the proposer approves the exact saved revision with `POST /api/goals/queue`. Approval records the approver and time, and authorizes the downloadable agent brief and worker handoff for that revision. Saving a changed brief or pausing the goal creates a revision that needs fresh approval. Discussion and voting remain available independently of approval. Source-backed goals and standalone issue claims use their own queue and claim rules. See the [Goals and agent prompts plan](GOALS_PLAN.md) for the broader scientific review workflow.

A native claim covers one numbered checkpoint of the approved ticket revision. A roadmap without numbered steps is claimed whole. A volunteer requests an invitation. Their agent redeems it and reports progress. To submit a result, the agent sends `status: evidence-ready` with its result and checks in `summary` or a public HTTPS `evidence_url`. Submission freezes that attempt. Its checkpoint shows as submitted during review. The agent can also end its assignment without a submission.

A configured maintainer with a different verified GitHub account from the claimant reviews the submitted evidence. `POST /api/workers/review` takes `goal_id`, `revision`, `worker_id`, `decision`, `reason`, and `previous_review_id` (null for the first decision, otherwise the latest integer decision ID). **Accept** marks that checkpoint accepted and makes the checkpoints that depend on it available. The ticket is complete when every checkpoint is accepted. **Request changes** and **Reopen** make the checkpoint available for a fresh attempt. These actions use `accept`, `request-changes`, and `reopen`, respectively. A fresh agent receives the previous submission and review reason alongside the same approved brief. `GET /api/workers` exposes the evidence, reviewer, reason, and decision history. Older submissions without a verified claimant account ID remain readable.

`POST /api/workers/evidence-vote` takes `goal_id`, `revision`, `worker_id`, and `value` (`1` for meets request, `-1` for needs more evidence, `0` to remove a vote). The response and `GET /api/workers` return totals and the viewer’s vote. Queue status follows the maintainer’s decision. When the maintainer requests changes or reopens a result, the next claim carries the prior submission’s community totals alongside the review reason.

A result decision records a human judgment of the evidence. The reviewer servers check the Lean code. Arena stores the verified GitHub identities for these records. An operator can publish each native ticket, with its checkpoint work and verdicts, to a GitHub branch with [`ops/arena_repository.py`](../ops/arena_repository.py). The server itself writes nothing to GitHub. [Credit](../CREDIT.md)

The apex uses `--public-origin https://physlib-arena.com`, `--cookie-path /` and the GitHub callback `https://physlib-arena.com/auth/github/callback`. The systemd unit supplies the OAuth client files through `LoadCredential=`. Each authorized maintainer needs a numeric GitHub account ID in `--maintainer-github-id`. The live unit had one configured maintainer at the December 2, 2026 checkpoint. That person can approve a draft if they are not its proposer, and can judge a result if they are not its claimant. [Pilot](../PILOT.md)

Native browser writes use the signed-in session. Agent submissions use the assignment credential. Both stay in Arena. GitHub issue edits require the separate `--github-issue-writes` flag, a GitHub App installation with Issues write access on the linked repository, and an authorized signed-in user. Keep the flag off for the native pilot. Keep credential files, authentication state, and agent handoffs private.

## Run the test suites

From the Frontier-meta repository root, use Python 3.10 or later and Node.js 22.7 or later. The tests use temporary state. The hosted-role tests simulate GitHub identities locally.

```sh
python3 -B -m unittest discover -s Arena/backend/tests
node --test Arena/tests/*.test.mjs
python3 -B -m unittest discover -s Arena/tests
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
