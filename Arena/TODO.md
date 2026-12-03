# Physlib Arena TODO

This is the prioritized work list for [physlib-arena.com](https://physlib-arena.com/). The [feedback note](FEEDBACK.md) explains intake and ownership. Keep an item open until its acceptance check passes in the environment named below.

## P0 · Release and pilot

### Status and sample provenance

- [x] **Workflow · checkpoint Status · verified locally.** Offer claims only for available checkpoints on the current queued revision. Independent checkpoints can run concurrently. Acceptance unlocks dependent checkpoints and the completed prerequisite results are handed to the next agent. Older revisions stay out of current Status.
- [x] **Bug · sample indicator and working controls · verified locally.** The lower-right Prototype warning is the only sample indicator across Splash, Goals, Activity, About, Profile, and ticket views. Sample-free data hides the warning. Examples and artifacts come from sample data. Recent Activity no longer shows sample pull requests. Both agent handoffs were copied and redeemed on a disposable clone of the writable sample board.

### About and homepage

- [x] **Bug · main page headings · verified locally.** Goals, Activity, and About open at the top with matching title size, line height, and spacing below the navigation. Chrome checked entry from Splash, header navigation, and reopening Goals at 1440 and 390 px in both themes. [Page layout check](tests/page-layout.cjs)
- [ ] **Design · About.** Match the rendered Physlib font, normal text weights, desktop paragraph justification, responsive alignment, and blue accents. Restore diagrams that clarify the ticket and reviewer handoffs using the shared Physlib palette, borders, and typography. Explain the proposal, votes, draft handoff and saved roadmap, approval, and completion using actual controls. Compare the candidate with [Project Priorities](https://physlib.io/sponsor) and [Ways to Contribute](https://physlib.io/get-involved) on desktop and phone in both themes.
- [ ] **Design · splash height.** Compact the landing hero. Check the height, footer position, grid animation, and typography on desktop and phone. Confirm **Enter the Arena** opens Goals.

### Maintainer review and release

- [ ] **Workflow · pending evidence.** Make eligible submissions discoverable from Profile → Reviews, with a link to the exact attempt or its current Status. Verify that a distinct maintainer can act on pending evidence for the current approved revision. Check that contributors, claimants reviewing their own work, samples, and older revisions receive no actionable review entry.
- [ ] **Verification · candidate release.** With release authorization, follow the [pilot runbook](PILOT.md) for the apex. Verify served assets, public reads, and the GitHub sign-in entry after release. Record the served revision and the UI and workflow checks it passed.
- [ ] **Verification · first community pilot.** Use an authorized real proposal and verified GitHub participants to exercise the two upvotes, draft handoff, independent approval, claim, evidence submission, and independent verdict. Record the ticket, approved revision, attempt, and decision. Follow the [pilot runbook](PILOT.md).

## P1 · Contributor guidance

- [ ] **Documentation · good goals.** Give proposers a short guide covering a scoped question or task, named and linked sources, enough context to interpret the request, and a result a reviewer can check.
- [ ] **Documentation · handoff links.** Follow the footer and both agent handoffs to confirm that contributors can find the files named in generated prompts and queued briefs. Repair missing or misleading links.
- [ ] **Documentation · Physlib folder selection.** Explain where contributors choose the folder and what that choice does once the draft workflow supports it.

## P2 · Planned integrations

- [ ] **GitHub contributor credit.** The operator-run sync in `ops/arena_repository.py` publishes ticket records with checkpoint work and verdicts and names contributors as commit co-authors. Still open from the [repository credit design](CREDIT.md): per-contribution consent, durable comment history, and credit in Lean PRs.
- [ ] **Library activity.** Connect the intended public Frontier repository and Lean directory, then check that Recent Activity shows real pull requests touching that directory. With no library configured, Recent Activity lists the Core server's changes when a Core is connected.
- [ ] **Frontier review integration.** The Core bridge (`--frontier-core`) is implemented: claims carry upload instructions, Arena shows the three votes, and acceptance requires a merged change for the same goal. Still open: try it with a real Lean result, pinned build receipt, and independent maintainer verdict. See the [backend handoff design](WORKFLOW_DESIGN.md#frontier-backend-handoff).

## Verification record

**Verified locally.** The readiness candidate passed a disposable hosted-mode lifecycle on desktop and phone with separate test identities, two agent handoffs, redrafting, current-revision approval, an evidence retry, independent acceptance, and restart. Canceled sign-in recovery and refresh of stale approval controls and links were checked with isolated state.

**Integrated local candidate.** At 1440 and 390 px, Chrome verified that Recent Contributions handles configured library results, empty states, and the sample fallback, with working dates, pagination, and evidence links. The independent review confirmed the fixed corner warning and eight contribution rows on the first Activity page of the sample board. The final browser run on a disposable clone used the copied draft handoff to save a new revision and the copied work handoff to claim the pinned queued brief. [Activity check](tests/activity-prs.cjs)

**Observed on production on December 2, 2026.** Goals, discussion, revision history, math rendering, and Activity were reachable. GitHub sign-in has issued a real session, and the board showed a community proposal and three verified-account comments. No approved or queued community revision was observed. The available worker evidence was sample data. The production community pilot remains open. [Arena](https://physlib-arena.com/)
