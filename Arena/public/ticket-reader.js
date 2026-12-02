import { createTicketDiscussion } from "./ticket-discussion.js?v=3";
import { previewRoadmaps } from "./preview-roadmaps.js?v=4";

export function ticketTarget(hash = location.hash) {
  const diff = /^#history\/([^/]+)\/diff\/([1-9]\d*)\/([1-9]\d*)$/.exec(hash);
  const match = diff || /^#(roadmap|discussion|history)\/([^/]+)(?:\/(prompt|steps|discussion|results|[1-9]\d*))?$/.exec(hash);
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
  escape, sourceURL, formatDate, githubProfile, sampleAvatar, siteChevron, request,
  pipelineStatusLabels, goalPipelineStatus, available, editable,
}) {
  const discussion = createTicketDiscussion({ escape, formatDate, commentAuthor: contributorChip });
  let progressMarkup = "";

  function sectionLink(section = "prompt") {
    return /^\d+$/.test(section) ? "steps" : section;
  }

  function scrollToRoadmap({ goal, section }) {
    const heading = root.querySelector("h1");
    const sectionId = ["prompt", "steps", "results", "discussion"].includes(section) ? `${section}-${goal}` : `roadmap-${goal}-part-${section}`;
    const target = section && document.getElementById(sectionId);
    const current = section === "results" && !target ? "prompt" : sectionLink(section);
    for (const link of root.querySelectorAll("[data-roadmap-section]")) {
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
      { title: "", body: `<h3>Approach</h3><p>${escape(approach)}</p><p><strong>Alternative approach</strong> ${escape(alternative)}</p>` },
      ...tasks.map(({ title, depends, output }, index) => ({
        title: `${index + 1}. ${title}`, level: 1, step: true,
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

  function ticketProgress(goal, { readOnly, edit }) {
    const stage = goalPipelineStatus(goal);
    const steps = roadmapStepCount(goal.roadmap);
    const stages = [...pipelineStatusLabels.keys()];
    const activeIndex = stages.indexOf(stage);
    const currentApproval = goal.approval?.revision === goal.revision ? goal.approval : null;
    const approval = currentApproval
      ? `<span>Revision ${escape(currentApproval.revision)} approved${approvedBy(currentApproval)}</span>`
      : goal.approval_required ? `<span>Revision ${escape(goal.revision)} awaits maintainer approval.</span>` : "";
    const canApproveRevision = Boolean(goal.description && goal.evidence);
    const queueAction = !edit && goal.approval_required && !readOnly &&
      (goal.queued ? goal.can_manage_queue : goal.can_approve)
      ? `<button type="button" class="button ${goal.queued ? "" : "button--blue-dark"}" data-action="toggle-goal-queue" data-id="${escape(goal.id)}" data-revision="${escape(goal.revision)}"${goal.queued || canApproveRevision ? "" : " disabled"}>${goal.queued ? "Pause dispatch" : "Approve and queue"}</button>`
      : "";
    const note = goal.approval_required && (goal.can_edit || goal.can_approve)
      ? !canApproveRevision ? "<span>A prompt and answer criteria are required for approval.</span>" :
        goal.can_edit && currentApproval ? "<span>Saving edits returns this ticket to draft.</span>" : "" : "";
    return `<div class="ticket-progress" tabindex="-1">
      ${activeIndex < 0 ? "" : `<ol class="ticket-stages" aria-label="Ticket progress">${stages.map((key, index) =>
        `<li${index === activeIndex ? ' aria-current="step"' : index < activeIndex ? ' class="stage-passed"' : ""}>${escape(pipelineStatusLabels.get(key).short)}</li>`).join("")}</ol>`}
      ${steps || approval || queueAction || note ? `<div class="ticket-work">${steps ? `<span>${escape(steps)}</span>` : ""}
        ${approval}${queueAction}${note}</div>` : ""}
    </div>`;
  }

  function refreshProgress(goal, options) {
    const volunteer = root.querySelector(".reader-prompt [data-action=volunteer-agent]");
    if (volunteer) volunteer.hidden = !available(goal);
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
    const section = view === "ticket" ? "discussion" : sectionLink(page?.section);
    const link = (label, part) => `<li${part === "results" ? " hidden" : ""}><a class="site-nav-link site-sidebar-link" href="#roadmap/${key}/${part}" data-roadmap-section="${part}"${view !== "history" && section === part ? ' aria-current="location"' : ""}>${label}</a></li>`;
    return `<nav aria-label="Ticket sections"><p class="site-nav-heading">On this page</p><ul>${link("Prompt", "prompt")}${link("Roadmap", "steps")}${link("Submitted work", "results")}${link("Discussion", "discussion")}</ul></nav>`;
  }

  function ticketActions(goal, view, issue, page, record, { readOnly, signInToEdit, edit }) {
    const onHistoryList = view === "history" && !page?.from && !record;
    const back = view === "history" && goal
      ? `<a href="#roadmap/${encodeURIComponent(goal.id)}"><span aria-hidden="true">←</span> Prompt and Roadmap</a>`
      : '<a href="#goals" data-back-to-goals><span aria-hidden="true">←</span> Back to Goals</a>';
    const history = goal && !issue && !onHistoryList
      ? `<a class="ticket-history-link" href="#history/${encodeURIComponent(goal.id)}">View History</a>` : "";
    let editAction = "";
    if (goal && !issue && !edit) {
      const reason = readOnly ? "Editing is unavailable in this read-only Arena." :
        !signInToEdit && !editable(goal) ? "You do not have permission to edit this ticket." : "";
      const label = reason || (signInToEdit ? "Sign in to edit the current ticket" : "Edit the current ticket");
      editAction = `<button type="button" class="ticket-edit-link" data-action="edit-ticket" data-edit-field="ticket" data-id="${escape(goal.id)}" title="${label}"${reason ? " disabled" : ""}>Edit</button>`;
    }
    return `<nav class="ticket-actions" aria-label="Ticket actions">${back}<span class="prompt-tools">${editAction}${history}</span></nav>`;
  }

  function roadmapArticle(goal, edit, id, readOnly, details, actions) {
    const href = `#roadmap/${encodeURIComponent(goal.id)}`;
    const promptEdit = edit && edit.field !== "roadmap" ? edit : null;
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
    const rendered = parts.map(({ title, level, step, body: text }) => {
      if (!title) return text;
      const heading = step ? "h4" : `h${3 + Math.max(0, level - contentsLevel)}`;
      const group = step && !number ? "<h3>Steps</h3>" : "";
      return `${group}<section><${heading} id="roadmap-${id}-part-${++number}" tabindex="-1">${escape(title)}</${heading}>${text}</section>`;
    });
    let leadEnd = parts.length && !parts[0].title ? 1 : 0;
    if (hasLeadHeading) leadEnd += 1;
    const lead = rendered.slice(0, leadEnd).join("");
    const body = rendered.slice(leadEnd).join("");
    return `<article class="goal-roadmap ticket-page" id="roadmap-${id}" aria-labelledby="roadmap-title-${id}" data-ticket-id="${id}" data-roadmap-document>
      ${actions}
      <header class="draft-heading ticket-heading"><h1 id="roadmap-title-${id}" tabindex="-1">${escape(goal.title)}</h1>${ticketOpener(goal)}</header>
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
      <section class="ticket-results" aria-labelledby="results-${id}" data-result-submissions hidden></section>
      ${details}
    </article>`;
  }

  function ticketPrompt(goal, edit, id, editingRoadmap, readOnly) {
    const source = sourceURL(goal.source?.url);
    return `<div class="prompt-body">
      <div class="draft-heading"><h2 id="prompt-${id}" tabindex="-1">Prompt</h2>
        ${edit ? "" : `<div class="prompt-tools">
          ${goal.description ? `<button type="button" class="button button--blue-dark" data-action="volunteer-agent" data-id="${id}"${available(goal) ? "" : " hidden"}>Volunteer your agent</button>` : ""}
          ${editingRoadmap || readOnly || !editable(goal) ? "" : `<button type="button" class="text-button" data-action="edit-goal" data-id="${id}" data-edit-field="description">Edit prompt</button>`}
        </div>`}
      </div>
      ${edit ? `<form class="goal-edit-form" id="edit-ticket-${id}" data-goal="${id}">
      <label>Title <input name="title" maxlength="160" value="${escape(edit.title)}" required></label>
      <label>Prompt <textarea name="description" maxlength="2500" rows="3" required>${escape(edit.description)}</textarea></label>
      <label>What would count as an answer? <textarea name="evidence" maxlength="2500" rows="2" ${goal.queued && !goal.approval_required ? "required" : ""}>${escape(edit.evidence)}</textarea></label>
      ${edit.field === "ticket" ? `<label>Roadmap <textarea name="roadmap" maxlength="1000000" rows="14">${escape(edit.roadmap || "")}</textarea></label>` : ""}
      <p class="form-note" role="status">${escape(edit.error)}</p>
      <div class="prompt-tools"><button class="button primary" type="submit">Save changes</button>
        <button class="text-button" type="button" data-action="cancel-goal-edit" data-id="${id}">Cancel</button></div>
    </form>` : `
      ${goal.description ? `<p>${escape(goal.description)}</p>` : '<p class="draft-empty">No prompt yet.</p>'}
      ${goal.evidence ? `<p><strong>What would count as an answer?</strong> ${escape(goal.evidence)}</p>` : ""}
      ${source ? `<p><a href="${escape(source)}">${escape(goal.source.label || "Source")} ↗</a></p>` : ""}`}
    </div>`;
  }

  function contributorChip(record) {
    if (record.author_login) return githubProfile(record.author_login, { chip: true });
    if (record.sample_author) {
      return `<span class="arena-profile site-tag" title="Illustrative Arena contributor">${sampleAvatar(record.sample_author)}${escape(record.sample_author)}</span>`;
    }
    return "Guest";
  }

  function revisionEditor(row) {
    if (!row.editor_login && !row.sample_editor) return "";
    return contributorChip({author_login: row.editor_login, sample_author: row.sample_editor});
  }

  function ticketOpener(goal) {
    if (!goal.author_login && !goal.sample_author) return "";
    return `<p class="ticket-opener">Opened by ${contributorChip(goal)}</p>`;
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
          : `<p class="history-caption">Version ${latest.revision}${latest.saved_at ? ` · ${escape(formatDate(latest.saved_at))}` : ""} ${revisionEditor(latest)}${latest.approval ? `<span>Approved${approvedBy(latest.approval)}</span>` : ""}</p>${savedRevision(latest)}`;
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
          <td><div class="history-entry"><a href="${versionURL(n)}" aria-label="Open version ${n}${row.saved_at ? ` from ${escape(formatDate(row.saved_at))}` : ""}">Version ${n}${row.saved_at ? ` · <time datetime="${escape(row.saved_at)}">${escape(formatDate(row.saved_at))}</time>` : ""}</a>
          ${revisionEditor(row)}${index === 0 ? "<small>current</small>" : ""}</div>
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

  function render({ goal, issue, view, goalFeedState, readOnly, signInToEdit, edit, page, record, details, metadata }) {
    const history = view === "history" && !issue;
    const roadmap = !issue && !history;
    const label = roadmap ? "Roadmap" : history ? "History" : "Discussion";
    root.setAttribute("aria-label", `Ticket ${label.toLowerCase()}`);
    root.setAttribute("aria-busy", String(goalFeedState === "loading"));
    const actions = ticketActions(goal, view, issue, page, record, { readOnly, signInToEdit, edit });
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
    const article = roadmap ? roadmapArticle(goal, edit, id, readOnly, details, actions) : `
      <article class="ticket-page" id="goal-${id}" data-ticket-id="${id}" aria-labelledby="ticket-title-${id}">
        ${actions}
        <header class="${issue ? "ticket-page-header" : "draft-heading ticket-heading"}">
          <h1 id="ticket-title-${id}" tabindex="-1">${escape(goal.title)}</h1>
          ${issue ? metadata : history ? "" : ticketOpener(goal)}
        </header>
        ${history ? `<section aria-labelledby="history-title"><h2 id="history-title" tabindex="-1">${historyHeading}</h2>
          <div data-history-reader>Loading history…</div></section>` : details}
      </article>`;
    progressMarkup = history ? "" : ticketProgress(goal, { readOnly, edit });
    root.innerHTML = `<div class="ticket-layout">
      ${!issue ? `<aside class="page-editorial-sidebar ticket-sidebar">${ticketNavigation(goal, view, page)}</aside>` : ""}
      ${history ? "" : `<aside class="ticket-status" aria-label="Ticket status">${progressMarkup}</aside>`}${article}</div>`;
    if (history) loadRevisionHistory(root.querySelector("[data-history-reader]"), goal.id, page, record);
  }

  return { discussion, render, refreshProgress, scrollToRoadmap };
}
