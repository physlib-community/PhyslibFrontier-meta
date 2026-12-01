# Arena workflow from physics question to reviewed evidence

A Goal is a physics question, a result to formalize, or a research objective. Its
Arena thread brings together the question, competing approaches, the work people
have agreed to pursue, and the evidence and decisions that follow. A Goal can
stay open for discussion with no roadmap. A roadmap can produce several
reviewed results while the original question remains open.

## Workflow at a glance

```mermaid
flowchart LR
    Q["Question and discussion"] --> A["Approach proposed for review"]
    Q --> B["Alternative approach"]
    A --> R["Human review of question, approach, and roadmap"]
    R --> T1["A · Locate the theorem"]
    T1 --> T2["B · Review its assumptions"]
    T1 --> T3["C · Review the derivation"]
    T2 --> T4["D · Assemble the result"]
    T3 --> T4
    T4 --> C["Candidate and evidence"]
    C --> V["Independent checks and physics verdict"]
    V -->|Request changes| C
    V -->|Accept within scope| E["Reviewed evidence on the Goal"]
```

The task labels use the oscillator example below. Each dependency unlocks
work only after the required result has been accepted. A requested change
returns to the same brief with a new candidate revision.

## Implementation status

| Stage | What the checkout supports |
| --- | --- |
| Baseline at `ce8c7ab` | Native question list and stable Goal links, proposals, interest votes, individual comments under **Approaches & discussion**, and question revision history. Goals can link to an existing source. Activity has a Physlib PR feed and timeline. |
| This local slice | Question Activity reads native revisions and current comments from the Board. Links open the exact saved revision or the current discussion entry inside its Goal. New comments in the native form record their starting question revision. |
| Proposed workflow below | Structured approaches, scoped human decisions, versioned roadmaps with dependencies, exact work briefs and leases, candidate and evidence intake, independent checks, result decisions, and publication. These require new records and authorization. |

The Board serves `GET /api/board`, `GET /api/goals/revisions?id=…`, and the
existing proposal, vote, and direction writes at `/api/goals`, `/api/vote`,
and `/api/directions`. The intake field named `evidence` holds the prospective
answer criterion and supporting context. A direction is a mutable, deletable
comment with a Goal ID. A Goal revision is a saved snapshot of its fields and
queue flag. A queue toggle creates a revision. A comment or a vote does not.
Legacy `proposed` and `accepted` values and the author-controlled `queued`
flag have their existing display meanings. They supply no admission, readiness,
or scientific review decision. The existing worker invitation and issue claim
paths use different stores. [Board](backend/board.py) · [API](backend/server.py) ·
[Worker reports](backend/workers.py) · [Issue claims](backend/issue_claims.py)

## Collaborate on the physics prompt

1. **Propose a question.** Provide the physical question, model and domain,
   assumptions, sources where available, and what would count as an answer.
   Let an interested reader see the question and discuss it immediately.
   Interest votes help prioritize attention and leave all review decisions
   untouched. Existing issue links can supply context or track implementation.
2. **Propose an approach.** A participant can turn a discussion contribution into
   a named approach. Its draft specifies what to establish, what to assume,
   which sources and alternatives matter, and how to tell success from a weaker
   result. Replies can propose edits, ask for a missing assumption, supply a
   counterexample, or recommend a different approach. Keep competing approaches
   independently visible on the same question. Support a reviewer opening a
   diff from an approach revision to its predecessor while keeping the original
   discussion beside it.
3. **Record a scoped human decision.** An authorized physicist reviews a
   particular Goal revision for coherent scope, source fidelity where
   applicable, and a meaningful answer criterion. Admission makes that
   revision eligible for roadmap approval. A separate decision on a particular
   approach revision may endorse pursuing it, request changes, or decline it
   with a reason. The reviewer can endorse more than one approach. A reviewer's
   authority is checked on the server. Someone who authored a proposed scope
   needs a different authorized reviewer to approve it. A revision displays
   its own decision so a later edit, popularity, or a favorable comment cannot
   silently acquire approval.
