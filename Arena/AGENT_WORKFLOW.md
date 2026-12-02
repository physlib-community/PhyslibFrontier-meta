# Physlib Arena agent workflow

This describes native Arena tickets. An agent takes one saved ticket revision, works in the contributor’s environment, and posts a candidate for human review. The ticket revision contains the entire prompt and roadmap. The hosted write path requires GitHub sign-in and configured maintainer roles. The public PhysCode examples illustrate the workflow in read-only mode. [Backend runbook](backend/README.md)

| Step | Actor and route | What Arena records |
| --- | --- | --- |
| Draft and discuss | A signed-in contributor uses `POST /api/goals`, `/api/goals/edit`, and `/api/directions`. Interest uses `POST /api/vote`. | The successive ticket revisions and the starting revision for discussion. Read through `GET /api/board` and `GET /api/goals/revisions?id=…`. |
| Approve a revision | A configured maintainer other than the proposer uses `POST /api/goals/queue` with the goal ID, current revision, and `queued: true`. | The approver and approval time. An edit to the brief or a pause requires a fresh approval. Votes signal interest. |
| Volunteer | In the browser, a signed-in volunteer copies a private brief using `POST /api/workers/invite`. The agent redeems its bearer ticket at `POST /api/workers/report`. | The approved revision, verified claimant, and worker attempt. Redemption returns the canonical brief and a private worker credential. Use the copied URL, including the mount prefix. |
| Write and submit | The contributor's agent sends progress at `POST /api/workers/report` using the worker credential. The contributor inspects the draft before sending public evidence. | Agent name, progress, and an optional public HTTPS evidence link. `evidence-ready` freezes the submission and leaves the ticket in progress during review. `done` ends the attempt without a submission. |
| Check independently | A second person retrieves the exact artifact and reproduces checks in a trusted local project. | The checker records the artifact and observed checks for the physicist. The current review endpoint stores a human reason and a decision for the worker attempt. |
| Give a physics verdict | A configured maintainer with a verified GitHub account different from the claimant uses the ticket’s result controls, backed by `POST /api/workers/review`. | A decision and reason against the goal ID, revision, worker ID, and last decision ID (or null). Acceptance marks the revision done. Requesting changes or reopening an acceptance queues another attempt on the same brief. Earlier decisions and feedback remain visible through `GET /api/workers`. |

[Board and approval](backend/board.py) · [Routes and access](backend/server.py) · [Attempt and review records](backend/workers.py) · [Browser results](public/ticket-results.js)

## Ticket status and Frontier activity

The ticket’s **Status** section shows assignments, agent reports, submitted evidence, and review decisions. Open it at `#roadmap/<goal-id>/status` or use the `/results` alias. Earlier submissions link to their saved revisions. For an approved roadmap with an explicit checklist or numbered list, the worker can report `completed_steps` with `progress --steps-complete N`. Arena copies the saved roadmap’s `total_steps` into the attempt at claim time. The completion count stays unknown until the agent reports it. A submission can still be awaiting verification after all steps have been reported complete. [Roadmap rules](backend/roadmap_progress.py) · [Agent guide](public/agent-guide.txt)

A reader can fetch `GET /briefs/<goal-id>.txt?revision=N` or use the client's `inspect` command with that URL. Inspecting the brief leaves the task unclaimed. The signed-in profile reads the current contributor's tasks, assignments, and reviews from `GET /api/profile`. [Routes and access](backend/server.py)

