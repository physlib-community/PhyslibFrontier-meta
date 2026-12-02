import assert from "node:assert/strict";
import test from "node:test";
import { createTicketResults } from "../public/ticket-results.js";

const goal = { id: "ticket", revision: 3, approval: { revision: 3 }, queued: true };
const submitted = {
  id: "attempt", revision: 3, status: "evidence-ready", name: "agent",
  evidence_url: "https://physics.example/work/Wilson%20line.lean?raw=1",
  summary: "Four projected multiplicities.", updated_at: "2026-12-01T12:00:00Z",
  can_review: true, reviews: [],
};
function render(workers, { ticket = goal } = {}) {
  const region = { querySelectorAll: () => [] };
  const navItem = { hidden: true };
  const root = {
    querySelector: selector => selector === "[data-result-submissions]" ? region : { parentElement: navItem },
    addEventListener() {},
  };
  const ui = createTicketResults(root, {
    escape: value => String(value ?? ""), sourceURL: value => value,
    githubProfile: login => login, formatDate: String,
  });
  globalThis.document = { activeElement: null };
  try { ui.refresh(ticket, workers, false); }
  finally { delete globalThis.document; }
  assert.equal(navItem.hidden, region.hidden, "A visible Submitted work link has a matching article section");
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
    assert.match(html, /Submitted work/);
    assert.match(html, /Earlier submissions/);
    assert.match(html, /Wilson line\.lean/);
    assert(html.includes("Ticket version " + worker.revision));
    if (worker.reviews.length) assert.match(html, /Recorded reason/);
    assert.doesNotMatch(html, /result-review-form|Awaiting review/);
  }
});
test("an unfinished task has no Submitted work link and a paused submission stays accessible", () => {
  assert.equal(render([], { ticket: { ...goal, queued: false } }), "");
  assert.match(render([submitted], { ticket: { ...goal, queued: false } }), /Earlier submissions/);
  assert.equal(render([{ ...submitted, status: "working" }]), "");
});
test("a text-only submission leads with the report, and a repository uses its address", () => {
  const text = render([{ ...submitted, evidence_url: "" }]);
  assert(text.indexOf(submitted.summary) < text.indexOf('class="result-byline"'));
  const repo = render([{ ...submitted, evidence_url: "https://github.com/group/project" }]);
  assert.match(repo, />github\.com\/group\/project<\/a><\/h3>/);
});