4. **Develop a roadmap for an endorsed approach.** Contributors propose a
   decomposition and discuss the tasks, boundaries, and dependency edges.
   An authorized reviewer approves an exact roadmap revision for the admitted
   question and endorsed approach. Work enters the ready queue task by task as
   its prerequisites and exact handoff are approved.

The native form shows **Comment on revision N** and keeps N fixed while the
draft is open. The server validates that N belongs to the Goal. Edits preserve
the starting revision. Old comments and submissions from older clients can
have an unknown starting revision. Comments have stable IDs while present
and expose current text. The Board stores no historical comment bodies.

Add structured approaches as opt-in records linked to the existing Goal.
When a comment is used as a starting point, link the original direction and
give the approach its own authored wording and revision history. Freeze the
cited approach text and source references in the reviewed revision. Further
changes use a proposed revision and an explicit save. The current discussion
can continue while the reviewed snapshot remains available through its history.

TheoryBench provides three patterns for Arena to adapt. Its Mattermost
ticket detail links directly to the originating question, message, or thread.
Its repository browser links to a file at a specific commit and line, and its
assignment service saves the approved prompt and resource context with the
queued work. Arena can apply Apache Answer's specific-answer focus to a
discussion entry within a question while retaining its own scoped physics
review. These are patterns from TheoryBench's `tickets.tsx`,
`github_context.ts`, and `theorybench_assignment.go`.

## Record identities and scope

Use the native Goal ID as the stable public identity. All identifiers in an
evidence chain are server-issued or validated against existing records. Make
the following records additive to the Board. They may share its SQLite
database during the pilot.

| Record | Required binding and contents |
| --- | --- |
| Question revision | `(goal_id, goal_revision)`, the existing saved snapshot, containing question, source, assumptions and answer criterion. Preserve historical revision numbers. |
| Approach revision | `(approach_id, revision)` under one Goal and an exact question revision. Include preceding revision, full prompt, source links, assumptions, acceptance criteria, author, and time. Optionally reference the original direction ID. |
| Roadmap revision | `(roadmap_id, revision)` under an exact question and approach revision. Store its editor, time, task revisions and dependency edges as a snapshot. |
| Task revision | Stable task ID across roadmap revisions and immutable version for each changed brief. Include the target statement or deliverable, assumptions and exclusions, evidence required, checks, source locators, and pinned base and toolchain where applicable. An edge names the prerequisite task revision and required output. |
| Work brief | Immutable rendering of the exact task, question and approach references, scope, selected accepted prerequisite result IDs and digests, and exact input versions. Store its format version and digest. Display and copy this saved payload. |
| Decision | Authorized actor, role, timestamp, outcome, reason, and exact target revision. Use separate decision kinds for question admission, approach endorsement, roadmap approval, brief approval, physics result review, and question closure. A revised decision references the decision it supersedes. |
| Lease and attempt | Scoped lease or existing-work intake, bound to one approved brief. Record claimant, relevant timestamps, state and provenance. An attempt can have successive immutable candidate revisions. |
| Candidate and evidence | Exact attempt and brief IDs, pinned artifact identity and digest, immutable evidence manifest, submitter and responsible contributors. The manifest maps deliverables to source locations, assumptions, claims, checks, and limitations. |
| Verification receipt | Exact candidate and evidence manifest, pinned environment, check specification, observed outcome, report location, verifier, and timestamp. Record verification separately from a result decision. |
| Promotion | Accepted candidate and verdict IDs, target repository or registry, immutable resulting artifact identifier, and maintainer action. |

A reviewer sees the exact material their decision covers. Approaches and
roadmaps can be saved against an earlier question for comparison. A new
question revision must be admitted before it becomes the basis for new work.
Apply the same rule to a revised approach or roadmap. Show historical
decisions with their original snapshots, and mark a superseded path when it
is selected from history. The pilot can keep one approved current roadmap
per endorsed approach. Work already claimed on a superseded roadmap retains
its original brief and can be reviewed as historical work. New claims use
the current approved path. If a dependency or approval is withdrawn, stop new
claims through it and flag active work for review.

