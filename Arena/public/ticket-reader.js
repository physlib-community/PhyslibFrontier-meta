import { fixtureSteps, roadmapInputs } from "./roadmap-editor.js?v=2";
import { createTicketDiscussion } from "./ticket-discussion.js?v=3";
import { previewRoadmaps } from "./preview-roadmaps.js?v=6";

export function ticketTarget(hash = location.hash) {
  const diff = /^#history\/([^/]+)\/diff\/([1-9]\d*)\/([1-9]\d*)$/.exec(hash);
  const match = diff || /^#(roadmap|discussion|history)\/([^/]+)(?:\/(prompt|steps|discussion|status|results|[1-9]\d*))?$/.exec(hash);
  if (!match) return null;
  try {
    if (diff) return { kind: "history", goal: decodeURIComponent(diff[1]), from: Number(diff[2]), to: Number(diff[3]) };
    if (match[3] && match[1] !== "roadmap") return null;
    return { kind: match[1], goal: decodeURIComponent(match[2]), section: match[3] === "results" ? "status" : match[3] };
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
    const sectionId = ["prompt", "steps", "status", "discussion"].includes(section) ? `${section}-${goal}` : `roadmap-${goal}-part-${section}`;
    const target = section && document.getElementById(sectionId);
    const current = sectionLink(section);
    for (const link of root.querySelectorAll("[data-roadmap-section]")) {
      if (link.dataset.roadmapSection === current) link.setAttribute("aria-current", "location");
      else link.removeAttribute("aria-current");
    }
    (target || heading)?.focus({ preventScroll: true });
    (target || root).scrollIntoView();
  }

  function seededRoadmap(goal) {
    if (!Object.hasOwn(previewRoadmaps, goal.id)) return null;
    const { approach, tasks, review, source } = previewRoadmaps[goal.id];
    if (goal.roadmap !== fixtureSteps(tasks)) return null;
    const href = `#roadmap/${encodeURIComponent(goal.id)}`;
    const url = sourceURL(source.url);
    return [
      { title: "", body: `<h3>Approach</h3><p>${escape(approach)}</p>` },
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

  function ticketProgress(goal) {
    const stage = goalPipelineStatus(goal);
    const steps = roadmapStepCount(goal.roadmap);
    const stages = [...pipelineStatusLabels.keys()];
    const activeIndex = stages.indexOf(stage);
    return `<div class="ticket-progress" tabindex="-1">
      ${activeIndex < 0 ? "" : `<ol class="ticket-stages" aria-label="Ticket progress">${stages.filter(key => key !== "done").map((key, index) =>
        `<li${index === activeIndex ? ' aria-current="step"' : index < activeIndex ? ' class="stage-passed"' : ""}>${escape(pipelineStatusLabels.get(key).short)}</li>`).join("")}</ol>`}
      ${steps ? `<div class="ticket-work"><span>${escape(steps)}</span></div>` : ""}
    </div>`;
  }

  function ticketReview(goal, { readOnly, edit }) {
    if (!goal.approval_required) return "";
    const id = escape(goal.id);
    const revision = escape(goal.revision);
    const approval = goal.approval?.revision === goal.revision ? goal.approval : null;
    const submitted = Boolean(goal.review_submitted_at);
    const ready = Boolean(goal.description?.trim() && goal.evidence?.trim());
    const status = approval ? `Revision ${revision} approved${approvedBy(approval)}` :
      submitted ? `Revision ${revision} submitted for review` : "Draft";
    let action = "";
    let label = "";
    if (!readOnly && !edit) {
      if (goal.can_submit_for_review) {
        action = "submit-goal-review";
        label = "Submit for review";
      } else if (goal.can_approve || (goal.queued && goal.can_manage_queue)) {
        action = "toggle-goal-queue";
        label = goal.queued ? "Pause dispatch" : "Approve and queue";
      }
    }
    const blocked = action && !goal.queued && !ready;
    const note = blocked ? "Add a prompt and answer criteria first." :
      edit && (submitted || approval) ? "Saving edits returns this ticket to draft." : "";
    return `<section class="goal-brief-action" id="review-${id}" data-ticket-review tabindex="-1" aria-labelledby="ticket-review-${id}">
      <strong id="ticket-review-${id}">${status}</strong>
      ${action ? `<button type="button" class="button${goal.queued || blocked ? "" : " button--blue-dark"}" data-action="${action}" data-id="${id}" data-revision="${revision}"${action === "toggle-goal-queue" ? ` data-queued="${!goal.queued}"` : ""}${blocked ? ` disabled aria-describedby="ticket-review-note-${id}"` : ""}>${label}</button>` : ""}
      ${note ? `<span id="ticket-review-note-${id}">${note}</span>` : ""}
    </section>`;
  }

  function refreshProgress(goal) {
    const volunteer = root.querySelector(".reader-prompt [data-action=volunteer-agent]");
    if (volunteer) volunteer.hidden = !available(goal);
    const panel = root.querySelector(".ticket-progress");
    if (!panel || panel.contains(document.activeElement)) return;
    const markup = ticketProgress(goal);
    if (markup !== progressMarkup) {
      panel.outerHTML = markup;
      progressMarkup = markup;
    }
  }

  function ticketNavigation(goal, view, page) {
    const key = encodeURIComponent(goal.id);
    const section = view === "ticket" ? "discussion" : sectionLink(page?.section);
    const link = (label, part) => `<li><a class="site-nav-link site-sidebar-link" href="#roadmap/${key}/${part}" data-roadmap-section="${part}"${view !== "history" && section === part ? ' aria-current="location"' : ""}>${label}</a></li>`;
    return `<nav aria-label="Ticket sections"><p class="site-nav-heading">On this page</p><ul>${link("Prompt", "prompt")}${link("Roadmap", "steps")}${link("Status", "status")}${link("Discussion", "discussion")}</ul></nav>`;
  }

  function ticketActions(goal, view, issue, page, record, { readOnly, signInToEdit, edit }) {
    const onHistoryList = view === "history" && !page?.from && !record;
    const back = view === "history" && goal
      ? `<a href="#roadmap/${encodeURIComponent(goal.id)}"><span aria-hidden="true">←</span> Prompt and Roadmap</a>`
      : '<a href="#goals" data-back-to-goals><span aria-hidden="true">←</span> Back to Goals</a>';
    const history = goal && !issue && !onHistoryList
      ? `<a class="ticket-history-link" href="#history/${encodeURIComponent(goal.id)}">View History</a>` : "";
    let editAction = "";
    if (goal && !issue && view !== "history" && !edit) {
      const reason = !readOnly && !signInToEdit && !editable(goal) ? "You do not have permission to edit this ticket." : "";
      const label = reason || (signInToEdit ? "Sign in to edit the current ticket" : "Edit the current ticket");
      editAction = `<button type="button" class="ticket-edit-link" data-action="edit-ticket" data-edit-field="ticket" data-id="${escape(goal.id)}" title="${label}"${reason ? " disabled" : ""}>Edit</button>`;
    }
    return `<nav class="ticket-actions" aria-label="Ticket actions">${back}<span class="prompt-tools">${editAction}${history}</span></nav>`;
  }

  function editControls(edit, id, readOnly) {
    return `<p class="form-note" role="status">${escape(edit.error) || (readOnly ? "You can edit a draft here. Publishing is unavailable while this Arena is read-only." : "")}</p>
      <div class="prompt-tools"><button class="button button--blue-dark" type="submit"${readOnly ? " disabled" : ""}>Save changes</button>
      <button class="text-button" type="button" data-action="cancel-goal-edit" data-id="${id}">Cancel</button></div>`;
  }

  function promptInputs(goal, edit) {
    return `<label>Title <input name="title" maxlength="160" value="${escape(edit.title)}" required></label>
      <label>Prompt <textarea name="description" maxlength="2500" rows="3" required>${escape(edit.description)}</textarea></label>
      <label>What would count as an answer? <textarea name="evidence" maxlength="2500" rows="2" ${goal.queued && !goal.approval_required ? "required" : ""}>${escape(edit.evidence)}</textarea></label>`;
  }

  function roadmapArticle(goal, edit, id, readOnly, details, actions) {
    const promptEdit = edit && edit.field !== "roadmap" ? edit : null;
    const roadmapEdit = edit?.field === "roadmap" ? edit : null;
    const parts = roadmapEdit || !goal.roadmap?.trim() ? [] : seededRoadmap(goal) ?? authoredRoadmap(goal.roadmap);
    const sections = parts.filter((part) => part.title);
    const hasLeadHeading = sections[0]?.level === 1 && sections.length > 1 &&
      sections.slice(1).every((section) => section.level > 1);
    const minimumLevel = sections.reduce((level, section) => hasLeadHeading && section.level === 1
      ? level : Math.min(level, section.level), Infinity);
    let number = 0;
    const rendered = parts.map(({ title, level, step, body: text }) => {
      if (!title) return text;
      const heading = step ? "h4" : `h${3 + Math.max(0, level - minimumLevel)}`;
      const group = step && !number ? "<h3>Steps</h3>" : "";
      return `${group}<section><${heading} id="roadmap-${id}-part-${++number}" tabindex="-1">${escape(title)}</${heading}>${text}</section>`;
    });
    return `<article class="goal-roadmap ticket-page" id="roadmap-${id}" aria-labelledby="roadmap-title-${id}" data-ticket-id="${id}" data-roadmap-document>
      ${actions}
      <header class="draft-heading ticket-heading"><h1 id="roadmap-title-${id}" tabindex="-1">${escape(goal.title)}</h1>${ticketOpener(goal)}</header>
      ${ticketReview(goal, { readOnly, edit })}
      ${edit?.field === "ticket" ? `<form class="goal-edit-form ticket-edit-form" id="edit-ticket-${id}" data-goal="${id}">
        <fieldset class="ticket-edit-section"><legend id="prompt-${id}" tabindex="-1">Prompt</legend>${promptInputs(goal, edit)}</fieldset>
        <fieldset class="ticket-edit-section"><legend id="steps-${id}" tabindex="-1">Roadmap</legend>${roadmapInputs(edit.roadmapEditor, edit.roadmap, escape)}</fieldset>
        ${editControls(edit, id, readOnly)}
      </form>` : `
      <section class="reader-prompt" aria-labelledby="prompt-${id}">
        ${ticketPrompt(goal, promptEdit, id, Boolean(roadmapEdit), readOnly)}
      </section>
      <section class="reader-roadmap" aria-labelledby="steps-${id}">
        <header class="draft-heading"><h2 id="steps-${id}" tabindex="-1">Roadmap</h2>
          ${edit || readOnly || !editable(goal) ? "" : `<button type="button" class="text-button" data-action="edit-goal" data-id="${id}" data-edit-field="roadmap">${goal.roadmap?.trim() ? "Edit roadmap" : "Draft roadmap"}</button>`}
        </header>
      ${roadmapEdit ? `<form class="goal-edit-form" data-goal="${id}">
        ${roadmapInputs(roadmapEdit.roadmapEditor, roadmapEdit.roadmap, escape)}
        ${editControls(roadmapEdit, id, readOnly)}
        </form>` : `
        <div class="roadmap-prose">${rendered.join("") || '<p class="draft-empty">No roadmap yet.</p>'}</div>`}
      </section>
      `}
      <section class="ticket-results" aria-labelledby="status-${id}"><h2 id="status-${id}" tabindex="-1">Status</h2><div data-result-submissions></div></section>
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
      ${promptInputs(goal, edit)}
      ${editControls(edit, id, readOnly)}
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
        return `<tr><td><div class="history-entry"><a href="${versionURL(n)}" aria-label="Open version ${n}${row.saved_at ? ` from ${escape(formatDate(row.saved_at))}` : ""}">Version ${n}${row.saved_at ? ` · <time datetime="${escape(row.saved_at)}">${escape(formatDate(row.saved_at))}</time>` : ""}</a>
          ${revisionEditor(row)}${index === 0 ? "<small>current</small>" : ""}</div>
          <div class="history-entry">${escape(summary)}${row.approval ? `<small>Approved${approvedBy(row.approval)}</small>` : ""}${previous ? `<a href="${diffURL(previous.revision, n)}">Compare with previous</a>` : ""}</div></td></tr>`;
      }).join("");
      const options = (selected) => revisions.map(({ revision }) =>
        `<option value="${revision}"${selected === revision ? " selected" : ""}>Version ${revision}</option>`
      ).join("");
      container.innerHTML = `<table class="ticket-history"><thead><tr><th scope="col">Saved edit</th></tr></thead><tbody>${rows}</tbody></table>
        ${multiple ? `<form class="history-compare">
          <label>From <select name="older">${options(revisions[1].revision)}</select></label>
          <label>To <select name="newer">${options(revisions[0].revision)}</select></label>
          <button class="button button--blue-dark" type="submit">Compare selected versions</button></form>` : ""}`;
      if (!multiple) return;
      const form = container.querySelector("form");
      const constrainRange = () => {
        const { older, newer } = form.elements;
        for (const option of older.options) option.disabled = Number(option.value) >= Number(newer.value);
        for (const option of newer.options) option.disabled = Number(option.value) <= Number(older.value);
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
    progressMarkup = history ? "" : ticketProgress(goal);
    root.innerHTML = `<div class="ticket-layout">
      ${!issue ? `<aside class="page-editorial-sidebar ticket-sidebar">${ticketNavigation(goal, view, page)}</aside>` : ""}
      ${history ? "" : `<aside class="ticket-status" aria-label="Ticket status">${progressMarkup}</aside>`}${article}</div>`;
    if (history) loadRevisionHistory(root.querySelector("[data-history-reader]"), goal.id, page, record);
  }

  return { discussion, render, refreshProgress, scrollToRoadmap };
}
