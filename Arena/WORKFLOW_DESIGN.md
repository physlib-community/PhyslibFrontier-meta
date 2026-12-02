# Arena ticket workflow from prompt to reviewed evidence

In **Goals**, choose **Propose a task** to open a ticket for a physics question,
a claim to check, or a task to undertake. Debate how to frame the prompt on
the ticket, suggest different approaches, and work out the roadmap together.
Upvote tickets you want to see move forward.

An agent can pick up ready work, or you can volunteer and claim a task with
your own agent. Follow progress on the ticket and in the **Agent Queue**.
Submitted evidence goes through independent checks and physics review. A ticket
can stay open while people discuss the prompt or review individual results.

## Workflow at a glance

```mermaid
flowchart LR
    P["Propose a task"] --> Q["Debate the prompt and roadmap on the ticket"]
    Q --- U["Upvote to signal interest"]
    Q --> R["Task ready to claim"]
    R --> A["An agent picks it up"]
    R --> B["Volunteer and claim with your own agent"]
    A --> F["Follow progress on the ticket and in the Agent Queue"]
    B --> F
    F --> C["Candidate and evidence submitted"]
    C --> V["Independent checks and physics review"]
    V -->|Request changes| C
    V -->|Accept within scope| E["Reviewed evidence on the ticket"]
```

Upvotes help prioritize attention. A roadmap can contain parallel work, and
a dependent task becomes ready after its required results are accepted. A
requested change returns to the same brief with a new candidate revision.

## Implementation status

| Stage | What the checkout supports |
| --- | --- |
| Baseline at `ce8c7ab` | Ticket list and stable links, proposals, interest votes, individual comments under **Approaches & discussion**, and prompt revision history. A ticket can link to an existing source. Activity has a Physlib PR feed and timeline. |
| Roadmap preview | Selecting a native ticket expands its discussion in place on Goals. A single **Prompt and roadmap** link opens the document. The document contains the full prompt and roadmap, section links, edits, and revision history. Its **Discussion** tab opens only that ticket’s thread. **History** lists saved edits and compares each with its predecessor. The prompt is the first required section of the roadmap. Prompt and roadmap edits are saved together in the ticket revision. Activity reads native ticket revisions and current comments from the Board. Links open the exact saved revision or the current discussion entry inside its ticket. New comments in the native form record their starting prompt revision. Comments have reversible likes. The Goals view can sort all tickets by comments, upvotes, or creation date in either direction and shows the existing Agent Queue. |
| Preview walkthroughs | The cases below use published physics as source material. They show draft approaches and roadmaps with expected outputs and review criteria. Attempts and verdicts belong to the proposed workflow. |
| Proposed workflow below | Structured approaches, scoped human decisions, dependency tracking for individual roadmap tasks, exact work briefs and leases, candidate and evidence intake, independent checks, result decisions, and publication. These require new records and authorization. |

The Board serves `GET /api/board`, `GET /api/goals/revisions?id=…`, and the
existing proposal, vote, and direction writes at `/api/goals`, `/api/vote`,
and `/api/directions`. The intake field named `evidence` holds the prospective
answer criterion and supporting context. A direction is a mutable, deletable
comment with a Goal ID. A Goal revision is a saved snapshot of its fields and
queue flag. In authenticated hosting, approval records the reviewed native
ticket revision and the maintainer who approved it. Edits and withdrawals
advance the revision. Comments and votes leave it in place. Local authoring
retains the beta queue toggle for isolated development. The existing worker invitation and issue claim
paths use different stores. [Board](backend/board.py) · [API](backend/server.py) ·
[Worker reports](backend/workers.py) · [Issue claims](backend/issue_claims.py)

The Goals filters use four ticket statuses. A native ticket starts as **draft**. In authenticated hosting, an independent maintainer’s approval puts the current revision in **queued**. An active assignment or a current-revision evidence submission puts it **in progress**. An expired agent report alone cannot advance a ticket. For linked GitHub work, a closed issue with a merged closing PR counts as **done**. Native tickets still need a saved completion decision before they can appear under **done**.

### Queue approval in authenticated hosting

A signed-in participant proposes a native ticket, discusses its prompt and roadmap, and votes. An operator configures the GitHub account IDs that may approve tickets. A maintainer other than the proposer reviews a particular revision on its roadmap and approves that revision for dispatch. The board records the maintainer’s verified identity and the approval time. A subsequent content edit returns the ticket to draft. Claim issuance and redemption check the approved revision, and an active claim locks the brief. The public PhysCode beta uses the read-only service mode.

## Collaborate on the physics prompt