## Compile a roadmap into ready work

- Validate that all task revisions and edges belong to the selected roadmap
  snapshot. Reject missing endpoints, self-dependencies, and cycles on the
  server, returning the tasks needed to fix the draft. The graph and accessible
  list use the same edge and readiness data. Selecting a task shows its brief,
  required output, and the prerequisites that still block it.
- Approve the roadmap structure and task scopes together. Materialize each
  work brief once the named prerequisite outputs have been accepted and
  selected. The reviewer approves those exact bytes before dispatch. A root
  task can have its brief approved in the same action that approves the
  roadmap. A task with prerequisites can be approved when its review preview
  includes those inputs. A different prerequisite artifact creates a
  different brief. A valid roadmap can contain parallel branches.
- The server derives readiness from the currently approved question, approach
  and roadmap, an approved brief with valid accepted inputs, and absence of
  an active lease or a submission awaiting decision for the same task identity.
  Interest can rank ready tasks. Relevant blockers, pending checks, and
  decisions remain visible on the Goal. Progress on one task never becomes a
  Goal-wide resolution by implication.
- Signed-out readers can copy a published brief without receiving a credential.
  A signed-in volunteer can request a short-lived one-use claim ticket. Core
  rechecks the brief digest, approvals, dependency validity and reservation
  state when the ticket is redeemed. Consume the ticket and create the lease
  in one transaction, using a uniqueness constraint on active reservations
  for the task identity. Support renewal, release, and expiry. A consumed or
  stale ticket gives an explicit conflict, and a replacement worker receives
  a separate attempt. A worker may voluntarily stop. Their progress and
  submitted evidence retain their original provenance.
- Keep legacy issue and worker entry points for legacy work. A native task in
  the reviewed workflow must pass the same readiness and reservation check
  through every dispatch entry point. Legacy author queue state cannot use
  that route. The reviewed brief captures source excerpts or immutable
  references as needed. A later upstream issue edit cannot replace the
  instructions a volunteer copied and a reviewer approved.

## Submit and review evidence

Humans, local agents, and hosted Writers can execute an approved brief. A
contributor may also submit existing work, including a fork, a private
repository shared with the review team, a patch, a Lean file, or a calculation
or derivation developed elsewhere. Give existing work a separate intake
option. Record its origin and contributor, pin a commit or ingest and hash
the supplied artifact, and have an intake reviewer map it to an existing
approved brief or prepare a matching scope for approval. Existing work can
go directly from that approved scope to candidate review without a writing
lease. Invite a new question where no existing scope fits. Preparation and
cleanup can create new candidates with explicit derivation from the original.
A branch name or moving PR URL can help someone find the work. The review
target also needs its immutable revision.

The submitter shows how the candidate addresses the brief, links the exact
theorem, derivation, or calculation, and identifies unproved steps and
limitations. This record is the Arena entry for `GoalEvidence`. An evidence
agent can help assemble the manifest. A writer report can mark evidence
submitted but cannot create a verification receipt or a verdict.

- **Independent checks.** A verifier distinct from the writer runs the approved
  check in a pinned clean environment with the available base, dependency
  manifest, toolchain, approved target and exact candidate. For a Lean result,
  record the command, toolchain, dependency versions, observed exit status,
  relevant axiom and `sorry` checks, and a receipt or log digest. For a
  source audit or a non-Lean deliverable, the brief defines its own check and
  an authorized reviewer records why Lean verification does not apply.
  An unavailable environment or inconclusive check remains pending.
- **Independent physics review.** An authorized physicist who did not
  contribute to that candidate compares the exact premises, conclusion and
  evidence with the brief and question. The verdict can accept within scope,
  request changes, or reject. Require a reason and supporting references.
  Disclose conflicts and reassign when necessary. Store disagreeing reviews
  with attribution and preserve the decisive review and its authority.
  A later amendment or adjudication appends a decision with a reason.
