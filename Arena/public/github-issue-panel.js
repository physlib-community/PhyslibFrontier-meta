// The panel for a ticket linked to a GitHub issue (the earlier issue workflow). Owns reading the issue through
// api/issue-detail and the prompt and comment forms that write through api/issue-write.
// It must not know about native tickets, checkpoints or agent claims.
function githubIssueURL(id) {
  return `https://github.com/leanprover-community/physlib/issues/${id.split("-").at(-1)}`;
}

export function isGithubIssue(id) {
  return /^issue-\d+$/.test(id ?? "");
}

export function createGitHubIssuePanel(workspace, {
  request, getAccess, getSource, getSurface,
  onLifecycleChange, onPromptSaved, onDraftFollowUp, announce,
  escape, formatDate, githubProfile, siteChevron, sourceURL,
}) {
  const issuePanels = new Map();

  function issueControls(sourceId) {
    if (!isGithubIssue(sourceId)) return "";
    const id = escape(sourceId);
    return `<div class="issue-actions" role="group" aria-label="GitHub issue">
    <p class="issue-context-note">Read the <button class="text-button issue-read-button" type="button"
      data-action="issue-view" data-issue="${id}" data-mode="issue" aria-controls="issue-panel-${id}" aria-expanded="false">full GitHub issue</button> before starting.</p>
    ${[["comment", "Comments"], ["edit", "Edits"]].map(([mode, label]) => `
        <button class="text-button" type="button" data-action="issue-view" data-issue="${id}"
          data-mode="${mode}" aria-controls="issue-panel-${id}" aria-expanded="false" hidden>${label}</button>
      `).join("")}
  </div>`;
  }

  function issueBody(sourceId, brief, excerpt = "") {
    return `<div class="prompt-body issue-body" id="issue-prompt-${escape(sourceId)}">
    <div data-issue-prompt>
      <div class="issue-prompt-heading">
        <h4>${brief || !excerpt ? "Agent prompt" : "GitHub issue excerpt"}</h4>
        <div class="prompt-actions" role="group" aria-label="Prompt actions">
          <button class="text-button" type="button" data-action="issue-editor" data-issue="${escape(sourceId)}" data-mode="edit">${brief ? "Edit prompt" : "Add agent prompt"}</button>
          <button class="text-button" type="button" data-action="prompt-discussion" data-issue="${escape(sourceId)}"
            aria-expanded="false" aria-controls="prompt-discussion-${escape(sourceId)}">Discuss prompt</button>
        </div>
      </div>
      <p data-issue-summary data-default-prompt="${escape(brief)}" data-issue-excerpt="${escape(excerpt)}">${escape(brief || excerpt)}</p>
      ${issueControls(sourceId)}
      <div data-prompt-revisions></div>
      <section class="issue-panel prompt-discussion" id="prompt-discussion-${escape(sourceId)}"
        data-prompt-discussion aria-label="Prompt discussion" hidden></section>
    </div>
    <div data-issue-edit-slot></div>
  </div>`;
  }

  function issuePanel(id) {
    return `<section class="issue-panel" aria-label="GitHub issue details" id="issue-panel-${escape(id)}" data-issue-panel="${escape(id)}" hidden></section>`;
  }

  function issueState(id) {
    if (!issuePanels.has(id)) issuePanels.set(id, {});
    return issuePanels.get(id);
  }

  function activeIssuePR(id) {
    const source = getSource(id);
    if (source && "active_pr" in source) return source.active_pr;
    const payload = issuePanels.get(id)?.payload;
    const open = payload?.pull_requests?.filter((pr) => pr.will_close && pr.state === "OPEN");
    const pr = open?.find((item) => !item.isDraft) ?? open?.[0];
    return pr && { title: payload.issue.title, author: pr.author?.login, created_at: pr.createdAt, draft: pr.isDraft, url: pr.url };
  }

  function hasMergedClosingPR(id) {
    return issuePanels.get(id)?.payload?.pull_requests?.some((pr) => pr.will_close && pr.state === "MERGED");
  }

  function issueLifecycle(id) {
    const payload = issuePanels.get(id)?.payload;
    if ((payload && payload.issue.state !== "open") || hasMergedClosingPR(id)) return "resolved";
    const pr = activeIssuePR(id);
    if (pr) return pr.draft ? "draft" : "review";
    if (payload?.issue.assignees?.length) return "claimed";
    return "";
  }

  function issueHistory(history) {
    if (history?.state !== "available" || !history.edits?.length) return "";
    return `<details class="issue-history"><summary class="site-disclosure">${siteChevron()}Edited</summary>
    ${history.edits.map((edit) => `<details><summary class="site-disclosure">${siteChevron()}${escape(edit.editor_login || "GitHub contributor")} · ${escape(formatDate(edit.edited_at))}</summary>
        ${edit.diff ? `<pre>${escape(edit.diff)}</pre>` : "<p>GitHub did not return this revision’s changes.</p>"}`
      + "</details>").join("")}
    ${history.has_more ? "<p>See the issue on GitHub for earlier revisions.</p>" : ""}
  </details>`;
  }

  function issueMarkdown(markdown) {
    const inline = (value) => {
      const tokens = /(\x60([^\x60\n]+)\x60)|(\*\*([^*\n]+)\*\*)|\[([^\]\n]+)\]\((https:\/\/[^\s)]+)\)|(https:\/\/[^\s<>]+[^\s<>.,!?:;)\]])/g;
      let result = "";
      let offset = 0;
      for (const match of value.matchAll(tokens)) {
        const [, , code, , bold, label, link, bare] = match;
        result += escape(value.slice(offset, match.index));
        if (code) result += '<code>' + escape(code) + '</code>';
        else if (bold) result += '<strong>' + escape(bold) + '</strong>';
        else result += '<a href="' + escape(link ?? bare) + '">' + escape(label ?? bare) + '</a>';
        offset = match.index + match[0].length;
      }
      return result + escape(value.slice(offset));
    };
    markdown = markdown.replace(/\r\n/g, "\n");
    return markdown.split(/(\x60\x60\x60[^\n]*\n[\s\S]*?\x60\x60\x60)/).map((block) => {
      if (block.startsWith("\x60\x60\x60")) return `<pre>${escape(block.slice(block.indexOf("\n") + 1, -3).trimEnd())}</pre>`;
      return block.trim().split(/\n\s*\n/).filter(Boolean).map((part) => {
        if (/^---+$/.test(part)) return "";
        if (/^#{1,6} /.test(part)) return `<h4>${inline(part.replace(/^#+ /, ""))}</h4>`;
        if (part.startsWith("> ")) return '<blockquote>' + inline(part.replace(/^> /gm, "")) + '</blockquote>';
        const lines = part.split("\n");
        const bullets = /^\s*[-*+]\s+/;
        const numbered = /^\s*\d+\.\s+/;
        const marker = lines.every((line) => bullets.test(line)) ? bullets : lines.every((line) => numbered.test(line)) ? numbered : null;
        if (marker) {
          const tag = marker === bullets ? "ul" : "ol";
          return '<' + tag + '>' + lines.map((line) => '<li>' + inline(line.replace(marker, "")) + '</li>').join("") + '</' + tag + '>';
        }
        return '<p>' + inline(part) + '</p>';
      }).join("");
    }).join("");
  }

  function issueBodyMarkdown(text) {
    return issueMarkdown(text.replace(/^<!-- \/?physlib-arena-prompt -->[ \t]*\r?$/gm, ""));
  }

  function currentIssue(issue) {
    return `<div class="issue-comment-body issue-revision-body">
    <h4>${escape(issue.title)}</h4>
    ${issue.body ? issueBodyMarkdown(issue.body) : "<p>This issue has no description.</p>"}
  </div>`;
  }

  function issueRevisions(issue, id) {
    const history = issue.history;
    const edits = history.state === "available" ? history.edits : [];
    const latest = edits[0]?.diff === issue.body ? edits[0] : null;
    const group = `issue-revision-${escape(id)}`;
    const time = (edit) => `<time datetime="${escape(edit.edited_at)}">${escape(formatDate(edit.edited_at))}</time>`;
    return `<div class="issue-revision-list">
    <details class="issue-revision" name="${group}" open>
      <summary class="site-disclosure">${siteChevron()}<strong>Current GitHub issue</strong>${latest ? time(latest) : ""}</summary>
      ${currentIssue(issue)}
    </details>
    ${edits.slice(latest ? 1 : 0).map((edit) => `<details class="issue-revision" name="${group}">
        <summary class="site-disclosure">${siteChevron()}<span>${escape(edit.editor_login || "GitHub contributor")}</span>${time(edit)}</summary>
        <div class="issue-comment-body issue-revision-body">
          ${edit.diff ? (/^(?:diff --git |--- [^\n]+\n\+\+\+ |@@ )/m.test(edit.diff)
            ? "<pre>" + escape(edit.diff) + "</pre>" : issueBodyMarkdown(edit.diff)) : "<p>GitHub did not return text for this revision.</p>"}
        </div>
      </details>`).join("")}
    ${history.has_more || history.state !== "available" ?
      `<p class="issue-revision-link"><a href="${escape(sourceURL(issue.url))}">View history on GitHub ↗</a></p>` : ""}
  </div>`;
  }

  function paintIssue(id) {
    const panel = getSurface().querySelector(`[data-issue-panel="${CSS.escape(id)}"]`);
    if (!panel) return;
    const state = issueState(id);
    const { payload, error } = state;
    const access = getAccess();
    const editingPrompt = state.mode === "edit";
    const issueView = editingPrompt ? null : state.view;
    const showPromptDiscussion = !editingPrompt && Boolean(state.promptDiscussion);
    const showComments = issueView === "comment" || showPromptDiscussion;
    const commentTarget = showPromptDiscussion ? "prompt" : "issue";
    const mode = state.mode ?? (showComments ? "comment" : null);
    const issue = payload?.issue;
    panel.hidden = !issueView;
    panel.parentElement.querySelector(".task-byline").hidden = editingPrompt;
    const editSlot = panel.parentElement.querySelector("[data-issue-edit-slot]");
    const summary = panel.parentElement.querySelector("[data-issue-summary]");
    const prompt = issue?.agent_prompt ?? summary.dataset.defaultPrompt;
    const promptView = summary.closest("[data-issue-prompt]");
    summary.textContent = prompt || summary.dataset.issueExcerpt;
    promptView.querySelector("h4").textContent = prompt || !summary.dataset.issueExcerpt ? "Agent prompt" : "GitHub issue excerpt";
    promptView.querySelector("button").textContent = prompt ? "Edit prompt" : "Add agent prompt";
    promptView.hidden = editingPrompt;
    summary.hidden = !summary.textContent;
    const promptDiscussion = promptView.querySelector("[data-prompt-discussion]");
    promptView.querySelector('[data-action="prompt-discussion"]').setAttribute("aria-expanded", String(showPromptDiscussion));
    promptDiscussion.hidden = !showPromptDiscussion;
    const revisions = issue?.prompt_revisions ?? [];
    const issueURL = githubIssueURL(id);
    const promptHistory = promptView.querySelector("[data-prompt-revisions]");
    const historyOpen = promptHistory.querySelector("details")?.open;
    promptHistory.innerHTML = revisions.length ? `<details class="prompt-revisions"${historyOpen ? " open" : ""}>
    <summary class="site-disclosure">${siteChevron()}Prompt history</summary>
    <ol>${revisions.map((revision) => `<li>
        <time datetime="${escape(revision.edited_at)}">${escape(formatDate(revision.edited_at))}</time>
        ${revision.editor_login ? `<span>${escape(revision.editor_login)}</span>` : ""}
        <div class="issue-comment-body">${revision.prompt === null ? "<p>Prompt removed.</p>" : issueMarkdown(revision.prompt)}</div>
      </li>`).join("")}</ol>
  </details>` : "";
    const active = document.activeElement;
    const selection = active.matches(".issue-editor textarea") && (
      panel.contains(active) || editSlot.contains(active) || promptDiscussion.contains(active))
      ? [active.selectionStart, active.selectionEnd] : null;
    const actions = panel.parentElement.querySelectorAll('[data-action="issue-editor"]');
    for (const action of actions) action.setAttribute("aria-expanded", String(action.dataset.mode === mode));
    for (const action of panel.parentElement.querySelectorAll('[data-action="issue-view"]')) {
      const view = action.dataset.mode;
      if (view !== "issue") {
        action.hidden = !issueView;
        const tally = view === "comment" ? (issue?.comment_count ?? getSource(id)?.comments) : issue?.history?.count;
        const label = view === "comment" ? "Comments" : "Edits";
        action.textContent = Number.isInteger(tally) ? `${label} ${tally}` : label;
      }
      action.setAttribute("aria-expanded", String(view === issueView));
    }
    const comments = (payload?.comments ?? []).filter((comment) => !showPromptDiscussion || comment.prompt_text != null);
    const commentText = comments.map((comment) => `<li>
    <div class="comment-byline">${comment.author_login ? githubProfile(comment.author_login, { chip: true }) : "GitHub contributor"}
      ${!showPromptDiscussion && comment.prompt_text != null ? '<span>On prompt</span>' : ""}
      ${comment.created_at ? `<a class="comment-date" href="${escape(sourceURL(comment.url))}" title="Comment on GitHub"><time datetime="${escape(comment.created_at)}">${escape(formatDate(comment.created_at))}</time></a>` : ""}
      ${access.issue_write_session && comment.author_login?.toLowerCase() === access.user?.login?.toLowerCase() ?
        `<button class="text-button" type="button" data-action="issue-editor" data-mode="edit-comment" data-issue="${escape(id)}" data-comment="${comment.id}">Edit</button>
          <button class="text-button" type="button" data-action="issue-delete-comment" data-issue="${escape(id)}" data-comment="${comment.id}">Delete</button>` : ""}
      <button class="text-button comment-follow-up" type="button" data-action="draft-follow-up" data-issue="${escape(id)}" data-comment="${comment.id}">Draft issue</button>
    </div>
    <div class="issue-comment-body">${issueMarkdown(comment.prompt_text ?? comment.body)}</div>${issueHistory(comment.history)}</li>`).join("");
    const newComment = showPromptDiscussion ? state.promptDraft : state.commentDraft;
    const value = mode === "comment" ? newComment : state.body ??
      (editingPrompt ? prompt : state.baseline?.prompt_text ?? state.baseline?.body);
    const readyToPublish = access.issue_write_session && issue && !state.pending;
    const form = !mode ? "" : `<form class="issue-editor${mode === "comment" ? " issue-composer" : ""}" data-issue="${escape(id)}" data-mode="${mode}" data-target="${commentTarget}">
      <label>${editingPrompt ? "Agent prompt" : mode === "edit-comment" ? "Edit comment" :
        showPromptDiscussion ? "Comment on the prompt" : "Add a comment"}
        <textarea name="body" rows="3" required maxlength="65536">${escape(value)}</textarea>
      </label>
      <p class="issue-feedback" role="status" data-write-status></p>
      <div class="issue-editor-footer">
        ${!access.issue_writes ? '<span class="issue-feedback">Publishing is unavailable in this preview.</span>' : ""}
        <div class="prompt-tools">
          ${mode !== "comment" ? `<button type="button" class="text-button" data-action="issue-editor" data-issue="${escape(id)}">Cancel</button>` : ""}
          ${access.issue_writes && !access.issue_write_session
            ? '<button type="button" class="button" data-action="access">Sign in with GitHub</button>'
            : `<button type="submit" class="button primary"${readyToPublish ? "" : " disabled"}>${editingPrompt ? "Save prompt" : mode === "comment" ? "Post comment" : "Save comment"}</button>`}
        </div>
      </div>
    </form>`;
    editSlot.innerHTML = editingPrompt ? form : "";
    const githubFallback = `<p class="issue-feedback"><a href="${escape(issueURL)}">${showComments ? "View discussion on GitHub" : "View issue on GitHub"} ↗</a></p>`;
    const discussion = showComments ? `${error ? githubFallback : ""}
    ${issue && !commentText && !payload.next_page ?
      `<p>${showPromptDiscussion ? "No prompt comments yet." : "No comments yet."}</p>` : ""}
    ${commentText || payload?.next_page ? `<div class="issue-thread">
        ${commentText ? `<ul>${commentText}</ul>` : ""}
        ${payload.next_page ? `<button class="text-button" data-action="issue-more" data-issue="${escape(id)}" type="button">Load more comments</button>` : ""}
      </div>` : ""}
    ${form}` : "";
    panel.innerHTML = issueView === "issue" ?
      `<div class="issue-full">${issue ? currentIssue(issue) : githubFallback}</div>` :
      issueView === "edit" ?
        `${error ? githubFallback : ""}<div class="issue-revisions">${issue ? issueRevisions(issue, id) : ""}</div>` :
        showPromptDiscussion ? "" : discussion;
    promptDiscussion.innerHTML = showPromptDiscussion ? discussion : "";
    if (selection) {
      const textarea = (editingPrompt ? editSlot : showPromptDiscussion ? promptDiscussion : panel).querySelector(".issue-editor textarea");
      textarea?.focus({ preventScroll: true });
      textarea?.setSelectionRange(...selection);
    }
  }

  async function loadIssue(id, page = 1, force = false) {
    const state = issueState(id);
    if (state.pending && !force) return;
    const requestId = state.requestId = (state.requestId ?? 0) + 1;
    const previousLifecycle = issueLifecycle(id);
    state.pending = true;
    state.error = "";
    paintIssue(id);
    try {
      const payload = await request(`api/issue-detail?${new URLSearchParams({ id, page })}`);
      if (requestId !== state.requestId) return;
      if (page > 1) {
        const comments = new Map(state.payload.comments.map((item) => [item.id, item]));
        for (const item of payload.comments) comments.set(item.id, item);
        payload.comments = Array.from(comments.values());
      }
      state.payload = payload;
    } catch (error) {
      if (requestId === state.requestId) state.error = error.message;
    } finally {
      if (requestId === state.requestId) {
        state.pending = false;
        const boardRepainted = previousLifecycle !== issueLifecycle(id) && onLifecycleChange(id);
        if (!boardRepainted) paintIssue(id);
      }
    }
  }

  function loadOpenIssue() {
    const panel = getSurface().querySelector("[data-issue-panel]");
    if (!panel) return;
    const id = panel.dataset.issuePanel;
    const state = issueState(id);
    if (!state.payload && !state.pending && !state.error) loadIssue(id);
    else paintIssue(id);
  }

  workspace.addEventListener("click", async (event) => {
    const button = event.target.closest("button[data-issue]");
    if (!button) return;
    const { action } = button.dataset;
    if (action === "issue-editor") {
      const source = button.dataset.issue;
      const state = issueState(source);
      const closingPrompt = state.mode === "edit" && !button.dataset.mode;
      const card = button.closest(".goal-details");
      state.mode = state.mode === button.dataset.mode ? null : button.dataset.mode;
      state.body = undefined;
      state.baseline = state.mode === "edit" ? state.payload?.issue :
        state.mode === "edit-comment" ? state.payload?.comments.find((comment) => comment.id === Number(button.dataset.comment)) : null;
      if (state.mode && getAccess().issue_writes && !state.payload && !state.pending) loadIssue(source);
      else paintIssue(source);
      if (state.mode) {
        card?.querySelector(".issue-editor textarea")?.focus();
      } else if (closingPrompt) {
        card?.querySelector('[data-action="issue-editor"][data-mode="edit"]')?.focus();
      }
      return;
    }
    if (action === "draft-follow-up") {
      const sourceId = button.dataset.issue;
      const comment = issuePanels.get(sourceId)?.payload?.comments.find((entry) => entry.id === Number(button.dataset.comment));
      if (comment?.url) onDraftFollowUp(sourceId, comment);
      return;
    }
    if (action === "issue-delete-comment") {
      if (!window.confirm("Delete your comment from GitHub?")) return;
      button.disabled = true;
      try {
        await request("api/issue-write", { action: "delete-comment", source_id: button.dataset.issue, comment_id: Number(button.dataset.comment) });
        await loadIssue(button.dataset.issue, 1, true);
        announce("Comment deleted from GitHub.");
      } catch (error) {
        announce(error.message);
      } finally {
        button.disabled = false;
      }
      return;
    }
    if (action === "prompt-discussion") {
      const source = button.dataset.issue;
      const state = issueState(source);
      state.promptDiscussion = !state.promptDiscussion;
      state.view = null;
      state.mode = null;
      if (state.promptDiscussion && !state.payload && !state.pending) loadIssue(source);
      else paintIssue(source);
      return;
    }
    if (action === "issue-view") {
      const source = button.dataset.issue;
      const state = issueState(source);
      const chosen = button.dataset.mode;
      state.view = state.view === chosen ? (chosen === "issue" ? null : "issue") : chosen;
      state.promptDiscussion = false;
      state.mode = null;
      if (state.view && !state.payload && !state.pending) loadIssue(source);
      else paintIssue(source);
      return;
    }
    if (action === "issue-more") {
      const state = issueState(button.dataset.issue);
      if (state.payload?.next_page) loadIssue(button.dataset.issue, state.payload.next_page);
      return;
    }
  });

  workspace.addEventListener("input", (event) => {
    const editor = event.target.closest(".issue-editor");
    if (editor && event.target.name === "body") {
      const state = issueState(editor.dataset.issue);
      const field = editor.dataset.mode !== "comment" ? "body" :
        editor.dataset.target === "prompt" ? "promptDraft" : "commentDraft";
      state[field] = event.target.value;
    }
  });

  workspace.addEventListener("submit", async (event) => {
    const form = event.target;
    if (!form.matches(".issue-editor")) return;
    event.preventDefault();
    const state = issueState(form.dataset.issue);
    const action = form.dataset.mode;
    const fields = Object.fromEntries(new FormData(form));
    if (!getAccess().issue_write_session || !state.payload?.issue) return;
    const expected = state.baseline ?? state.payload.issue;
    const send = form.querySelector('button[type="submit"]');
    const feedback = form.querySelector("[data-write-status]");
    send.disabled = true;
    try {
      await request("api/issue-write", { ...fields, action: action === "edit" ? "edit-prompt" : action, source_id: form.dataset.issue,
        ...(action === "edit" ? { expected_body: expected.body } : {}),
        ...(action === "comment" ? { target: form.dataset.target } : {}),
        ...(action === "edit-comment" ? { comment_id: expected.id, expected_body: expected.body } : {}) });
      state.mode = null;
      state.body = undefined;
      if (action === "comment") state[form.dataset.target === "prompt" ? "promptDraft" : "commentDraft"] = undefined;
      state.baseline = null;
      if (action === "edit") state.view = null;
      await loadIssue(form.dataset.issue, 1, true);
      if (action === "edit") onPromptSaved();
      announce(action === "edit" ? "Prompt updated on GitHub." :
        action === "edit-comment" ? "Comment updated on GitHub." : "Comment posted on GitHub.");
    } catch (error) {
      feedback.textContent = error.message;
    } finally {
      send.disabled = false;
    }
  });

  return {
    promptMarkup: issueBody,
    panelMarkup: issuePanel,
    refresh: loadOpenIssue,
    currentPrompt: id => issuePanels.get(id)?.payload?.issue.agent_prompt,
    assignees: id => issuePanels.get(id)?.payload?.issue.assignees,
    activePR: activeIssuePR,
    lifecycle: issueLifecycle,
    isCompleted: id => issuePanels.get(id)?.payload?.issue.state === "closed" && hasMergedClosingPR(id),
  };
}
