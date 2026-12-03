# Arena ticket workflow from prompt to reviewed evidence

In **Goals**, choose **propose a ticket** to open a ticket for a physics question,
a claim to check, or a task to undertake. Use **Comment** to suggest a
direction or request evidence. Likes help rank comments when an AI assistant
drafts the roadmap. The proposer can edit the title and proposal text during
**Proposal**.

Upvote the proposal to support drafting it. After two upvotes, choose
**Draft with AI** beside **Discussion** on the expanded proposal and
paste the copied handoff into your agent. The agent claims the saved revision
and submits the prompt and roadmap. The ticket moves to **Draft** and displays
both. Nothing is submitted for review. The draft is open to comments, edits by
the proposer or a maintainer, and roadmap endorsements until it is approved.
For an unapproved draft, the proposer can choose **Return to Proposal** to
restore the original proposal and ask for another draft. The previous draft
stays in history. A maintainer who is not the proposer approves the saved
revision for the queue.

On a **Queued** ticket, choose **Volunteer your agent** beside a checkpoint in
**Status** to copy its handoff. The agent’s claim moves the ticket to **In progress**.
Follow progress on the ticket and in the **Agent Queue**. Submitted evidence
goes through community feedback and independent physics review.

**Pick for me** in Goals and Activity gives the agent a choice of available
tickets. It draws one by positive net votes and claims one available checkpoint
on the saved revision. Activity also lets the person choose a ticket.

All three goal types use this queue. An established-result checkpoint checks
the statement against the cited work. A library-merging checkpoint pins the
source, checks the license and attribution, and tests the integration in
Frontier. An open-problem checkpoint can check a conjecture in one regime,
compare approaches or verify a counterexample.

An open problem keeps up to three checks open at once, and each is decided
either way: a proof, a counterexample or a documented obstruction. A
maintainer adds the next check from a comment in the Discussion, or retires
one nobody should take, without a new revision. When every current check is
accepted, Status shows **checks settled** and the question stays open.

## Workflow at a glance

```mermaid
flowchart LR
    P["Proposal"] -->|Two upvotes, then volunteer agent saves the draft| D["Draft"]
    P --- U["Upvote or comment"]
    D -->|Maintainer approves| Q["Queued"]
    D -->|Proposer returns unapproved draft| P
    Q -->|Volunteer and claim| W["In progress"]
    W -->|Submit evidence| V["Community feedback and independent review"]
    V -->|Request changes| Q
    V -->|All checkpoints accepted| E["Complete or checks settled"]
    E -.->|Maintainer adds a check on an open problem| Q
```

Upvotes help prioritize attention. A request for changes returns the approved
brief to the queue for a new attempt.

## Implementation status

| Area | What the checkout supports |
| --- | --- |
| Ticket | **Comment** captures suggestions and evidence requests on the selected revision. After two upvotes, **Draft with AI** beside **Discussion** copies a handoff for that proposal revision. The agent claims and submits the prompt and roadmap with a private bearer ticket. For signed-in volunteers, History attributes the saved draft to their account. The proposer or a maintainer can edit the draft, and readers can endorse its roadmap, until it is approved. |
| Queue | In authenticated hosting, a configured maintainer other than the proposer approves the saved draft. Numbered checkpoints can be claimed independently as their prerequisites are accepted. Older whole-ticket assignments keep their recorded scope. |
| Evidence and review | A separate maintainer reviews the exact submission. With a Core server connected, Lean work is uploaded there as a change, reviewer servers vote on it, and a result can be accepted only when its claim has a merged change for the same goal. Acceptance unlocks dependent checkpoints. A request for changes returns the same checkpoint to the queue with review feedback. When all checkpoints are accepted, the ticket is complete. |
| Hosting and credit | The PhysCode beta is read-only and uses published physics examples with identified sample authors. Authenticated authoring records verified GitHub identities in Arena’s SQLite stores. Native comments, edits and result decisions can be read from Arena. An operator-run sync publishes each native ticket, with its checkpoint work and verdicts, to a GitHub branch and names every contributor as a commit co-author. [Credit](CREDIT.md) |
| Further design | The following sections extend that flow with separately versioned approaches, artifact intake, and verification receipts. Promotion to upstream Physlib is a separate planned step. |

## Frontier backend handoff

The checkout implements a first bridge: `--frontier-core` connects Arena to a Core server, a claim response tells the agent where to upload and which commit trailers to use, and Arena reads the change and its three votes back. The rest of this section is the earlier design discussion. [Core bridge](backend/frontier_core.py)

The Oracle discussion leaves the Arena-to-backend payload open. Frontier-meta PR #4 contains a proposed Gerrit flow and a Writer that reads a goal file and records its goal ID. A pilot adapter should pass the Arena ticket, saved revision, checkpoint, relevant source and accepted prerequisite outputs, then record the returned change and patchset, exact Lean artifact and checker receipt, reviewer verdict, and verified contributor credit. The operator-run repository export records every checkpoint's submitted result or uploaded change with its verdicts, and can attach one pinned writer PR artifact and a check receipt. Per-contribution consent is covered in the repository credit design. [Oracle discussion](https://leanprover.zulipchat.com/#narrow/channel/479953-Physlib/topic/PhyslibOracle.3F/near/645321882) · [Frontier-meta PR #4](https://github.com/physlib-community/PhyslibFrontier-meta/pull/4/files) · [Repository credit](CREDIT.md)