- **Acceptance and promotion.** A result can satisfy a roadmap dependency when
  the configured checks and authorized physics decision support the same
  candidate and evidence manifest. A changed artifact or material evidence
  manifest requires fresh checks and review. Acceptance records what the
  task established. A separate decision links accepted results to the
  original question's answer criterion and states any remaining gaps. A
  maintainer can then promote accepted work through the protected Frontier
  or upstream repository path and record the resulting commit. Repository
  review and merge have their own status.

## Arena pages and Activity

The Goals list remains a list of native questions. Show the question, field,
interest and actual discussion counts, and any review or progress state
derived from recorded decisions. The detail page opens on the question,
sources, assumptions and answer criterion. It then shows approaches and
discussion, versioned roadmap, attempts and evidence, and exact checks and
decisions as records appear. The ready queue is a view of approved handoffs.
Questions with open discussion remain discoverable while the queue is empty.

Keep the existing `#goal-<id>` and issue-backed routes. The local slice uses
`#question/<id>/revision/<number>` and `#question/<id>/comment/<id>`. Open the
containing Goal before selecting a revision or discussion entry on direct
load or browser Back. A deep link must open even when a list filter would
otherwise hide the parent. If a selected comment is removed, show the
containing question when it remains public. For structured approaches and
work history, resolve the specific revision within the authorized Goal and
maintain a revision link alongside the current thread link.

The native Activity lane reads `GET /api/question-activity` independently of
the Globe and the public PR feed. It shows saved Goal revisions and surviving
comments, with undated history identified as such. An edited comment projects
its current text and edit time. Historical comment versions and deletion
tombstones require new records. A contribution link from a PR to a Goal
requires an actual relationship. The local AMPS fixture links PR #2193 as
related work. Linking to a specific approach or comment additionally
requires that the Goal owns the target. [Arena API](backend/server.py) ·
[Repository Activity feed](backend/activity.py)

As reviewed records are added, project attributable events for published
approaches, roadmap and brief decisions, submissions, verification and
physics decisions, and promoted artifacts. Give each event a stable record ID,
time if known, actor display when publishable, and links to the Goal and the
exact public object. Backlinks on the Goal let a reader trace the same chain
from question to work. Keep the same event ID across refresh and retries.
Treat GitHub PR metadata as repository history. Requested reviewers, merger
status, and textual similarity supply no Arena evidence or review.

## Service boundaries and public data

Arena owns the public question and discussion experience and renders authorized
projections of work and evidence. The Goals database owns the record and
decision history. Core validates workflow transitions, coordinates leases
and handoffs, and assembles review packets. A Writer receives an exact brief
and submits candidate material. A Reviewer receives the immutable packet and
returns an attributed receipt or verdict through the corresponding authorized
role. Joseph Tooby-Smith's Core, Writer and Reviewer directories are role
placeholders. The prior design review observed his proposed `frontier.toml`
with separate core-server and goal-database entries. The service split can
follow a single-process pilot using the existing Board backend.
[Core](../Core/README.md) · [Writer](../Writer/README.md) ·
[Reviewer](../Reviewer/README.md)

The [ecosystem diagram](public/about-ecosystem.png) describes question intake,
work on Physlib-frontier, and evidence assembled into GoalEvidence. The
[execution diagram](public/about-arena-build.png) describes approval, exact
handoff, independent verification, physicist review, and protected promotion.
Its issue-centered identity belongs to the earlier [backend plan](backend/GOALS_PLAN.md).
The native Goal and approved task revisions are the identity of the proposed
workflow. External issues, PRs, and local artifacts remain valid inputs.

