import assert from "node:assert/strict";
import test from "node:test";
import { ticketTarget } from "../public/ticket-reader.js";
import { createTicketResults } from "../public/ticket-results.js";

const goal = { id: "ticket", revision: 3, approval: { revision: 3, approver_login: "editor", approved_at: "2026-12-01T10:00:00Z" }, queued: true };
const submitted = {
  id: "attempt", revision: 3, status: "evidence-ready", name: "agent",
  evidence_url: "https://physics.example/work/Wilson%20line.lean?raw=1",
  summary: "Four projected multiplicities.", updated_at: "2026-12-01T12:00:00Z",
  can_review: true, reviews: [],
};
function render(workers, { ticket = goal, stage = "in-progress", events = [] } = {}) {
  const region = { querySelectorAll: () => [] };
  const root = {
    querySelector: selector => selector === "[data-result-submissions]" ? region : null,
    addEventListener() {},
  };
  const ui = createTicketResults(root, {
    escape: value => String(value ?? ""), sourceURL: value => value,
    githubProfile: login => login, formatDate: String,
  });
  globalThis.document = { activeElement: null };
  try { ui.refresh(ticket, workers, false, { stage, events }); }
  finally { delete globalThis.document; }
  return region.innerHTML;
}
function review(decision) {
  return { id: 1, decision, reason: "Recorded reason", reviewer_login: "physicist", reviewed_at: submitted.updated_at };
}
test("the current artifact leads its submission and retains independent review", () => {
  const html = render([submitted]);
  assert.match(html, /<h3><a[^>]+>Wilson line\.lean<\/a><\/h3>/);
  assert(html.indexOf("Wilson line.lean") < html.indexOf("agent"));
  assert.match(html, /Awaiting review/);
  assert.match(html, /value="accept"/);
  assert.doesNotMatch(html, /Ticket version/);
  const accepted = render([{ ...submitted, reviews: [review("accept")] }]);
  assert.match(accepted, /Result accepted/);
  assert.match(accepted, /value="reopen"/);
});
test("earlier submissions retain review feedback and link to their saved ticket", () => {
  for (const worker of [
    { ...submitted, reviews: [review("request-changes")] },
    { ...submitted, reviews: [review("accept"), review("reopen")] },
    { ...submitted, revision: 2 },
  ]) {
    const html = render([worker]);
    assert.match(html, /Earlier submissions/);
    assert.match(html, /Wilson line\.lean/);
    assert(html.includes("Ticket version " + worker.revision));
    if (worker.reviews.length) assert.match(html, /Recorded reason/);
    assert.doesNotMatch(html, /result-review-form|Awaiting review/);
  }
});
test("status exists for a draft or queue entry and old result URLs target its section", () => {
  assert.equal(ticketTarget("#roadmap/ticket/results").section, "status");
  assert.equal(ticketTarget("#roadmap/ticket/status").section, "status");
  assert.match(render([], { ticket: { ...goal, queued: false, approval_required: true, approval: null }, stage: "draft" }), /Awaiting maintainer approval/);
  assert.match(render([], { stage: "queued" }), /Available for an agent to claim/);
  assert.match(render([submitted], { ticket: { ...goal, queued: false } }), /Earlier submissions/);
  assert.match(render([{ ...submitted, status: "working", online: false }]), /Assignment expired/);
});

test("records count-only reports, sample attribution and terminal progress on the reviewed attempt", () => {
  const run = { ...submitted, status: "working", sample_run_in_progress: true, sample_owner: "beam-notes",
    completed_steps: 2, total_steps: 3, owner_github: null, online: false };
  const events = [1, 2].map(n => ({ id: n, worker_id: run.id, status: "working", summary: "", completed_steps: n, recorded_at: submitted.updated_at }));
  const active = render([run], { events });
  assert.match(active, /Sample run/);
  assert.match(active, /Claimed by beam-notes/);
  assert.match(active, /1 of 3 roadmap steps complete/);
  assert.match(active, /2 of 3 roadmap steps complete/);
  assert.doesNotMatch(render([{ ...run, completed_steps: null }]), /roadmap steps complete/);
  const done = render([{ ...submitted, completed_steps: 2, total_steps: 3,
    reviews: [{...review("accept"), reviewer_login: null, sample_reviewer: "review-notes"}] }], { stage: "done", events });
  assert.match(done, /review-notes \(sample reviewer\)/);
  assert.match(done, /2 of 3 roadmap steps complete/);
});
test("a text-only submission leads with the report, and a repository uses its address", () => {
  const text = render([{ ...submitted, evidence_url: "" }]);
  assert(text.indexOf(submitted.summary) < text.lastIndexOf('class="result-byline"'));
  const repo = render([{ ...submitted, evidence_url: "https://github.com/group/project" }]);
  assert.match(repo, />github\.com\/group\/project<\/a><\/h3>/);
});