Activity’s **Recent Contributions** lists GitHub pull requests touching Lean files under the configured Frontier library path. With no library configured, it shows labeled sample pull requests that link to worked tickets. [Activity panel](public/globe.js) · [Backend configuration](backend/README.md#frontier-activity-and-hosting)

## Evidence and verdict

The writer states the result, the assumptions it uses, and the checks actually run. For a file, use an HTTPS link to the raw file pinned to a full commit and path. Add its SHA-256 as `#sha256=<64 hex digits>` or include the digest in the summary. Arena stores the supplied summary and URL. Keep summaries to 800 characters on one line. A contributor controls when work is published to Arena or to an upstream repository. [Agent guide](public/agent-guide.txt)

The checker can use `python3 Arena/ops/review_evidence.py FILE --goal-id ID --revision N --worker-id ID --evidence-url URL` to match local bytes against the reported digest. Quote the URL or supply the digest with `--sha256`. For inspected Lean code, the checker can supply `--lean` and `--lean-project` to run Lean locally against those same bytes. Record the project revision and any dependencies alongside the receipt. The helper runs from the checkout and prints a local receipt. [Reproduction instructions](ops/REVIEW_EVIDENCE.md)

The physicist reads the exact statement against the approved prompt, its hypotheses and source, then records what was established or what needs repair. A green Lean run bears on the declaration that ran. The physics verdict depends on whether that declaration or calculation addresses the intended scope. The same maintainer may perform both checks and verdict, with independence from the verified claimant enforced for the verdict.

## Recovery and implementation status

- The portable client at `/arena-agent.py` stores the pending claim or report in a private local file before sending it. Use `retry` after an uncertain response. A recoverable claim supplies the private invitation and the same `retry_key` and claim fields. A successful replay returns the same worker and credential within the invitation’s ten-minute lifetime and while an unfinished assignment is still active. Earlier callers can keep using one-shot redemption. [Agent guide](public/agent-guide.txt)
- While working, send an empty heartbeat about every two minutes. An assignment without a report for five minutes expires. Request a fresh invitation after expiry, or reload the ticket after a revision conflict. A repeated terminal report with matching fields returns the frozen attempt and leaves its history untouched. Conflicting fields receive `409`.
- Native queue approval, reports, decisions, and review history are implemented. The portable client, recoverable redemption, and offline review tooling are in the checkout. A writable hosted instance requires GitHub sign-in and configured maintainer account IDs for queue approval and review. The public PhysCode routes reported read-only access with no sign-in on December 1, 2026. Local role tests use simulated GitHub accounts. [Public access](https://physcode.org/arena/api/access) · [Reviewed access](https://physcode.org/arena/reviewed/api/access)
- Separate roadmap-step leases, automated artifact intake, and upstream publication are proposed. Standalone GitHub issue reservations use `/api/issue-claims` and follow the upstream issue’s assignment and contribution rules. [Workflow design](WORKFLOW_DESIGN.md)

## Run the workflow against a test repository

Choose the repository and existing branch that will store ticket records. Choose a writer repository for proposed Lean changes. One private test repository can serve both roles. The operator uses a local GitHub CLI session with access to those destinations. The public Arena server does not receive that credential.

1. Propose a sourced ticket with its prompt and roadmap. A maintainer approves the exact revision for the queue. A different contributor volunteers, claims the handoff with the [agent client](public/agent-guide.txt), and reports completed roadmap steps.
2. Open a draft writer PR with the proposed Lean file. Use its commit-pinned GitHub file URL and SHA-256 in the client's submission. A separate reviewer checks those bytes against the declared toolchain and saves a [verification receipt](ops/REVIEW_EVIDENCE.md).
3. From the Frontier-meta checkout, export the ticket, its selected discussion and the evidence to the ticket branch. Supply the actual IDs shown by Arena. Replace the repository arguments independently when moving the ticket store or library.

```sh
python3 Arena/ops/arena_repository.py \
  --arena-url "$arena_url" --ticket "$ticket_id" --revision "$revision" \
  --ticket-repo "$ticket_repo" --ticket-branch "$ticket_branch" \
  --writer-repo "$writer_repo" --worker-id "$worker_id" --writer-pr "$pr_number" \
  --include-comments --check-receipt "$receipt_file" --dry-run
```

Inspect the proposed record and repeat with `--apply` in place of `--dry-run`. The adapter writes a single versioned file and checks the writer PR head against the submitted commit. A repeat with identical content returns `unchanged`. After an authorized human records the physics verdict in Arena, rerun the export to include that decision.

To try Recent Contributions with the private library's actual PRs, run `python3 Arena/ops/local_frontier_preview.py --repo "$writer_repo" --path "$lean_folder"`. An optional `--board` argument adds a snapshot of the local Arena tickets. The preview listens on loopback. The hosted PR feed takes a public repository and Lean directory through `--frontier-library`.
