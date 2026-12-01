# Goals workflow: physics questions to reviewed evidence

Design decisions for the current local refinement. This document describes the
intended experience and distinguishes it from the deployed implementation; it is
not a claim that the review, scheduling, or evidence contracts are implemented.

## Primary object

A Goal is a physics question, result to formalize, or research objective. Its
record brings together the question, sources, assumptions, proposed approaches,
discussion, roadmap, attempts, and evidence. It need not begin as a Physlib issue.

The main Goals list must show these records. Existing Physlib issues, TODOs,
documentation fixes, and API-map tasks may support a Goal's roadmap. They are not
the primary content of Goals, and should not replace the list when native Goals
are absent. An empty native list should explain how to propose a Goal.

Stack Exchange is a useful interaction reference: readable question titles,
interest votes, subject tags, open discussion and competing approaches, clear
provenance, and durable detail links. It does not supply the scientific review
contract. A popular proposal is not an accepted physical result.

## Sources and interpretation

- `public/about-ecosystem.png`: a person suggests a physics question; a reviewer
  asks whether it is valid physics, voters express interest, and approved
  questions enter the Goals database. Goal agents work on Physlib-frontier;
  evidence agents build GoalEvidence, which returns to the portal. The other
  contribution paths allow existing code to enter cleanup or review directly.
- `public/about-arena-build.png`: the execution layer binds an approved exact
  scope to a lease, candidate revision, independent Lean build receipt, and a
  physicist's decision. The candidate is promoted through Frontier's protected
  review path only after the relevant acceptance decision.
- The current About text starts with a physics question and explicitly orders
  discussion, roadmap approval, contribution, and independent result review.
- Joseph Tooby-Smith's meta-repo organization names `Arena/`, `Core/`,
  `Writer/`, and `Reviewer/`. His pending `frontier.toml` separately names a core
  server and goal database. These are architectural boundaries, not evidence of
  deployed implementations or a complete API contract.
- `backend/GOALS_PLAN.md` was imported with the hosted code. Its requirement
  that every primary Goal be one existing GitHub issue describes an older
  issue-centric direction. Do not let that assumption override the current
  physics-first Goals refinement. Its exact-scope, approval, and lease concerns
  remain relevant to downstream execution.

## Human workflow

1. **Propose a Goal.** State the physics question or intended result, cite the
   source, explain assumptions, and describe what evidence would count as
   progress or a solution. A contributor may propose a roadmap, but a complete
   roadmap is not a prerequisite for discussion.
2. **Debate approaches.** Contributors suggest constructions, interpretations,
   counterexamples, decompositions, and references. Preserve competing
   approaches and their discussion instead of silently replacing the question.
   Interest votes prioritize Goals; approach votes help surface useful ideas.
3. **Review the scope and roadmap.** Reviewers assess physical validity and
   decide which precise proposed scope is suitable for work. Record a decision
   against the exact revision. Broad Goals can yield several reviewed tasks.
4. **Write and attempt.** Humans or writer agents work against an approved task
   brief and return a candidate revision with supporting evidence. An attempt
   belongs to a Goal and scope revision; it is not itself proof of completion.
5. **Verify and review.** Independent Lean verification checks the pinned
   candidate and toolchain. Physics review checks that the statement,
   assumptions, and evidence address the Goal. A successful Lean build alone
   does not settle that question.
6. **Publish the decision and evidence.** The Goal page retains the approach,
   task, candidate, build receipt, review, and resulting artifact links. Changes
   may return to discussion or writing. Accepted revisions follow the appropriate
   Frontier review and promotion path.

## Page organization

The list shows the Goal title and short question, subject tags, interest score,
discussion or approach count when known, and an explicit review/work state when
actually recorded. It should not fill unknown counts with invented activity.

The expanded Goal reads in this order:

1. Question, source, assumptions, and success criteria.
2. Proposed approaches and discussion.
3. Roadmap and any precisely reviewed ready tasks.
4. Attempts, candidates, and submitted evidence.
5. Independent verification and physics decisions.

The agent queue is a downstream view of approved, available task scopes. A Goal
can remain useful for discussion even when it has no ready task. Queue state,
popularity, and scientific acceptance must remain distinguishable.

Use labels such as Proposed, Under discussion, Awaiting review, Approved for
work, In progress, Evidence submitted, and Reviewed only as the data model gains
the corresponding recorded transitions. For the present implementation, native
`proposed`/`accepted`, revision, queued flag, directions, and known worker data
must be described according to their actual meaning. Do not infer a new review
decision from a vote, a queued flag, a GitHub assignee, or a passing build.

## Module responsibilities

| Area | Intended responsibility | Present evidence |
| --- | --- | --- |
| Arena | Goal browsing and proposals, approach discussion, visible evidence and decisions | Imported frontend and Goals API run locally. Native Goals, directions, votes, and revisions exist. |
| Goals API / database | Goal records and execution state, with explicit scope and revision bindings | Existing SQLite API; exact-scope approval and unified reservations are documented gaps. |
| Core | Coordinate writing, review, and handoffs | Joseph's role directory is present; a full implemented coordinator is not established here. |
| Writer | Produce candidates against task scope | Joseph's role directory is present; the diagram also permits external writers and humans. |
| Reviewer | Independently check candidates and report review evidence | Joseph's role directory is present; Lean verification and physics acceptance remain distinct checks. |
| Frontier / GoalEvidence | Store candidate work and evidence artifacts linked from Goals | Proposed paths in the ecosystem diagram; do not present them as populated services without evidence. |

Local changes should preserve existing records and source links while moving the
main page away from an imported issue catalogue. No new production deployment,
review authority, or agent-dispatch capability follows from this design note.
