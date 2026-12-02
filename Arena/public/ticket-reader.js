import { previewRoadmaps } from "./preview-roadmaps.js?v=3";

export function ticketTarget(hash = location.hash) {
  const diff = /^#history\/([^/]+)\/diff\/([1-9]\d*)\/([1-9]\d*)$/.exec(hash);
  const match = diff || /^#(roadmap|discussion|history)\/([^/]+)(?:\/(prompt|steps|[1-9]\d*))?$/.exec(hash);
  if (!match) return null;
  try {
    if (diff) return { kind: "history", goal: decodeURIComponent(diff[1]), from: Number(diff[2]), to: Number(diff[3]) };
    if (match[3] && match[1] !== "roadmap") return null;
    return { kind: match[1], goal: decodeURIComponent(match[2]), section: match[3] };
  } catch {
    return null;
  }
}

export function createTicketReader(root, {
  escape, sourceURL, formatDate, githubProfile, siteChevron, request,
  pipelineStatusLabels, goalPipelineStatus, available, editable,
}) {
  let progressMarkup = "";

  function scrollToRoadmap({ goal, section }) {
    const heading = root.querySelector("h1");
    const sectionId = ["prompt", "steps"].includes(section) ? `${section}-${goal}` : `roadmap-${goal}-part-${section}`;
    const target = section && document.getElementById(sectionId);
    for (const link of root.querySelectorAll("[data-roadmap-section]")) {
      const current = section === "prompt" || !section ? "prompt" : "steps";
      if (link.dataset.roadmapSection === current) link.setAttribute("aria-current", "location");
      else link.removeAttribute("aria-current");
    }
    (target || heading)?.focus({ preventScroll: true });
    (target || root).scrollIntoView();
  }

  function seededRoadmap(goal) {
    if (!Object.hasOwn(previewRoadmaps, goal.id)) return null;
    const { approach, alternative, tasks, review, source } = previewRoadmaps[goal.id];
    const draft = tasks.map(({ title, depends, output }, index) =>
      `${index + 1}. ${title}\n${output}${depends.length ? `\nDepends on ${depends.join(", ")}` : ""}`
    ).join("\n\n");
    if (goal.roadmap !== draft) return null;
    const href = `#roadmap/${encodeURIComponent(goal.id)}`;
    const url = sourceURL(source.url);
    return [
      { title: "", body: `<p>${escape(approach)}</p><p><strong>Alternative approach</strong> ${escape(alternative)}</p>` },
      ...tasks.map(({ title, depends, output }, index) => ({
        title: `${index + 1}. ${title}`, level: 1,
        body: `<p>${escape(output)}</p>${depends.length ? `<p class="roadmap-dependencies">Depends on ${depends.length === 1 ? "task" : "tasks"} ${depends.map((number) => `<a href="${href}/${number}">${number}</a>`).join(", ")}</p>` : ""}`
      })),
      { title: "Review criteria", level: 1, body: `<p>${escape(review)}</p>${url ? `<p><a href="${escape(url)}">${escape(source.title)} ↗</a></p>` : ""}` }
    ];
  }

  function authoredRoadmap(text) {
    const parts = [{ title: "", level: 0, blocks: [] }];
    let lines = [];
    let fence = null;
    const flush = () => {
      const content = escape(lines.join("\n"));
      if (fence) parts.at(-1).blocks.push(`<pre><code>${content}</code></pre>`);
      else if (lines.length) parts.at(-1).blocks.push(`<p>${content}</p>`);
      lines = [];
    };
    for (const line of text.replace(/\r\n?/g, "\n").split("\n")) {
      const marker = /^ {0,3}(`{3,}|~{3,})(.*)$/.exec(line);
      if (fence) {
        if (marker?.[1].startsWith(fence) && !marker[2].trim()) {
          flush();
          fence = null;
        } else lines.push(line);
        continue;
      }
      if (marker) {
        flush();
        fence = marker[1];
        continue;
      }
      const heading = /^(#{1,3})[ \t]+(\S.*?)\s*$/.exec(line);
      if (heading) {
        flush();
        parts.push({ title: heading[2], level: heading[1].length, blocks: [] });
      } else if (!line.trim()) flush();
      else lines.push(line);
    }
    flush();
    return parts.map(({ title, level, blocks }) => ({ title, level, body: blocks.join("") }));
  }

  function roadmapStepCount(roadmap) {
    let fence = "";
    let checklistCount = 0;
    let checked = 0;
    let numbered = 0;
    for (const line of (roadmap || "").split(/\r?\n/)) {
      const marker = /^ {0,3}(`{3,}|~{3,})(.*)$/.exec(line);
      if (marker) {
        if (!fence) fence = marker[1];
        else if (marker[1].startsWith(fence) && !marker[2].trim()) fence = "";
        continue;
      }
      if (fence) continue;
      const item = /^\s*(?:[-+*]|\d+[.)])\s+\[([ xX])\]\s+\S/.exec(line);
      if (item) {
        checklistCount++;
        if (item[1].toLowerCase() === "x") checked++;
      }
      if (/^\d+[.)]\s+\S/.test(line)) numbered++;
    }
    if (checklistCount) return `${checked}/${checklistCount} roadmap steps complete`;
    return numbered ? `${numbered} roadmap ${numbered === 1 ? "step" : "steps"}` : "";
  }

  function approvedBy(approval) {
    const author = approval.approver_login ? ` by ${githubProfile(approval.approver_login)}` : "";
    const time = approval.approved_at ? ` · <time datetime="${escape(approval.approved_at)}">${escape(formatDate(approval.approved_at))}</time>` : "";
    return `${author}${time}`;
  }

  function ticketProgress(goal, { view, readOnly, edit }) {
    const stage = goalPipelineStatus(goal);
    const agentAction = stage === "queued" && available(goal) && !edit
      ? `<button type="button" class="button button--blue-dark" data-action="${readOnly ? "copy-goal" : "volunteer-agent"}" data-id="${escape(goal.id)}">${readOnly ? "Copy for your agent" : "Volunteer your agent"}</button>` : "";
    const steps = roadmapStepCount(goal.roadmap);
    const stages = [...pipelineStatusLabels.keys()];
    const activeIndex = stages.indexOf(stage);
    const currentApproval = goal.approval?.revision === goal.revision ? goal.approval : null;
    const approval = currentApproval
      ? `<span>Revision ${escape(currentApproval.revision)} approved${approvedBy(currentApproval)}</span>`
      : goal.approval_required ? `<span>Revision ${escape(goal.revision)} awaits maintainer approval.</span>` : "";
    const canApproveRevision = Boolean(goal.description && goal.evidence);
    const queueAction = view === "roadmap" && !edit && goal.approval_required && !readOnly &&
      (goal.queued ? goal.can_manage_queue : goal.can_approve)
      ? `<button type="button" class="button ${goal.queued ? "" : "button--blue-dark"}" data-action="toggle-goal-queue" data-id="${escape(goal.id)}" data-revision="${escape(goal.revision)}"${goal.queued || canApproveRevision ? "" : " disabled"}>${goal.queued ? "Pause dispatch" : "Approve revision " + escape(goal.revision)}</button>`
      : !readOnly && view !== "roadmap" && goal.can_approve
        ? `<a href="#roadmap/${encodeURIComponent(goal.id)}">Review revision ${escape(goal.revision)}</a>` : "";
    const note = view === "roadmap" && goal.approval_required && (goal.can_edit || goal.can_approve)
      ? !canApproveRevision ? "<span>A prompt and answer criteria are required for approval.</span>" :
        goal.can_edit && currentApproval ? "<span>Saving edits returns this ticket to draft.</span>" : "" : "";
    return `<div class="ticket-progress" tabindex="-1">
      ${activeIndex < 0 ? "" : `<ol class="ticket-stages" aria-label="Ticket progress">${stages.map((key, index) =>
        `<li${index === activeIndex ? ' aria-current="step"' : index < activeIndex ? ' class="stage-passed"' : ""}>${escape(pipelineStatusLabels.get(key).short)}</li>`).join("")}</ol>`}
      ${steps || approval || queueAction || agentAction || note ? `<div class="ticket-work">${steps ? `<span>${escape(steps)}</span>` : ""}
        ${approval}${queueAction}${note}${agentAction}</div>` : ""}
    </div>`;
  }

  function refreshProgress(goal, options) {
    const panel = root.querySelector(".ticket-progress");
    if (!panel || panel.contains(document.activeElement)) return;
    const markup = ticketProgress(goal, options);
    if (markup !== progressMarkup) {
      panel.outerHTML = markup;
      progressMarkup = markup;
    }
  }

  function ticketNavigation(goal, view, page) {
    const key = encodeURIComponent(goal.id);
    const section = !page?.section || page.section === "prompt" ? "prompt" : "steps";
    const link = (label, path, part) => {
      const selected = part ? view === "roadmap" && section === part : view === "ticket";
      return `<li><a class="site-nav-link site-sidebar-link" href="#${path}"${part ? ` data-roadmap-section="${part}"` : ""}${selected ? ' aria-current="location"' : ""}>${label}</a></li>`;
    };
    return `<aside class="page-editorial-sidebar ticket-sidebar"><nav aria-label="Ticket"><ul>
      ${link("Prompt", `roadmap/${key}/prompt`, "prompt")}
      ${link("Roadmap", `roadmap/${key}/steps`, "steps")}
      ${link("Discussion", `discussion/${key}`)}
    </ul></nav></aside>`;
  }

  function ticketActions(goal, view, issue, page, record) {
    const onHistoryList = view === "history" && !page?.from && !record;
    const history = goal && !issue
      ? `<a class="ticket-history-link" href="#history/${encodeURIComponent(goal.id)}"${onHistoryList ? ' aria-current="page"' : ""}>View history</a>` : "";
    return `<nav class="ticket-actions" aria-label="Ticket actions"><a class="button button--blue-dark site-back" href="#goals" data-back-to-goals>${siteChevron("left")}Back to Goals</a>${history}</nav>`;
  }

  function roadmapArticle(goal, edit, id, readOnly) {
    const href = `#roadmap/${encodeURIComponent(goal.id)}`;
    const promptEdit = edit?.field === "description" ? edit : null;
    const roadmapEdit = edit?.field === "roadmap" ? edit : null;
    const parts = roadmapEdit || !goal.roadmap?.trim() ? [] : seededRoadmap(goal) ?? authoredRoadmap(goal.roadmap);
    const sections = parts.filter((part) => part.title);
    const hasLeadHeading = sections[0]?.level === 1 && sections.length > 1 &&
      sections.slice(1).every((section) => section.level > 1);
    const contentsLevel = sections.reduce((level, section) => hasLeadHeading && section.level === 1
      ? level : Math.min(level, section.level), Infinity);
    const contents = sections.map((section, index) => section.level === contentsLevel
      ? `<li><a href="${href}/${index + 1}">${escape(section.title)}</a></li>` : "").filter(Boolean);
    let number = 0;
    const rendered = parts.map(({ title, level, body: text }) => {
      if (!title) return text;
      const heading = `h${3 + Math.max(0, level - contentsLevel)}`;
      return `<section><${heading} id="roadmap-${id}-part-${++number}" tabindex="-1">${escape(title)}</${heading}>${text}</section>`;
    });
    let leadEnd = parts.length && !parts[0].title ? 1 : 0;
    if (hasLeadHeading) leadEnd += 1;
    const lead = rendered.slice(0, leadEnd).join("");
    const body = rendered.slice(leadEnd).join("");
    return `<article class="goal-roadmap" id="roadmap-${id}" aria-labelledby="roadmap-title-${id}" data-ticket-id="${id}" data-roadmap-document>
      <header class="draft-heading"><h1 id="roadmap-title-${id}" tabindex="-1">${escape(goal.title)}</h1></header>
      <section class="reader-prompt" aria-labelledby="prompt-${id}">
        ${ticketPrompt(goal, promptEdit, id, Boolean(roadmapEdit), readOnly)}
      </section>
      <section class="reader-roadmap" aria-labelledby="steps-${id}">
        <header class="draft-heading"><h2 id="steps-${id}" tabindex="-1">Roadmap</h2>
          ${edit || readOnly || !editable(goal) ? "" : `<button type="button" class="text-button" data-action="edit-goal" data-id="${id}" data-edit-field="roadmap">Edit roadmap</button>`}
        </header>
      ${roadmapEdit ? `<form class="goal-edit-form" data-goal="${id}">
        <label>Draft roadmap <textarea id="roadmap-editor-${id}" name="roadmap" maxlength="1000000" rows="18" placeholder="List proposed tasks and any dependencies. Start section headings with #, ##, or ###.">${escape(roadmapEdit.roadmap)}</textarea></label>
        <p class="form-note" role="status">${escape(roadmapEdit.error)}</p>
        <div class="prompt-tools"><button class="button primary" type="submit">Save changes</button>
          <button class="text-button" type="button" data-action="cancel-goal-edit" data-id="${id}">Cancel</button></div>
        </form>` : `
        ${lead ? `<div class="roadmap-prose">${lead}</div>` : ""}
        ${contents.length ? `<nav class="roadmap-contents" aria-label="Roadmap contents"><h3>Contents</h3>
          <ul><li><a href="${href}/prompt">Prompt</a></li>${contents.join("")}</ul></nav>` : ""}
        ${body || !lead ? `<div class="roadmap-prose">${body || '<p class="draft-empty">No roadmap yet.</p>'}</div>` : ""}`}
      </section>
    </article>`;
  }

  function ticketPrompt(goal, edit, id, editingRoadmap, readOnly) {
    const source = sourceURL(goal.source?.url);
    return `<div class="prompt-body">
      <div class="draft-heading"><h2 id="prompt-${id}" tabindex="-1">Prompt</h2>
        ${edit || editingRoadmap || readOnly || !editable(goal) ? "" : `<button type="button" class="text-button" data-action="edit-goal" data-id="${id}" data-edit-field="description">Edit prompt</button>`}
      </div>
      ${edit ? `<form class="goal-edit-form" id="edit-ticket-${id}" data-goal="${id}">
      <label>Title <input name="title" maxlength="160" value="${escape(edit.title)}" required></label>
      <label>Prompt <textarea name="description" maxlength="2500" rows="3" required>${escape(edit.description)}</textarea></label>
      <label>What would count as an answer? <textarea name="evidence" maxlength="2500" rows="2" ${goal.queued && !goal.approval_required ? "required" : ""}>${escape(edit.evidence)}</textarea></label>
      <p class="form-note" role="status">${escape(edit.error)}</p>
      <div class="prompt-tools"><button class="button primary" type="submit">Save changes</button>
        <button class="text-button" type="button" data-action="cancel-goal-edit" data-id="${id}">Cancel</button></div>
    </form>` : `
      ${goal.description ? `<p>${escape(goal.description)}</p>` : '<p class="draft-empty">No prompt yet.</p>'}
      ${goal.evidence ? `<p><strong>What would count as an answer?</strong> ${escape(goal.evidence)}</p>` : ""}
      ${source ? `<p><a href="${escape(source)}">${escape(goal.source.label || "Source")} ↗</a></p>` : ""}`}
    </div>`;
  }

  function commentAuthor(direction) {
    if (direction.author_login) return githubProfile(direction.author_login, { chip: true });
    if (direction.arena_authored) {
      return '<span class="arena-profile site-tag" title="Illustrative Arena contributor"><svg width="16" height="16" fill="currentColor" aria-hidden="true"><use href="#site-mark-github"/></svg>arena-demo</span>';
    }
    return "Guest";
  }

  function discussion(goal, { inline = false, draft, editingDirection, readOnly } = {}) {
    const id = escape(goal.id);
    const commentRevision = draft?.revision ?? goal.revision;
    const heading = inline ? "h4" : "h2";
    return `<div class="goal-details" id="details-${id}">
      <section class="directions" aria-labelledby="discussion-${id}">
        <header class="discussion-heading">
          <${heading} id="discussion-${id}" tabindex="-1">Discussion</${heading}>
          ${inline ? `<a href="#roadmap/${encodeURIComponent(goal.id)}">View Prompt and Roadmap <span aria-hidden="true">→</span></a>` : ""}
        </header>
        <p class="discussion-notice" role="status" hidden></p>
        <ul class="direction-list">
          ${goal.directions.map((direction) => `<li class="direction-row">
            <div class="direction-comment" id="comment-${escape(direction.id)}">
            <div class="comment-byline">${commentAuthor(direction)}
              <span class="comment-time-reaction">
                ${direction.created_at ? `<time datetime="${escape(direction.created_at)}">${escape(formatDate(direction.created_at))}</time>` : ""}
                <button type="button" class="text-button comment-like" id="like-${escape(direction.id)}"${readOnly ? " disabled" : ""} data-action="vote" data-kind="direction" data-id="${escape(direction.id)}" data-vote-value="1" aria-pressed="${direction.liked}" aria-label="${readOnly ? "Comment" : direction.liked ? "Remove like from comment" : "Like comment"}, ${direction.likes} ${direction.likes === 1 ? "like" : "likes"}" title="${readOnly ? "Likes" : direction.liked ? "Remove like" : "Like comment"}"><svg width="16" height="16" aria-hidden="true"><use href="#site-thumbsup"/></svg> ${direction.likes}</button>
              </span>
              ${direction.edited_at ? '<span>Edited</span>' : ""}
              <a class="comment-permalink" href="#question/${encodeURIComponent(goal.id)}/comment/${encodeURIComponent(direction.id)}" aria-label="Permalink to comment">Link</a></div>
            ${editingDirection?.id === direction.id ? `<form class="direction-form" data-goal="${id}" data-direction="${escape(direction.id)}">
              <textarea name="text" rows="3" maxlength="1000" required aria-label="Edit comment">${escape(editingDirection.text)}</textarea>
              <button class="button" type="submit">Save</button><button class="text-button" type="button" data-action="cancel-comment-edit" data-id="${escape(direction.id)}">Cancel</button></form>` : `
              <p class="direction-text">${escape(direction.text)}</p>
              ${direction.can_edit || direction.can_delete ? `<div class="comment-actions">
              ${direction.can_edit ? `<button class="text-button" type="button" data-action="edit-direction" data-id="${escape(direction.id)}" data-goal="${id}">Edit</button>` : ""}
              ${direction.can_delete ? `<button class="text-button direction-delete" type="button" data-action="delete-direction"
                data-id="${escape(direction.id)}" data-goal="${id}" aria-label="Delete comment">Delete</button>` : ""}</div>` : ""}`}
            </div>
          </li>`).join("")}
        </ul>
        <form class="direction-form direction-compose" data-goal="${id}" data-revision="${commentRevision}">
          <textarea name="text" rows="2" maxlength="1000" required aria-label="Add a comment" placeholder="Add a comment…"${readOnly ? " disabled" : ""}>${escape(draft?.text)}</textarea>
          ${readOnly ? '<p class="discussion-read-only">Discussion is read-only in this preview.</p>' : ""}
          <button class="button button--blue-dark" type="submit"${readOnly ? " disabled" : ""}>Comment</button>
        </form>
      </section>
    </div>`;
  }

  const historyFields = [
    ["title", "Title"], ["description", "Prompt"], ["evidence", "Answer criteria"],
    ["roadmap", "Roadmap"], ["category", "Category"], ["source", "Source"], ["queued", "Queue state"]
  ];

  function revisionValue(revision, field) {
    if (field === "source") return [revision.source?.label, revision.source?.url].filter(Boolean).join("\n");
    if (field === "queued") return revision.queued ? "Queued" : "Draft";
    return revision[field] || "";
  }

  function changedFields(older, newer) {
    return historyFields.filter(([key]) => revisionValue(older, key) !== revisionValue(newer, key));
  }

  function revisionDiff(older, newer) {
    const fields = changedFields(older, newer);
    if (!fields.length) return "<p>These versions have identical content.</p>";
    return `<dl class="revision-fields">${fields.map(([key, label]) => {
      const lines = (row) => {
        const value = revisionValue(row, key);
        return value ? value.split(/\r?\n/) : [];
      };
      const before = lines(older);
      const after = lines(newer);
      let start = 0;
      let end = 0;
      while (start < Math.min(before.length, after.length) && before[start] === after[start]) start++;
      while (end < Math.min(before.length, after.length) - start && before.at(-1 - end) === after.at(-1 - end)) end++;
      const context = (lines, place) => lines.length ? `<details class="revision-context">
        <summary class="site-disclosure">${siteChevron()}${lines.length} unchanged ${lines.length === 1 ? "line" : "lines"} ${place}</summary>
        <p>${escape(lines.join("\n"))}</p></details>` : "";
      const removed = before.slice(start, before.length - end).join("\n");
      const added = after.slice(start, after.length - end).join("\n");
      return `<dt>${label}</dt><dd>
        ${context(before.slice(0, start), "before")}
        ${removed ? `<div class="revision-removed"><span>Removed</span><del>${escape(removed)}</del></div>` : ""}
        ${added ? `<div class="revision-added"><span>Added</span><ins>${escape(added)}</ins></div>` : ""}
        ${end ? context(before.slice(-end), "after") : ""}
      </dd>`;
    }).join("")}</dl>`;
  }

  function savedRevision(row) {
    return `<dl class="revision-fields">${historyFields.map(([key, label]) => {
      const value = revisionValue(row, key);
      return value ? `<dt>${label}</dt><dd>${escape(value)}</dd>` : "";
    }).join("")}</dl>`;
  }

  async function loadRevisionHistory(container, goalId, page, record) {
    try {
      const { revisions: saved } = await request(`api/goals/revisions?${new URLSearchParams({ id: goalId })}`);
      if (!container.isConnected) return;
      const revisions = [...saved].sort((a, b) => b.revision - a.revision);
      if (!revisions.length) {
        container.textContent = "No saved edits yet.";
        return;
      }
      const key = encodeURIComponent(goalId);
      const historyURL = `#history/${key}`;
      const versionURL = (n) => `#question/${key}/revision/${n}`;
      const diffURL = (from, to) => `${historyURL}/diff/${from}/${to}`;
      const byVersion = new Map(revisions.map((r) => [r.revision, r]));
      if (record?.kind === "revision" || page?.from) {
        const latest = byVersion.get(Number(record?.target ?? page?.to));
        const earlier = page?.from ? byVersion.get(page.from) : null;
        if (!latest || (page?.from && (!earlier || earlier.revision >= latest.revision))) {
          container.textContent = "This saved version or comparison is unavailable.";
          return;
        }
        const versionLink = (r) => `<a href="${versionURL(r.revision)}">Version ${r.revision}</a>`;
        container.innerHTML = earlier
          ? `<p class="history-caption">${versionLink(earlier)} → ${versionLink(latest)}</p>${revisionDiff(earlier, latest)}`
          : `<p class="history-caption">Version ${latest.revision}${latest.saved_at ? ` · ${escape(formatDate(latest.saved_at))}` : ""} ${latest.editor_login ? githubProfile(latest.editor_login, { chip: true }) : ""}${latest.approval ? `<span>Approved${approvedBy(latest.approval)}</span>` : ""}</p>${savedRevision(latest)}`;
        return;
      }
      const multiple = revisions.length > 1;
      const rows = revisions.map((row, index) => {
        const previous = revisions[index + 1];
        const fields = previous ? changedFields(previous, row).map(([, label]) => label) : [];
        const summary = previous ? fields.join(", ") || "Ticket saved" : row.revision === 1 ? "Ticket opened" : "Earliest saved version";
        const n = row.revision;
        return `<tr>${multiple ? `<td><label><input type="radio" name="older" value="${n}" aria-label="Use version ${n} as earlier version" ${index === 1 ? "checked" : ""}></label></td>
          <td><label><input type="radio" name="newer" value="${n}" aria-label="Use version ${n} as later version" ${index === 0 ? "checked" : ""}></label></td>` : ""}
          <td><div class="history-entry"><a href="${versionURL(n)}" aria-label="Open version ${n}${row.saved_at ? ` from ${escape(formatDate(row.saved_at))}` : ""}">${row.saved_at ? `<time datetime="${escape(row.saved_at)}">${escape(formatDate(row.saved_at))}</time>` : `Version ${n}`}</a>
          ${index === 0 ? "<small>current</small>" : ""}${row.editor_login ? githubProfile(row.editor_login, { chip: true }) : ""}</div>
          <div class="history-entry">${escape(summary)}${row.approval ? `<small>Approved${approvedBy(row.approval)}</small>` : ""}${previous ? `<a href="${diffURL(previous.revision, n)}">Compare with previous</a>` : ""}</div></td></tr>`;
      }).join("");
      container.innerHTML = `<form class="history-compare"><table class="ticket-history"><thead><tr>${multiple ? '<th scope="col">From</th><th scope="col">To</th>' : ""}
        <th scope="col">Saved edit</th></tr></thead><tbody>${rows}</tbody></table>
        ${multiple ? '<button class="button button--blue-dark" type="submit">Compare selected versions</button>' : ""}</form>`;
      if (!multiple) return;
      const form = container.querySelector("form");
      const constrainRange = () => {
        const from = Number(form.elements.older.value);
        const to = Number(form.elements.newer.value);
        for (const radio of form.querySelectorAll("input")) {
          radio.disabled = radio.name === "older" ? Number(radio.value) >= to : Number(radio.value) <= from;
        }
      };
      form.addEventListener("change", constrainRange);
      constrainRange();
      form.addEventListener("submit", (event) => {
        event.preventDefault();
        location.hash = diffURL(form.elements.older.value, form.elements.newer.value);
      });
    } catch {
      if (!container.isConnected) return;
      container.innerHTML = 'History could not load. <button type="button" class="text-button">Try again</button>';
      container.querySelector("button").addEventListener("click", () => {
        container.textContent = "Loading history…";
        loadRevisionHistory(container, goalId, page, record);
      });
    }
  }

  function render({ goal, issue, view, goalFeedState, readOnly, edit, page, record, details, metadata }) {
    const history = view === "history" && !issue;
    const roadmap = view === "roadmap" && !issue;
    const label = roadmap ? "Roadmap" : history ? "History" : "Discussion";
    root.setAttribute("aria-label", `Ticket ${label.toLowerCase()}`);
    root.setAttribute("aria-busy", String(goalFeedState === "loading"));
    const actions = ticketActions(goal, view, issue, page, record);
    if (!goal) {
      const notice = goalFeedState === "error"
        ? 'This ticket could not load. <button type="button" class="text-button" data-action="retry-goals">Try again</button>'
        : goalFeedState === "loading" ? "Loading ticket…" : "This ticket is unavailable.";
      document.title = `${label} · Physlib Arena`;
      root.innerHTML = `${actions}<p role="status">${notice}</p>`;
      return;
    }
    const id = escape(goal.id);
    document.title = `${goal.title} · ${label} · Physlib Arena`;
    const historyHeading = page?.from ? `Compare versions ${page.from} and ${page.to}` :
      record?.kind === "revision" ? `Version ${escape(record.target)}` : "Edit history";
    const article = roadmap ? roadmapArticle(goal, edit, id, readOnly) : `
      <article class="ticket-page" id="goal-${id}" data-ticket-id="${id}" aria-labelledby="ticket-title-${id}">
        <header class="${issue ? "ticket-page-header" : "draft-heading"}">
          <h1 id="ticket-title-${id}" tabindex="-1">${escape(goal.title)}</h1>
          ${metadata}
        </header>
        ${history ? `<section aria-labelledby="history-title"><h2 id="history-title" tabindex="-1">${historyHeading}</h2>
          <div data-history-reader>Loading history…</div></section>` : details}
      </article>`;
    progressMarkup = ticketProgress(goal, { view, readOnly, edit });
    root.innerHTML = `${actions}<div class="ticket-layout${issue ? " ticket-layout-issue" : ""}">
      ${issue ? "" : ticketNavigation(goal, view, page)}
      <aside class="ticket-status" aria-label="Ticket status">${progressMarkup}</aside>${article}</div>`;
    if (history) loadRevisionHistory(root.querySelector("[data-history-reader]"), goal.id, page, record);
  }

  return { discussion, render, refreshProgress, scrollToRoadmap };
}