Publishing a question or comment sends its text to the current public Board.
Make that visible before submission. Current Board data can include author
or editor logins and verified positive voter attribution. Keep private drafts
and candidate artifacts in storage with explicit access controls. Give
reviewers access to the required revision and record publication consent for
excerpts, identities, attachments and linked receipts. Apply the same
visibility checks to direct detail links and to Activity discovery. Use
explicit public field projections, including for work associated with an
otherwise public Goal. Keep worker tokens, identity keys, internal endpoints,
private source and log URLs, and unapproved text out of public APIs, copied
briefs, and Activity. An independently checked private result can display a
publisher-approved summary and its access limits. A controlled withdrawal
removes affected content from public projections and leaves a tombstone for
the decision and dependency history where permitted.

## Pilot implementation order

1. Keep the existing Board reads and writes. Add an authorized detail read
   keyed by Goal ID, including published workflow records and read-only
   historical revisions. Add workflow writes for revision drafts and typed
   decisions. Require each draft save to name its base revision. On a stale
   save, return a conflict with the new head while retaining the draft.
2. Extend that detail read with the roadmap, task dependencies, blockers,
   and approved briefs. Give dispatch, reservation, and submission a single
   server-side transaction path. A ticket, lease, or retry key must be scoped
   to the specific operation and record. Generate the queue from that same
   path so its availability agrees with actual claims.
3. Add authorized writes for candidate submissions, independent receipts,
   and physicist verdicts. A verdict names its input receipts and candidate.
   Include published versions in Activity only after record and visibility
   checks succeed. Exercise the pilot with existing local fixtures and
   isolated reviewer roles before enabling public workflow writes.

## Example and pilot checks

**Does an ideal harmonic oscillator conserve energy?** Use the example from
the bundled [demo data](public/goal-demo.js) to exercise the contracts. The
proposed task is one-dimensional and assumes constant mass and spring
constant. For a sufficiently smooth trajectory obeying
`m x'' = -k x`, differentiate `E = m (x')² / 2 + k x² / 2` to obtain
`E' = x' (m x'' + k x) = 0`. A discussion reply can propose a
time-translation argument as an alternative. The scope reviewer chooses
which explanation should be written and preserves the alternative.

In the proposed roadmap, task A locates the exact pinned Physlib declaration.
Tasks B and C use the accepted output of A to explain its actual Lean
assumptions and trace the energy derivative, respectively. Task D uses both
accepted outputs to assemble the explanation and verified references. A
candidate for C that compiles by assuming energy conservation up front fails
the physics criterion. A candidate that derives conservation under the
specified equation of motion can satisfy C after review. D stays blocked
until B and C both supply reviewed outputs. A later damping approach has a
different equation of motion and requires its own scope. This is an example
of data the pilot should be able to record. The demo's displayed approval,
check, and verdict are simulated.

1. Propose a question without a GitHub issue, vote, and post a comment.
   Confirm direct Goal and discussion links, browser Back, and that Activity
   links still resolve with the GitHub feed unavailable. Open the former demo
   link and confirm that it creates no Arena decision, receipt, or activity
   record. Edit the question while a comment draft is open. Confirm the
   posted comment retains its starting revision.
2. Admit one question revision, endorse one approach, and approve a roadmap
   with a fork and join. Verify an alternative approach retains its discussion.
   Reject a cyclic roadmap. Confirm unresolved prerequisites block the join.
   Give another Goal many votes, set its legacy queue flag, and attach a
   merged PR with no scoped review. It remains absent from the ready queue.
3. Copy an exact approved brief. Edit an upstream issue or add a comment and
   confirm the saved brief stays intact. Approve a changed task and confirm an
   old unredeemed ticket conflicts. Redeem in parallel and confirm one lease.
4. Review one externally authored candidate and one candidate produced under
   a lease. Confirm a green build for a weakened statement earns no positive
   physics verdict, a receipt on a stale commit cannot apply to the new
   candidate, and a writer cannot approve their own candidate. Inspect the
   positive path through accepted task evidence and a separate promotion record.
5. Follow Activity links to a public question, surviving discussion comment,
   reviewed task and result. Check deleted targets, signed-out readers, and
   private artifact redaction using both the page and direct API requests.
