// Renders a ticket's discussion: comments, replies, likes, and the action beside the Discussion heading.
// Owns markup only. app.js handles the clicks and form posts, and the board's capability flags decide which
// controls appear.
const feedbackKinds = {
  roadmap: "Direction suggestion",
  evidence: "Evidence request",
};

function commentThreads(directions) {
  const byId = new Map(directions.map(comment => [comment.id, comment]));
  const children = new Map();
  for (const comment of directions) {
    const parent = byId.has(comment.reply_to) ? comment.reply_to : null;
    if (!children.has(parent)) children.set(parent, []);
    children.get(parent).push(comment);
  }
  const ordered = [];
  const pending = [...(children.get(null) || [])].reverse();
  while (pending.length) {
    const comment = pending.pop();
    ordered.push({ comment, parent: byId.get(comment.reply_to) });
    const replies = children.get(comment.id) || [];
    for (let i = replies.length - 1; i >= 0; i--) pending.push(replies[i]);
  }
  return ordered;
}

export function createTicketDiscussion({ escape, formatDate, commentAuthor }) {
  function commentBody(comment, goalId, editing, canAddCheck) {
    const id = escape(comment.id);
    if (editing?.id === comment.id) {
      return `<form class="direction-form" data-goal="${goalId}" data-direction="${id}">
        <textarea name="text" rows="3" maxlength="1000" required aria-label="Edit comment">${escape(editing.text)}</textarea>
        <button class="button button--blue-dark" type="submit">Save</button>
        <button class="text-button" type="button" data-action="cancel-comment-edit" data-id="${id}">Cancel</button>
      </form>`;
    }
    const text = `<p class="direction-text">${escape(comment.text)}</p>`;
    if (!comment.can_edit && !comment.can_delete && !canAddCheck) return text;
    return `${text}<div class="comment-actions">
      ${canAddCheck ? `<button class="text-button" type="button" data-action="comment-to-check" data-id="${id}" data-goal="${goalId}">Add as check</button>` : ""}
      ${comment.can_edit ? `<button class="text-button" type="button" data-action="edit-direction" data-id="${id}" data-goal="${goalId}">Edit</button>` : ""}
      ${comment.can_delete ? `<button class="text-button direction-delete" type="button" data-action="delete-direction" data-id="${id}" data-goal="${goalId}" aria-label="Delete comment">Delete</button>` : ""}
    </div>`;
  }

  function replyComposer(draft, goalId) {
    const target = escape(draft.id);
    return `<form class="direction-form reply-compose" data-goal="${goalId}" data-reply-to="${target}" data-revision="${escape(draft.revision)}">
      <textarea name="text" rows="2" maxlength="1000" required aria-label="Write a reply" placeholder="Write a reply…">${escape(draft.text)}</textarea>
      <div class="reply-actions">
        <button class="text-button" type="button" data-action="cancel-comment-reply" data-goal="${goalId}" data-id="${target}">Cancel</button>
        <button class="button button--blue-dark" type="submit">Comment</button>
      </div>
    </form>`;
  }

  function commentRow({ comment, parent }, { id: goalId, revision, reply, readOnly, editingDirection, canAddCheck }) {
    const id = escape(comment.id);
    const classes = parent ? "direction-row direction-reply" : "direction-row";
    if (comment.deleted) {
      return `<li class="${classes}"><div class="direction-comment" id="comment-${id}"><p class="deleted-comment">Deleted comment</p></div></li>`;
    }
    const parentName = parent?.author_login || parent?.sample_author || "Guest";
    const replyReference = parent
      ? `<button type="button" class="text-button reply-reference" data-action="show-parent-comment" data-id="${escape(parent.id)}"><span aria-hidden="true">↳</span><span class="sr-only">In reply to</span> ${parent.deleted ? "a deleted comment" : `${escape(parentName)}: “${escape(parent.text)}”`}</button>`
      : "";
    const replyOpen = reply?.id === comment.id && !readOnly;
    const replyTitle = readOnly ? "Replies are read-only in this preview" : "Reply";
    const likeAction = comment.liked ? "Remove like" : "Like comment";
    const likes = `${comment.likes} ${comment.likes === 1 ? "like" : "likes"}`;
    const disabled = readOnly ? " disabled" : "";
    const feedback = Object.hasOwn(feedbackKinds, comment.kind) ? feedbackKinds[comment.kind] : null;
    const olderVersion = feedback && Number.isInteger(comment.question_revision) && revision !== comment.question_revision
      ? `<a href="#question/${encodeURIComponent(goalId)}/revision/${comment.question_revision}">Ticket version ${comment.question_revision}</a>` : "";
    return `<li class="${classes}">
      <div class="direction-comment" id="comment-${id}">
        <div class="comment-byline">${commentAuthor(comment)}
          <span class="comment-time-reaction">
            ${comment.created_at ? `<time datetime="${escape(comment.created_at)}">${escape(formatDate(comment.created_at))}</time>` : ""}
            <button type="button" class="text-button comment-like" id="like-${id}" data-action="vote" data-kind="direction" data-id="${id}" data-vote-value="1"
              aria-pressed="${Boolean(comment.liked)}" aria-label="${readOnly ? "Comment" : likeAction}, ${likes}" title="${readOnly ? "Likes" : likeAction}"${disabled}><svg width="16" height="16" aria-hidden="true"><use href="#site-thumbsup"/></svg> ${comment.likes}</button>
            <button type="button" class="text-button comment-reply" data-action="reply-to-comment" data-goal="${goalId}" data-id="${id}" aria-label="Reply to comment" aria-expanded="${replyOpen}" title="${replyTitle}"${disabled}>
              <svg viewBox="0 0 20 20" width="16" height="16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m8 4-5 5 5 5M3 9h7c4 0 7 2 7 6"/></svg>
            </button>
          </span>
          ${feedback ? `<span class="site-tag">${feedback}</span>${olderVersion}` : ""}
          ${comment.edited_at ? '<span>Edited</span>' : ""}
        </div>
        ${replyReference}
        ${commentBody(comment, goalId, editingDirection, canAddCheck)}
        ${replyOpen ? replyComposer(reply, goalId) : ""}
      </div>
    </li>`;
  }

  // A thin line between comments where the ticket's status changed, so the comments read in order.
  // Changes with no comment between them fold into the latest one; it opens the whole run, oldest first, as a popup.
  function eventLine(event) {
    return `<span${event.note ? ` title="${escape(event.note)}"` : ""}>${escape(event.label)}</span><time datetime="${escape(event.at)}">${escape(formatDate(event.at))}</time>`;
  }

  function eventRows(events) {
    if (!events.length) return [];
    const latest = events.at(-1);
    if (events.length === 1) return [`<li class="discussion-event">${eventLine(latest)}</li>`];
    return [`<li class="discussion-events"><details>
      <summary class="discussion-event site-disclosure" aria-label="${escape(latest.label)}, and ${events.length - 1} earlier">${eventLine(latest)}<svg class="site-chevron" aria-hidden="true" focusable="false"><use href="#site-chevron-right"/></svg></summary>
      <ul>${events.map(event => `<li>${eventLine(event)}</li>`).join("")}</ul>
    </details></li>`];
  }

  function rows(goal, options) {
    const events = [...(goal.events || [])];
    const out = [];
    for (const row of commentThreads(goal.directions)) {
      // Replies stay with their thread; a marker goes before the first thread started after it.
      const before = [];
      while (!row.parent && events.length && row.comment.created_at && events[0].at <= row.comment.created_at) before.push(events.shift());
      out.push(...eventRows(before), commentRow(row, options));
    }
    return out.concat(eventRows(events)).join("");
  }

  function discussion(goal, { inline = false, draft, reply, editingDirection, readOnly, proposal = false } = {}) {
    const id = escape(goal.id);
    const commentRevision = draft?.revision ?? goal.revision;
    const heading = inline ? "h4" : "h2";
    let ticketAction = "";
    if (inline && !proposal) {
      ticketAction = `<a href="#roadmap/${encodeURIComponent(goal.id)}">View Prompt and Roadmap <span aria-hidden="true">→</span></a>`;
    } else if (inline && !readOnly) {
      if (goal.can_volunteer_draft) {
        ticketAction = `<button class="button button--blue-dark" type="button" data-action="volunteer-agent" data-id="${id}">Draft with AI</button>`;
      } else {
        const message = goal.draft_assignment ? "A volunteer’s agent is drafting." : "Two upvotes unlock Draft with AI.";
        ticketAction = `<span class="proposal-draft-note">${message}</span>`;
      }
    }
    // Signed out, the composer is shown greyed out with the sign-in step beside its button.
    const signedOut = typeof document !== "undefined" && document.documentElement.hasAttribute("data-signed-out");
    return `<div class="goal-details" id="details-${id}">
      <section class="directions" aria-labelledby="discussion-${id}">
        <header class="discussion-heading">
          <${heading} id="discussion-${id}" tabindex="-1">Discussion</${heading}>
          ${ticketAction}
        </header>
        <p class="discussion-notice" role="status" hidden></p>
        <ul class="direction-list">
          ${rows(goal, { id, revision: goal.revision, reply, readOnly, editingDirection, canAddCheck: Boolean(goal.can_manage_checks) && !readOnly })}
        </ul>
        <form class="direction-form direction-compose" data-goal="${id}" data-revision="${commentRevision}">
          <textarea name="text" rows="2" maxlength="1000" required aria-label="Add a comment" placeholder="Add a comment…"${readOnly || signedOut ? " disabled" : ""}>${escape(draft?.text)}</textarea>
          ${signedOut && !readOnly ? '<p class="sign-in-note"><button type="button" class="text-button" data-action="access">Sign in with GitHub</button> to comment.</p>' : ""}
          <button class="button button--blue-dark" type="submit"${readOnly || signedOut ? " disabled" : ""}>Comment</button>
        </form>
      </section>
    </div>`;
  }

  return discussion;
}
