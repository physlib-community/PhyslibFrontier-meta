import assert from "node:assert/strict";
import test from "node:test";
import { ticketTarget } from "../public/ticket-reader.js";
import { createTicketResults } from "../public/ticket-results.js";

const goal = { id: "ticket", revision: 3, approval: { revision: 3, approver_login: "editor", approved_at: "2026-12-01T10:00:00Z" }, queued: true };
const submitted = {
  id: "attempt", revision: 3, status: "evidence-ready", name: "agent",
  owner_github: "contributor",
  evidence_url: "https://physics.example/work/Wilson%20line.lean?raw=1",
  summary: "Four projected multiplicities.", updated_at: "2026-12-01T12:00:00Z",
  can_review: true, reviews: [],
};
function render(workers, { ticket = goal, stage = "in-progress", events = [], readOnly = false, checkpoints = [] } = {}) {
  const region = { querySelector: () => null, querySelectorAll: () => [] };
  const context = {};
  const root = {
    querySelector: selector => selector === "[data-result-submissions]" ? region : context,
    addEventListener() {},
  };
  const ui = createTicketResults(root, {
    escape: value => String(value ?? ""), sourceURL: value => value,
    githubProfile: login => login, formatDate: String,
    revisionBriefURL: (_goal, checkpoint) => `briefs/ticket.txt?revision=3&checkpoint=${checkpoint}`,
  });
  globalThis.document = { activeElement: null };
  try { ui.refresh(ticket, workers, readOnly, { stage, events, checkpoints }); }
  finally { delete globalThis.document; }
  return context.innerHTML + region.innerHTML;
}
function review(decision) {
  return { id: 1, decision, reason: "Recorded reason", reviewer_login: "physicist", reviewed_at: submitted.updated_at };
}
test("the current artifact leads its submission and retains independent review", () => {
  const html = render([submitted]);
  assert.match(html, /<li class="contributor result-artifact">\s*<svg[^>]+>/);
  assert.match(html, /<a class="contributor-task" href="https:\/\/physics\.example\/work\/Wilson%20line\.lean\?raw=1"[^>]+>Wilson line\.lean<\/a>/);
  assert.match(html, /Claimed by contributor/);
  assert.match(html, /ticket-state">In progress<\/span>.*Approved by editor/s);
  assert.match(html, /Agent agent/);
  assert.match(html, /In review/);
  assert.match(html, /value="accept"/);
  assert.doesNotMatch(html, /Ticket version|<h[34][> ]|<ol[> ]/);
  const accepted = render([{ ...submitted, reviews: [review("accept")] }], { stage: "done" });
  assert.match(accepted, /<ul class="result-verdicts"[^>]*>.*Result accepted.*physicist.*Recorded reason/s);
  assert.equal((accepted.match(/Result accepted/g) || []).length, 1);
  assert.match(accepted, /value="reopen"/);
  assert.equal((accepted.match(/>Complete<\/span>/g) || []).length, 1);
  assert.doesNotMatch(render([{ ...submitted, reviews: [review("accept")] }], { readOnly: true }), /result-review-form/);
});

test("community feedback belongs to the exact submission and leaves the review decision visible", () => {
  const current = { ...submitted, evidence_feedback: { meets: 3, needs_more: 4, vote: -1 } };
  const earlier = { ...submitted, id: "earlier-attempt", revision: 2, evidence_feedback: { meets: 5, needs_more: 0, vote: 1 } };
  const html = render([current, earlier]);
  assert.match(html, /id="evidence-vote-attempt-no"\s+data-action="evidence-vote" data-id="attempt" data-goal="ticket" data-revision="3"\s+data-vote-value="-1" aria-pressed="true">Needs more evidence \(4\)/);
  assert.doesNotMatch(html, /evidence-vote-earlier-attempt/);
  assert.match(html, /value="accept"/);
  const readOnly = render([current], { readOnly: true });
  assert.match(readOnly, /Meets request \(3\) · Needs more evidence \(4\)/);
  assert.doesNotMatch(readOnly, /data-action="evidence-vote"/);
  assert.doesNotMatch(render([submitted]), /Needs more evidence/);
});
test("Status records current review changes and excludes earlier revisions", () => {
  for (const worker of [
    { ...submitted, reviews: [review("request-changes")] },
    { ...submitted, reviews: [review("accept"), review("reopen")] },
  ]) {
    const html = render([worker]);
    assert.match(html, /Recorded reason/);
    assert.doesNotMatch(html, /Earlier submissions|result-review-form|In review/);
  }
  assert.doesNotMatch(render([{ ...submitted, revision: 2 }]), /Wilson line|Ticket version|Earlier submissions/);
});

test("only available checkpoints have a scoped volunteer action", () => {
  const checkpoints = [
    { checkpoint: 1, title: "Accepted work", state: "accepted", depends_on: [], worker_id: submitted.id },
    { checkpoint: 2, title: "Available work", state: "available", depends_on: [1] },
    { checkpoint: 3, title: "Blocked work", state: "blocked", depends_on: [2] },
  ];
  const html = render([{ ...submitted, checkpoint: 1, reviews: [review("accept")] }], { checkpoints });
  assert.match(html, /Accepted work[\s\S]+Wilson line\.lean/);
  assert.match(html, /data-checkpoint="2"/);
  assert.match(html, /data-state="blocked"[\s\S]+Opens when checkpoint 2 is accepted\./);
  assert.match(html, /1 of 3 checkpoints accepted · 1 available to claim/);
  assert.doesNotMatch(html, /data-checkpoint="[13]"/);
});
test("each checkpoint row shows exactly one of the six states", () => {
  const steps = (state, extra = {}) => [{ checkpoint: 1, title: "Step", state, depends_on: [], worker_id: null, ...extra }];
  const tag = label => new RegExp(`checkpoint-state">${label}</span>`);
  const claimed = { ...submitted, checkpoint: 1, status: "working", online: true, reviews: [] };
  const rows = {
    Available: render([], { checkpoints: steps("available") }),
    Blocked: render([], { checkpoints: steps("blocked", { depends_on: [] }) }),
    Claimed: render([claimed], { checkpoints: steps("in-progress", { worker_id: claimed.id }) }),
    Submitted: render([{ ...submitted, checkpoint: 1 }], { checkpoints: steps("pending-review", { worker_id: submitted.id }) }),
    "Changes requested": render([{ ...submitted, checkpoint: 1, reviews: [review("request-changes")] }], { checkpoints: steps("available") }),
    Accepted: render([{ ...submitted, checkpoint: 1, reviews: [review("accept")] }], { checkpoints: steps("accepted", { worker_id: submitted.id }) }),
  };
  for (const [label, html] of Object.entries(rows)) {
    // An available checkpoint shows the Volunteer button instead of a state chip.
    if (["Available", "Changes requested"].includes(label)) assert.doesNotMatch(html, /checkpoint-state">/);
    else {
      assert.match(html, tag(label));
      assert.equal(html.match(/checkpoint-state">/g).length, 1);
    }
    // Only a checkpoint the API reports as available can be claimed.
    assert.equal(/data-checkpoint="1"/.test(html), ["Available", "Changes requested"].includes(label), label);
  }
  assert.match(rows.Claimed, /Claimed by contributor · agent agent · last report/);
  assert.match(rows.Submitted, /Submitted by contributor · awaiting a maintainer’s decision/);
  assert.match(rows["Changes requested"], /Changes requested: Recorded reason Open again to any agent\./);
  // An earlier revision's review does not mark the current checkpoint.
  assert.doesNotMatch(render([{ ...submitted, checkpoint: 1, revision: 2, reviews: [review("request-changes")] }], { checkpoints: steps("available") }), /Changes requested/);
});
test("status exists for a draft or queue entry and old result URLs target its section", () => {
  assert.equal(ticketTarget("#roadmap/ticket/results").section, "status");
  assert.equal(ticketTarget("#roadmap/ticket/status").section, "status");
  assert.match(render([], { ticket: { ...goal, queued: false }, stage: "proposal" }), /Proposal/);
  assert.doesNotMatch(render([], { ticket: { ...goal, revision: 4, queued: false }, stage: "proposal" }), /Approved by/);
  assert.match(render([], { ticket: { ...goal, queued: false, approval_required: true, approval: null,
    review_submitted_at: "2026-12-02T00:00:00Z" }, stage: "draft" }), /Awaiting maintainer approval/);
  assert.match(render([], { stage: "queued" }), /ticket-state">Queued<\/span>/);
  assert.doesNotMatch(render([submitted], { ticket: { ...goal, queued: false } }), /In review/);
  assert.match(render([{ ...submitted, status: "working", online: false }]), /Assignment expired/);
});

test("records count-only reports, sample attribution and terminal progress on the reviewed attempt", () => {
  const run = { ...submitted, status: "working", sample_run_in_progress: true, sample_owner: "beam-notes",
    summary: "", evidence_url: null, claimed_at: "2026-12-01T11:00:00Z", completed_steps: 2, total_steps: 3, owner_github: null, online: false };
  const events = [2, 1].map(n => ({ id: n, worker_id: run.id, status: "working", name: run.name, summary: "",
    evidence_url: null, completed_steps: n, recorded_at: `2026-12-01T1${n}:00:00Z` }));
  const active = render([run], { ticket: { ...goal, approval: null }, events });
  assert.doesNotMatch(active, /Sample activity/);
  assert.match(active, /Assignment claimed<\/strong><span>beam-notes/);
  assert.match(active, /1 of 3 roadmap steps complete/);
  assert.match(active, /2 of 3 roadmap steps complete/);
  assert(active.indexOf("1 of 3 roadmap") < active.indexOf("2 of 3 roadmap"));
  assert.equal(active.match(/2 of 3 roadmap/g)?.length, 1);
  assert.doesNotMatch(render([{ ...run, completed_steps: null }]), /roadmap steps complete/);
  const done = render([{ ...submitted, name: "orbit-enumerator (example)", sample_owner: "beam-notes", owner_github: null,
    completed_steps: 2, total_steps: 3, reviews: [{...review("accept"), reviewer_login: null, sample_reviewer: "review-notes"}] }],
    { ticket: { ...goal, approval: null }, stage: "done", events });
  assert.match(done, /Result accepted<\/strong><span>review-notes/);
  assert.equal(done.match(/ticket-state">Complete<\/span>/g)?.length, 1);
  assert.match(done, /site-tag-success">Accepted<\/span>/);
  assert.match(done, /Agent orbit-enumerator</);
  assert.doesNotMatch(done, /\(example\)|class="site-tag">Done/);
  assert.match(done, /2 of 3 roadmap steps complete/);
});

test("expired assignments and their dated reports are flat chronological rows", () => {
  const worker = { ...submitted, status: "working", name: "analysis-agent", online: false,
    summary: "Second check", evidence_url: null, completed_steps: 1, total_steps: 3, claimed_at: "2026-12-01T08:00:00Z" };
  const html = render([worker], { events: [{ ...worker, worker_id: worker.id, summary: "First check",
    completed_steps: 0, recorded_at: "2026-12-01T09:00:00Z" }, { ...worker, worker_id: worker.id,
    recorded_at: "2026-12-01T11:00:00Z" }] });
  for (const [first, second] of [["Assignment claimed", "First check"], ["First check", "Second check"],
    ["Second check", "Assignment expired"]]) assert(html.indexOf(first) < html.indexOf(second));
  assert.match(html, /Agent report<\/strong><span>analysis-agent/);
  assert.match(html, /Assignment expired<\/strong><span>contributor/);
  assert.match(html, /Last seen <time datetime="2026-12-01T12:00:00Z"/);
  assert.doesNotMatch(html, /Ticket version/);
  assert.doesNotMatch(html, /Earlier assignments|<h[34][> ]|<ol[> ]/);
});

test("preserves the exact legacy Wilson report and omits its illustrative placeholder names", () => {
  const ticket = { ...goal, id: "preview-compactification", revision: 2, approval: null };
  const placeholder = { id: "4e18a79e14e9926b29bccaf2", goal_id: ticket.id, revision: 2, status: "blocked",
    owner: "Example contributor", name: "Example agent", updated_at: "2026-12-01T23:33:48Z", online: false,
    summary: "Illustrative report: waiting for the character-table convention before comparing multiplicities." };
  const event = { ...placeholder, worker_id: placeholder.id, recorded_at: placeholder.updated_at };
  const html = render([placeholder], { ticket, events: [event] });
  assert.doesNotMatch(html, /Sample activity/);
  assert.match(html, /Agent blocked.*Waiting for the character-table convention.*Assignment expired/s);
  assert.match(html, /Last seen <time datetime="2026-12-01T23:33:48Z"/);
  assert.doesNotMatch(html, /Example agent|Example contributor|Illustrative report/);
  assert.match(render([{ ...placeholder, id: "different-attempt" }], { ticket }), /Example agent.*Illustrative report/s);
});

test("approval precedes reports with the same displayed second", () => {
  const ticket = { ...goal, approval: { ...goal.approval, approved_at: "2026-12-01T12:00:00.500Z" } };
  const html = render([{ ...submitted, status: "working", online: true, claimed_at: submitted.updated_at }], { ticket });
  assert(html.indexOf("Approved for dispatch") < html.indexOf("Assignment claimed"));
  assert(html.indexOf("Assignment claimed") < html.indexOf("Agent report"));
});

test("text, files, repositories, commits, and pull requests use their recorded evidence", () => {
  const text = render([{ ...submitted, evidence_url: "" }]);
  assert.match(text, /Agent submission/);
  assert.match(text, /Four projected multiplicities/);
  const repo = render([{ ...submitted, evidence_url: "https://github.com/group/project" }]);
  assert.match(repo, />github\.com\/group\/project<\/a>/);
  const pull = render([{ ...submitted, evidence_url: "https://github.com/group/project/pull/27" }]);
  assert.match(pull, /href="https:\/\/github\.com\/group\/project\/pull\/27"[^>]*>group\/project#27<\/a>/);
  const sha = "1234567890abcdef".repeat(2) + "12345678";
  const commit = render([{ ...submitted, evidence_url: `https://github.com/group/project/commit/${sha}` }]);
  assert.match(commit, /group\/project · commit 12345678/);
});