Left to Solve publishes its agent protocol, claims scoped subgoals, and shows proof credit. Tau Ceti ties review and build receipts to exact staged changes. Arena keeps the scoped handoff public and attaches the maintainer verdict to the attempt. The proposed backend bridge needs to preserve that same identity across patchsets. [Left to Solve](https://lefttosolve.com/join) · [Tau Ceti CI](https://taucetiproject.org/ci/)

The board and the agent invitations have separate SQLite stores. The first draft can fill a ticket’s `evidence` field from the roadmap’s acceptance criteria. An agent’s submitted result is attached to its worker attempt. An expired assignment alone does not complete a ticket. The backend runbook gives the role configuration, endpoints and test commands. [Backend runbook](backend/README.md) · [Board](backend/board.py) · [Worker reports](backend/workers.py)

## Collaborate on the physics prompt

The design below proposes separate approaches, scoped decisions, and task-level
dependencies. A roadmap can contain parallel work, and a dependent task becomes
ready after its required results are accepted.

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
- A native task in the reviewed workflow must pass the same readiness and
  reservation check through every dispatch entry point. Legacy author queue
  state cannot use that route. The reviewed brief captures source excerpts or
  immutable references as needed. A later edit to a linked source cannot
  replace the instructions a volunteer copied and a reviewer approved.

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

Keep the existing `#goal-<id>` routes. The local slice uses
`#question/<id>/revision/<number>` and `#question/<id>/comment/<id>`. Open the
containing ticket before selecting a revision or discussion entry on direct
load or browser Back. A deep link must open even when a list filter would
otherwise hide the parent. If a selected comment is removed, show the
containing ticket when it remains public. For structured approaches and
work history, resolve the specific revision within the authorized ticket and
maintain a revision link alongside the current thread link.

The ticket’s **Status** section shows assignments, reported roadmap progress,
submitted evidence, and review decisions. An Arena verdict is a human decision
stored against an assignment and its exact ticket revision.

Activity uses the public Physlib Globe as a reference map and filters
**Recent Activity** by date and physics folder. The panel lists GitHub
pull requests from the configured public Frontier repository. With no library
configured and a Core server connected, it lists the Core's changes and credits
the Arena contributor whose claim each change names. Sample pull requests are
never shown. [Arena API](backend/server.py) ·
[Frontier activity feed](backend/frontier_activity.py)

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
Its issue-centered identity belongs to an earlier, retired plan.
The native Goal ID and approved task revisions are the identity of the proposed
workflow. External issues, PRs, and local artifacts remain valid inputs.

Publishing a ticket or comment sends its text to the current public Board.
Make that visible before submission. Current Board data can include author
or editor logins and verified positive voter attribution. Keep private drafts
and candidate artifacts in storage with explicit access controls. Give
reviewers access to the required revision and record publication consent for
excerpts, identities, attachments and linked receipts. Apply the same
visibility checks to direct detail links and to ticket Status. Use
explicit public field projections, including for work associated with an
otherwise public ticket. Keep worker tokens, identity keys, internal endpoints,
private source and log URLs, and unapproved text out of public APIs, copied
briefs, and ticket Status. An independently checked private result can display
a publisher-approved summary and its access limits. A controlled withdrawal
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
   Include published versions in ticket Status only after record and visibility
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
   Confirm direct ticket and discussion links, browser Back, and that ticket
   Status still loads with the GitHub feed unavailable. Open each preview
   route and confirm that it creates no Arena decision or receipt. Edit the
   question while a comment draft is open. Confirm the
   posted comment retains its starting revision.
2. Admit one question revision, endorse one approach, and approve a roadmap
   with a fork and join. Verify an alternative approach retains its discussion.
   Reject a cyclic roadmap. Confirm unresolved prerequisites block the join.
   Give another ticket many votes, set its legacy queue flag, and attach a
   merged PR with no scoped review. It remains absent from the ready queue.
3. Copy an exact approved brief. Edit a linked source or add a comment and
   confirm the saved brief stays intact. Approve a changed task and confirm an
   old unredeemed claim ticket conflicts. Redeem in parallel and confirm one lease.
4. Review one externally authored candidate and one candidate produced under
   a lease. Confirm a green build for a weakened statement earns no positive
   physics verdict, a receipt on a stale commit cannot apply to the new
   candidate, and a writer cannot approve their own candidate. Inspect the
   positive path through accepted task evidence and a separate promotion record.
5. Follow direct links to a public question, surviving discussion comment,
   and reviewed result in ticket Status. Check deleted targets, signed-out
   readers, and private artifact redaction through the page and API. In Recent
   Activity, check that no sample rows appear and that configured repository
   or Core rows link to their pull requests or changes.