1. **Open a ticket.** Provide the question, claim, or task, its model and domain,
   assumptions, sources where available, and what would count as an answer.
   Readers open the document from the discussion and can link back to a particular comment.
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

The native form shows **Comment**. It retains the starting ticket revision N while the
comment is being written. The server validates that N belongs to the same Goal ID. Edits
preserve the starting revision. Old comments and submissions from older clients can
have an unknown starting revision. Comments have stable IDs while present
and expose current text. The Board stores no historical comment bodies.

Add structured approaches as opt-in records linked to the ticket's Goal ID.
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

Use the native Goal ID as the ticket's stable public identity. All identifiers
in an evidence chain are server-issued or validated against existing records. Make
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
  decisions remain visible on the ticket. Resolving a ticket requires a separate
  decision tied to its answer criterion.
- Signed-out readers can copy a published brief without receiving a credential.
  A signed-in volunteer can request a short-lived one-use claim ticket. Core
  rechecks the brief digest, approvals, dependency validity and reservation
  state when the claim ticket is redeemed. Consume the claim ticket and create
  the lease in one transaction, using a uniqueness constraint on active reservations
  for the task identity. Support renewal, release, and expiry. A consumed or
  stale claim ticket gives an explicit conflict, and a replacement worker receives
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

The Goals view lists tickets and offers a sort by comment count across the
list. Show each prompt, field, interest and comment counts, and any review or
progress state derived from recorded decisions. The existing Agent Queue is
visible in Goals. The ticket detail opens on the prompt, sources, assumptions,
and answer criterion. It then shows approaches and discussion, a versioned
roadmap, attempts and evidence, and exact checks and decisions as records
appear. The proposed ready queue is a view of approved handoffs. Tickets with
open discussion remain discoverable while that queue is empty.

Keep the existing `#goal-<id>` and issue-backed routes. The local slice uses
`#question/<id>/revision/<number>` and `#question/<id>/comment/<id>`. Open the
containing ticket before selecting a revision or discussion entry on direct
load or browser Back. A deep link must open even when a list filter would
otherwise hide the parent. If a selected comment is removed, show the
containing ticket when it remains public. For structured approaches and
work history, resolve the specific revision within the authorized ticket and
maintain a revision link alongside the current thread link.

The native Activity lane reads `GET /api/question-activity` independently of
the Globe and the public PR feed. It shows saved Goal revisions and surviving
comments, with undated history identified as such. An edited comment projects
its current text and edit time. Historical comment versions and deletion
tombstones require new records. A contribution link from a PR to a ticket
requires an actual relationship. The local AMPS fixture links PR #2193 as
related work. Linking to a specific approach or comment additionally
requires that the target belongs to the same Goal ID. [Arena API](backend/server.py) ·
[Repository Activity feed](backend/activity.py)

As reviewed records are added, project attributable events for published
approaches, roadmap and brief decisions, submissions, verification and
physics decisions, and promoted artifacts. Give each event a stable record ID,
time if known, actor display when publishable, and links to the ticket and the
exact public object. Backlinks on the ticket let a reader trace the same chain
from question to work. Keep the same event ID across refresh and retries.
Treat GitHub PR metadata as repository history. Requested reviewers, merger
status, and textual similarity supply no Arena evidence or review.

## Service boundaries and public data

Arena owns the public ticket and discussion experience and renders authorized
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
The native Goal ID and approved task revisions are the identity of the proposed
workflow. External issues, PRs, and local artifacts remain valid inputs.

Publishing a ticket or comment sends its text to the current public Board.
Make that visible before submission. Current Board data can include author
or editor logins and verified positive voter attribution. Keep private drafts
and candidate artifacts in storage with explicit access controls. Give
reviewers access to the required revision and record publication consent for
excerpts, identities, attachments and linked receipts. Apply the same
visibility checks to direct detail links and to Activity discovery. Use
explicit public field projections, including for work associated with an
otherwise public ticket. Keep worker tokens, identity keys, internal endpoints,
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
   server-side transaction path. A claim ticket, lease, or retry key must be scoped
   to the specific operation and record. Generate the queue from that same
   path so its availability agrees with actual claims.
3. Add authorized writes for candidate submissions, independent receipts,
   and physicist verdicts. A verdict names its input receipts and candidate.
   Include published versions in Activity only after record and visibility
   checks succeed. Exercise the pilot with existing local fixtures and
   isolated reviewer roles before enabling public workflow writes.

## Preview walkthroughs

### AMPS premise audit

Preview route `#goal-preview-amps`.

