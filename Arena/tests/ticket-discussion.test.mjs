import assert from "node:assert/strict";
import test from "node:test";
import { createTicketDiscussion } from "../public/ticket-discussion.js";

const escape = value => String(value ?? "").replaceAll("&", "&amp;").replaceAll("<", "&lt;");
const discussion = createTicketDiscussion({ escape, formatDate: String, commentAuthor: () => "user" });
const ticket = {
  id: "goal-a", revision: 4,
  directions: [
    { id: "first", sample_author: "orbit-reader", text: "What is fixed?", likes: 0 },
    { id: "other", text: "Separate topic", likes: 0 },
    { id: "answer", reply_to: "first", author_login: "projector", text: "Energy < E", likes: 1 },
    { id: "followup", reply_to: "answer", text: "Why?", likes: 0 },
  ],
};

test("both discussion views group replies and preserve the immediate parent", () => {
  for (const inline of [true, false]) {
    const html = discussion(ticket, { inline });
    const ids = Array.from(html.matchAll(/class="direction-comment" id="comment-([^"]+)"/g), m => m[1]);
    assert.deepEqual(ids, ["first", "answer", "followup", "other"]);
    assert.equal(html.match(/class="direction-row direction-reply"/g)?.length, 2);
    assert.equal(html.match(/class="text-button reply-reference"/g)?.length, 2);
    assert.match(html, /data-id="first"><span aria-hidden="true">↳<\/span><span class="sr-only">In reply to<\/span> orbit-reader: “What is fixed\?”<\/button>/);
    assert.match(html, /data-id="answer"><span aria-hidden="true">↳<\/span><span class="sr-only">In reply to<\/span> projector: “Energy &lt; E”<\/button>/);
    const followupRow = html.split('id="comment-followup"')[1].split("</li>")[0];
    assert(followupRow.indexOf("comment-byline") < followupRow.indexOf("reply-reference"));
    assert(followupRow.indexOf("reply-reference") < followupRow.indexOf("direction-text"));
    assert.match(html, /Energy &lt; E/);
  }
});

test("separate reply and top-level drafts survive a render", () => {
  const html = discussion(ticket, {
    draft: { text: "Top level", revision: 3 },
    reply: { id: "answer", text: "Reply draft", revision: 4 },
  });
  assert.match(html, /data-reply-to="answer" data-revision="4"/);
  assert.match(html, /aria-label="Write a reply"[^>]*>Reply draft<\/textarea>/);
  assert.match(html, /aria-label="Add a comment"[^>]*>Top level<\/textarea>/);
});

test("read-only replies retain the affordance and a deleted parent retains its children", () => {
  const directions = ticket.directions.map(c => c.id === "answer" ? { ...c, deleted: true, text: "" } : c);
  const html = discussion({ ...ticket, directions }, { readOnly: true, reply: { id: "answer" } });
  assert.equal(html.match(/data-action="reply-to-comment"[^>]* disabled>/g)?.length, 3);
  assert.match(html, /id="comment-answer"><p class="deleted-comment">Deleted comment<\/p>/);
  assert.match(html, /data-id="answer"><span aria-hidden="true">↳<\/span><span class="sr-only">In reply to<\/span> a deleted comment<\/button>/);
  assert.doesNotMatch(html, /class="direction-form reply-compose"/);
});

test("the plain comment composer preserves drafts and earlier feedback labels", () => {
  const directions = [
    { id: "approach", kind: "roadmap", text: "Try a finite-volume calculation.", likes: 3, question_revision: 3 },
    { id: "check", kind: "evidence", text: "Give an independent check.", likes: 2, question_revision: 4 },
  ];
  const goal = { ...ticket, directions };
  const html = discussion(goal, { draft: { text: "Try the large-volume limit", revision: 3 } });
  assert.match(html, /Direction suggestion.*href="#question\/goal-a\/revision\/3"/);
  assert.match(html, /Evidence request<\/span>/);
  assert.match(html, /id="like-approach"[^>]*data-id="approach"/);
  assert.match(html, /class="direction-form direction-compose" data-goal="goal-a" data-revision="3"/);
  assert.match(html, /Try the large-volume limit<\/textarea>/);
  assert.match(html, /type="submit">Comment<\/button>/);
  assert.doesNotMatch(html, /name="kind"|cancel-feedback/);
});
