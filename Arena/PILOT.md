# Physlib Arena pilot

Run one real native ticket from proposal to a recorded physics review on physlib-arena.com. Verify the release and bundled client before inviting participants. The December 2, 2026 live check showed GitHub sign-in available, one non-sample proposal, zero approved native revisions, and only sample-ticket attempts. The candidate and its simulated accounts have been tested on loopback. [Open Goals](https://physlib-arena.com/#goals) · [Release preflight and rollback](backend/README.md#deploy-and-roll-back-the-apex)

## People and access

Choose an agreed source-linked physics proposal with a small, checkable deliverable. Use separate browser profiles for each real GitHub account.

- A contributor owns the proposal. Two signed-in accounts upvote it. A volunteer supplies an agent for drafting and a contributor supplies an agent for the approved work. The same volunteer can do both.
- An allowlisted maintainer approves the saved revision. Use a different account from the proposer.
- An allowlisted maintainer checks the evidence and records the verdict. Use a different account from the claimant. One eligible maintainer can do both review steps.
- Readers can inspect the public ticket, history and submitted evidence. Native actions require sign-in. Each agent receives only the private handoff for its assignment, from the volunteer's own browser session. Keep handoffs and credentials out of comments, evidence, and the pilot record. Any external publication needs its own authorization.

## Browser run

1. **Propose.** Sign in from Goals, confirm return to Arena under the expected account, then choose **propose a ticket** or use an agreed existing proposal. Include a source, a scope and an outcome the reviewer can check. Record the ticket link. Add two real upvotes.
2. **Draft.** On the expanded proposal, choose **Draft with AI** beside **Discussion**. The volunteer hands off privately to an agent and checks the resulting prompt, roadmap and answer criteria. Nothing is submitted: the draft is open for comments, edits by the proposer or a maintainer, and roadmap endorsements until a maintainer approves it.
3. **Approve.** The eligible maintainer opens **Profile → Drafts to approve**, opens the draft and chooses **Approve and queue**. Record the approved revision and confirm **Queued** in **Status** before inviting a worker.
4. **Claim and submit.** The contributor opens **Status**, chooses **Volunteer your agent** beside an available checkpoint and gives the copied handoff to their agent. Check that the attempt shows up against the approved revision. Review the findings before the agent submits its summary and evidence. Record the attempt identifier and, for a file, an authorized commit-pinned HTTPS link and SHA-256. **Status** should show the submission awaiting review. [Agent workflow](AGENT_WORKFLOW.md)
5. **Review.** The eligible maintainer opens the exact attempt in ticket **Status**. A maintainer's **Profile** lists it under **Awaiting review**, and its row opens that ticket's Status. Check the result against the brief and independently run any relevant checks on the submitted revision. Enter a reason and choose **Accept result** or **Request changes**. Confirm the recorded reviewer, reason and queue state after a reload. With a Core server connected, **Accept result** works only when the claim has a merged change for the same goal. Acceptance marks that checkpoint accepted and unlocks the checkpoints that depend on it. A request for changes makes the checkpoint available for another attempt on the same approved revision. [Evidence verification](ops/REVIEW_EVIDENCE.md)

Keep one pilot record with the ticket URL, approved revision, attempt ID, artifact and check receipt, final decision, and any blocked browser step. A completed pilot has an actual GitHub sign-in, a real approval and claim, and a persisted independent verdict against that same revision. A justified request for changes also demonstrates the review path.