- **Question.** Which physical premises make the entropy argument apply to
  a single joint state of early radiation (A), a late outgoing mode (B),
  and its interior partner (C)? Start with the assumptions `S(AB) < S(A)`
  and `S(BC) = 0` in the strong-subadditivity argument.
  [AMPS, v4, §2, eq. (2.3)](https://arxiv.org/html/1207.3123v4#S2)
- **Roadmap.** Pin the joint state and marginals while locating the entropy
  inequalities. Use the state description to show that purity on `BC` implies
  factorization across `A` and `BC`. The contradiction uses that intermediate
  result and the checked entropy inequalities. The discussion distinguishes the
  paper's physical premises from the lemma's hypotheses.
- **Evidence and review.** Pair the lemma and its build receipt with the source
  audit. A physicist can accept a conditional contradiction for the same joint
  state and leave the modeling assumptions open for discussion.

### Heterotic compactification and the MSSM spectrum

Preview route `#goal-preview-compactification`.

- **Question.** The larger project is to derive the observable spectrum of the
  paper's heterotic compactification. Start by asking which multiplets of the
  Spin(10) `10` survive its Wilson-line projection.
  [Braun, He, Ovrut and Pantev, v3, eqs. (27)–(29)](https://arxiv.org/html/hep-th/0512177v3)
- **Roadmap.** Review the reported cohomology representations and the Wilson-line
  character assignments as separate tasks. Their accepted tables feed a
  finite calculation of invariant multiplicities. The discussion can compare
  matching inverse characters with averaging over the Wilson-line group and
  defer a derivation of the bundle cohomology.
- **Evidence and review.** A contributor can submit an existing character
  table or calculation for this brief. Independently reproduce the projection
  from the pinned inputs. A physicist can accept one pair of Higgs doublets and
  zero color triplets in this sector. Counting matter families and completing
  the hidden sector remain separate tasks.

### Null-cone quantization and its classical inputs

Preview route `#goal-preview-null-cone`.

- **Question.** Start with one expanding null generator. Can the normalized
  affine clock to a fixed endpoint area density be shorter than in the
  shear-free case? This is a classical input to the larger quantization question.
  [Chandrasekaran, v2, §3.2, eqs. (3.25f)–(3.27)](https://arxiv.org/html/2611.34924v2#S3.SS2)
- **Roadmap.** State when `v = ρ/ρ_S` is a valid coordinate on the interval
  from `0 < ε < 1` to `1`. Integrate the focusing equation and derive the
  lower bound `u* ≥ ρ_S(1 − ε)`. Check when the affine slope can vanish and
  where the coordinate argument then stops.
- **Evidence and review.** Independently check the shear-free equality and
  invariance of the normalized clock under positive affine rescaling. A
  physicist can accept the classical clock lemma. A subsequent bracket audit
  can trace how varying that clock moves the cut, then check the boundary
  terms and canonical normalization. The operator algebra needs separate
  evidence. [Cut displacement, eq. (A.22)](https://arxiv.org/html/2611.34924v2#A1.SS2) ·
  [Canonical pairs, Appendix A.4](https://arxiv.org/html/2611.34924v2#A1.SS4)

## Pilot checks

1. Open a ticket without a GitHub issue, vote, and post a comment.
   Confirm direct ticket and discussion links, browser Back, and that Activity
   links still resolve with the GitHub feed unavailable. Open each preview
   route and confirm that it creates no Arena decision, receipt, or activity
   record. Check that the former demo link still resolves to the real
   oscillator issue when it is on the board. Edit the question while a comment
   draft is open. Confirm the posted comment retains its starting revision.
2. Admit one question revision, endorse one approach, and approve a roadmap
   with a fork and join. Verify an alternative approach retains its discussion.
   Reject a cyclic roadmap. Confirm unresolved prerequisites block the join.
   Give another ticket many votes, set its legacy queue flag, and attach a
   merged PR with no scoped review. It remains absent from the ready queue.
3. Copy an exact approved brief. Edit an upstream issue or add a comment and
   confirm the saved brief stays intact. Approve a changed task and confirm an
   old unredeemed claim ticket conflicts. Redeem in parallel and confirm one lease.
4. Review one externally authored candidate and one candidate produced under
   a lease. Confirm a green build for a weakened statement earns no positive
   physics verdict, a receipt on a stale commit cannot apply to the new
   candidate, and a writer cannot approve their own candidate. Inspect the
   positive path through accepted task evidence and a separate promotion record.
5. Follow Activity links to a public question, surviving discussion comment,
   reviewed task and result. Check deleted targets, signed-out readers, and
   private artifact redaction using both the page and direct API requests.
