import { fixtureSteps, roadmapInputs } from "./roadmap-editor.js?v=2";
import { createTicketDiscussion } from "./ticket-discussion.js?v=11";
import { previewRoadmaps } from "./preview-roadmaps.js?v=9";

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
  pipelineStatusLabels, goalPipelineStatus, goalTypeLabels, getRoadmapProgress, getTicketVolunteers, editable, openHistoryView, revisionBriefURL,
}) {
  const discussion = createTicketDiscussion({ escape, formatDate, commentAuthor: contributorChip });
  const editTextareas = ".ticket-edit-form textarea:not([hidden])";
  const needsTextareaSizing = typeof window !== "undefined" && !window.CSS?.supports("field-sizing", "content");
  let progressMarkup = "";
  let bylineMarkup = "";
  const reviewMarkup = new WeakMap();

  function fitTextarea(textarea) {
    if (!textarea.clientWidth) return;
    textarea.style.height = "0px";
    const borderHeight = textarea.offsetHeight - textarea.clientHeight;
    textarea.style.height = `${textarea.scrollHeight + borderHeight}px`;
  }

  function fitEditTextareas() {
    root.querySelectorAll(editTextareas).forEach(fitTextarea);
  }

  if (needsTextareaSizing) {
    root.addEventListener("input", ({ target }) => {
      if (target.matches(editTextareas)) fitTextarea(target);
    });
    if (typeof ResizeObserver === "function") {
      let observedWidth;
      new ResizeObserver(([{ contentRect }]) => {
        if (contentRect.width === observedWidth) return;
        observedWidth = contentRect.width;
        requestAnimationFrame(fitEditTextareas);
      }).observe(root);
    } else {
      window.addEventListener("resize", fitEditTextareas);
    }
    document.fonts?.ready.then(fitEditTextareas);
  }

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
      { title: "", body: `<h3 class="label-mono">Approach</h3><p>${escape(approach)}</p>` },
      ...tasks.map(({ title, depends, output }, index) => ({
        title: `${index + 1}. ${title}`, level: 1, step: true,
        body: `<p>${escape(output)}</p>${depends.length ? `<p class="roadmap-dependencies">Depends on ${depends.length === 1 ? "task" : "tasks"} ${depends.map((number) => `<a href="${href}/${number}">${number}</a>`).join(", ")}</p>` : ""}`
      })),
      { title: "Review criteria", level: 1, body: `<p>${escape(review)}</p>${url ? `<p><a href="${escape(url)}">${escape(source.title)} ↗</a></p>` : ""}` }
    ];
  }

  // An authored roadmap is drawn in the same shape as every other roadmap: a label per section, and under Steps
  // one titled block per step with its detail and a "Depends on" line. Both ways of writing a step are read:
  // "1. Title" with the detail on the lines below, and the older "1. **Title.** detail" on one line.
  function authoredRoadmap(text) {
    const parts = [{ title: "", level: 0, blocks: [] }];
    let lines = [];
    let fence = null;
    let inSteps = false;
    const inline = (line) => escape(line).replace(/`([^`\n]+)`/g, "<code>$1</code>")
      .replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>")
      .replace(/^(Output|Check)(:| )/, '<span class="roadmap-line-label">$1</span>$2');
    const flush = () => {
      if (fence) parts.at(-1).blocks.push(`<pre><code>${escape(lines.join("\n"))}</code></pre>`);
      else if (lines.length) {
        const bullets = lines.every((line) => /^\s*[-*] /.test(line));
        const dependencies = lines.filter((line) => /^\s*Depends on /i.test(line));
        const prose = lines.filter((line) => !dependencies.includes(line));
        if (bullets) parts.at(-1).blocks.push(`<ul>${lines.map((line) => `<li>${inline(line.replace(/^\s*[-*] /, ""))}</li>`).join("")}</ul>`);
        else if (prose.length) parts.at(-1).blocks.push(`<p>${prose.map((line) => inline(line.trim())).join(" ")}</p>`);
        for (const line of bullets ? [] : dependencies) parts.at(-1).blocks.push(`<p class="roadmap-dependencies">${escape(line.trim().replace(/\.$/, ""))}</p>`);
      }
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
      const step = inSteps && /^(\d{1,9})[.)][ \t]+(.+)$/.exec(line);
      if (heading) {
        flush();
        inSteps = heading[2].toLowerCase() === "steps";
        parts.push({ title: heading[2], level: heading[1].length, blocks: [] });
      } else if (step) {
        flush();
        const bold = /^\*\*(.+?)\*\*\s*(.*)$/.exec(step[2].trim());
        let [title, rest] = bold ? [bold[1], bold[2]] : [step[2].trim(), ""];
        const sentence = !bold && title.length > 80 && /^(.+?[.:])\s+(.+)$/.exec(title);
        if (sentence) [title, rest] = [sentence[1], sentence[2]];
        parts.push({ title: `${step[1]}. ${title.replace(/[.:]$/, "")}`, level: 1, step: true, blocks: [] });
        if (rest) lines.push(rest);
      } else if (!line.trim()) flush();
      else lines.push(line);
    }
    flush();
    return parts.map(({ title, level, step, blocks }) => ({ title, level, step, body: blocks.join("") }));
  }

  function approvedBy(approval) {
    const author = approval.approver_login ? ` by ${githubProfile(approval.approver_login)}` : "";
    const time = approval.approved_at ? ` · <time datetime="${escape(approval.approved_at)}">${escape(formatDate(approval.approved_at))}</time>` : "";
    return `${author}${time}`;
  }

  const signedOut = () => typeof document !== "undefined" && document.documentElement.hasAttribute("data-signed-out");

  function ticketProgress(goal) {
    const stage = goalPipelineStatus(goal);
    const { completed_steps: done, total_steps: total } = (stage === "in-progress" ? getRoadmapProgress?.(goal) : null) ?? {};
    const steps = Number.isInteger(done) && Number.isInteger(total) && total > 0 && done >= 0 && done <= total
      ? `${done}/${total} steps` : "";
    const stages = [...pipelineStatusLabels.keys()];
    const activeIndex = stages.indexOf(stage);
    return `<div class="ticket-progress" tabindex="-1">
      ${activeIndex < 0 ? "" : `<ol class="ticket-stages" aria-label="Ticket progress">${stages.map((key, index) =>
        `<li${index === activeIndex ? ' aria-current="step"' : index < activeIndex ? ' class="stage-passed"' : ""}>${escape(pipelineStatusLabels.get(key).short)}</li>`).join("")}</ol>`}
      ${steps ? `<div class="ticket-work"><span>${escape(steps)}</span></div>` : ""}
    </div>`;
  }

  function ticketReview(goal, { readOnly, edit }) {
    const stage = goalPipelineStatus(goal);
    const canReturn = !readOnly && !edit && stage === "draft" && goal.can_return_to_proposal;
    const id = escape(goal.id);
    // Signed out, a draft still shows its next step, greyed out, with the sign-in beside it.
    if (signedOut() && !readOnly && !edit && stage === "draft" && goal.approval_required) {
      const waiting = Boolean(goal.review_submitted_at);
      return `<div class="goal-brief-action" id="review-${id}" data-ticket-review tabindex="-1" role="group" aria-label="Ticket review">
        <button type="button" class="button button--blue-dark" disabled>${waiting ? "Approve and queue" : "Submit for review"}</button>
        <p class="sign-in-note"><button type="button" class="text-button" data-action="access">Sign in with GitHub</button> ${waiting ? "as a maintainer to approve this draft." : "as the proposer to submit this draft."}</p>
      </div>`;
    }
    if (!goal.approval_required && !canReturn) return "";
    const revision = escape(goal.revision);
    const approval = goal.approval?.revision === goal.revision ? goal.approval : null;
    const submitted = Boolean(goal.review_submitted_at);
    const ready = Boolean(goal.description?.trim() && goal.evidence?.trim());
    let action = "";
    let label = "";
    if (goal.approval_required && !readOnly && !edit && (stage === "draft" || stage === "queued")) {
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
      edit && (submitted || approval) ? "Saving changes restarts review." : "";
    if (!action && !note && !canReturn) return "";
    const intent = action === "submit-goal-review" ? "submit" : goal.queued ? "pause" : "approve";
    return `<div class="goal-brief-action" id="review-${id}" data-ticket-review tabindex="-1" role="group" aria-label="Ticket review">
      ${action ? `<button type="button" id="ticket-review-${id}-${revision}-${intent}" class="button${goal.queued || blocked ? "" : " button--blue-dark"}" data-action="${action}" data-id="${id}" data-revision="${revision}"${action === "toggle-goal-queue" ? ` data-queued="${!goal.queued}"` : ""}${blocked ? ` disabled aria-describedby="ticket-review-note-${id}"` : ""}>${label}</button>` : ""}
      ${canReturn ? `<button type="button" id="ticket-review-${id}-${revision}-return" class="button button--secondary" data-action="return-to-proposal" data-id="${id}" data-revision="${revision}">Return to Proposal</button>` : ""}
      ${note ? `<span id="ticket-review-note-${id}">${note}</span>` : ""}
    </div>`;
  }

  function refreshReview(goal, { readOnly }) {
    const slot = root.querySelector("[data-ticket-review-slot]");
    if (!slot) return;
    const markup = ticketReview(goal, { readOnly, edit: root.querySelector(".ticket-edit-form") });
    if (reviewMarkup.get(slot) === markup) return;
    const focused = slot.contains(document.activeElement) ? document.activeElement.id : "";
    slot.innerHTML = markup;
    reviewMarkup.set(slot, markup);
    if (focused) {
      const next = document.getElementById(focused);
      (next && !next.disabled ? next : slot.parentElement.querySelector("h2"))?.focus({ preventScroll: true });
    }
  }

  function refreshProgress(goal) {
    const byline = root.querySelector("[data-ticket-byline]");
    if (byline && !byline.contains(document.activeElement)) {
      const markup = ticketByline(goal);
      if (markup !== bylineMarkup) {
        byline.outerHTML = markup;
        bylineMarkup = markup;
      }
    }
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

  function ticketActions(goal, view, issue, page, record, historyBack, { readOnly, edit }) {
    const onHistoryList = view === "history" && !page?.from && !record;
    const hasRoadmap = goal && goalPipelineStatus(goal) !== "proposal";
    const goalKey = goal && encodeURIComponent(goal.id);
    const returnHash = goalKey ? (hasRoadmap ? `#roadmap/${goalKey}` : `#goal-${goalKey}`) : "#goals";
    const previousHash = historyBack ? new URL(historyBack, location.href).hash : "";
    const backLabel = previousHash.startsWith("#history/") ? "Back to history" :
      previousHash.startsWith("#question/") ? "Back to saved version" :
      previousHash.startsWith("#goal-") || !hasRoadmap ? "Back to ticket" : "Back to Prompt and Roadmap";
    const back = view === "history"
      ? `<a href="${escape(historyBack ?? returnHash)}" data-return-from-history><span aria-hidden="true">←</span> ${backLabel}</a>`
      : '<a href="#goals" data-back-to-goals><span aria-hidden="true">←</span> Back to Goals</a>';
    const history = goal && !issue && !onHistoryList
      ? `<a class="ticket-history-link" href="#history/${encodeURIComponent(goal.id)}">View History</a>` : "";
    const draftStage = goal && goalPipelineStatus(goal) === "draft";
    const editDraft = view !== "roadmap" || readOnly || edit ? ""
      : goal?.can_edit_draft ? `<button class="text-button" type="button" data-action="edit-ticket" data-id="${escape(goal.id)}">Edit</button>`
      : draftStage && signedOut() ? '<button class="text-button" type="button" data-action="access" title="Sign in with GitHub to edit this draft">Edit</button>' : "";
    return `<nav class="ticket-actions" aria-label="Ticket actions">${back}<span class="prompt-tools">${editDraft}${history}</span></nav>`;
  }

  function editControls(edit, id, readOnly) {
    return `<p class="form-note" role="status">${escape(edit.error) || (readOnly ? "You can edit a draft here. Publishing is unavailable while this Arena is read-only." : "")}</p>
      <div class="prompt-tools"><button class="button button--blue-dark" type="submit"${readOnly ? " disabled" : ""}>Save changes</button>
      <button class="text-button" type="button" data-action="cancel-goal-edit" data-id="${id}">Cancel</button></div>`;
  }

  function promptInputs(goal, edit) {
    return `${goal.can_edit_draft ? "" : `<label>Title <input name="title" maxlength="160" value="${escape(edit.title)}" required></label>`}
      <label>Prompt <textarea name="description" maxlength="600" rows="3" required>${escape(edit.description)}</textarea></label>
      <label>What would count as an answer? <textarea name="evidence" maxlength="2500" rows="2" ${goal.queued && !goal.approval_required ? "required" : ""}>${escape(edit.evidence)}</textarea></label>`;
  }

  function roadmapContent(goal, id) {
    if (!goal.roadmap?.trim()) return '<p class="draft-empty">No roadmap yet.</p>';
    const parts = seededRoadmap(goal) ?? authoredRoadmap(goal.roadmap);
    const sections = parts.filter((part) => part.title);
    const hasLeadHeading = sections[0]?.level === 1 && sections.length > 1 &&
      sections.slice(1).every((section) => section.level > 1);
    const minimumLevel = sections.reduce((level, section) => hasLeadHeading && section.level === 1
      ? level : Math.min(level, section.level), Infinity);
    let number = 0;
    let stepsLabelled = sections.some((section) => !section.step && section.title.toLowerCase() === "steps");
    return parts.map(({ title, level, step, body: text }) => {
      if (!title) return text;
      const heading = step ? "h4" : `h${3 + Math.max(0, level - minimumLevel)}`;
      const group = step && !stepsLabelled ? '<h3 class="label-mono">Steps</h3>' : "";
      stepsLabelled ||= step;
      const label = heading === "h3" ? ' class="label-mono"' : "";
      return `${group}<section><${heading}${label} id="roadmap-${id}-part-${++number}" tabindex="-1">${escape(title)}</${heading}>${text}</section>`;
    }).join("");
  }

  function roadmapArticle(goal, edit, id, readOnly, details, actions, byline) {
    return `<article class="goal-roadmap ticket-page" id="roadmap-${id}" aria-labelledby="roadmap-title-${id}" data-ticket-id="${id}" data-roadmap-document>
      ${actions}
      <header class="draft-heading ticket-heading"><h1 id="roadmap-title-${id}" tabindex="-1">${escape(goal.title)}</h1>${byline}</header>
      ${edit ? `<form class="goal-edit-form ticket-edit-form" id="edit-ticket-${id}" data-goal="${id}">
        <fieldset class="ticket-edit-section"><legend id="prompt-${id}" tabindex="-1">Prompt</legend>${promptInputs(goal, edit)}</fieldset>
        <fieldset class="ticket-edit-section"><legend id="steps-${id}" tabindex="-1">Roadmap</legend>
          ${roadmapInputs(edit.roadmapEditor, edit.roadmap, escape)}
        </fieldset>
        ${editControls(edit, id, readOnly)}
      </form>` : `
      <section class="reader-prompt" aria-labelledby="prompt-${id}">
        ${ticketPrompt(goal, id)}
      </section>
      <section class="reader-roadmap" aria-labelledby="steps-${id}">
        <header class="draft-heading"><h2 id="steps-${id}" tabindex="-1">Roadmap</h2></header>
        <div class="roadmap-prose">${roadmapContent(goal, id)}</div>
      </section>
      `}
      <section class="ticket-results" aria-labelledby="status-${id}">
        <div class="result-status-heading">
          <div class="result-status-state"><h2 id="status-${id}" tabindex="-1">Status</h2><div data-status-context></div></div>
          <div data-status-actions></div>
        </div>
        <div data-ticket-review-slot></div>
        <div data-result-submissions></div>
      </section>
      ${details}
    </article>`;
  }

  function ticketPrompt(goal, id) {
    const source = sourceURL(goal.source?.url);
    return `<div class="prompt-body">
      <div class="draft-heading"><h2 id="prompt-${id}" tabindex="-1">Prompt</h2></div>
      ${goal.description ? `<p>${escape(goal.description)}</p>` : '<p class="draft-empty">No prompt yet.</p>'}
      ${goal.evidence ? `<p><strong>What would count as an answer?</strong> ${escape(goal.evidence)}</p>` : ""}
      ${source ? `<p><a href="${escape(source)}">${escape(goal.source.label || "Source")} ↗</a></p>` : ""}
    </div>`;
  }

  function contributorChip(record) {
    if (record.author_login) return githubProfile(record.author_login, { chip: true });
    if (record.sample_author) {
      return `<span class="arena-profile site-tag">${sampleAvatar(record.sample_author)}${escape(record.sample_author)}</span>`;
    }
    return "Guest";
  }

  function revisionAuthor(row) {
    const author = row.editor_login ? `<a href="https://github.com/${encodeURIComponent(row.editor_login)}">${escape(row.editor_login)}</a>`
      : escape(row.sample_editor || "Guest");
    return `<span class="history-author">${row.revision === 1 ? "Opened by" : "Edited by"} ${author}</span>`;
  }

  function ticketByline(goal) {
    const opener = goal.author_login || goal.sample_author;
    const openerKey = opener?.toLowerCase();
    const contributors = new Map();
    const include = (name, sample = false) => {
      const key = name?.toLowerCase();
      if (!key || key === openerKey || (sample && contributors.has(key))) return;
      contributors.set(key, { name, sample });
    };
    for (const comment of goal.directions ?? []) {
      if (!comment.deleted) include(comment.author_login || comment.sample_author, !comment.author_login);
    }
    for (const login of goal.upvoters ?? []) include(login);
    for (const volunteer of getTicketVolunteers?.(goal) ?? []) {
      include(volunteer.author_login || volunteer.sample_author, !volunteer.author_login);
    }

    const avatars = Array.from(contributors.values(), ({ name, sample }) => sample
      ? `<span title="${escape(name)}">${sampleAvatar(name, true)}</span>`
      : githubProfile(name, { avatarOnly: true })).join("");
    return `<div class="ticket-byline" data-ticket-byline${opener || avatars ? "" : " hidden"}>
      ${opener ? `<p class="ticket-opener">Opened by ${contributorChip(goal)}</p>` : ""}
      ${avatars ? `<div class="ticket-input"><span>Input from</span><div class="upvote-avatars">${avatars}</div></div>` : ""}
    </div>`;
  }

  const historyFields = [
    ["title", "Title"], ["description", "Prompt"], ["evidence", "Answer criteria"],
    ["roadmap", "Roadmap"], ["goal_type", "Goal type"], ["category", "Subfield"], ["source", "Source"], ["queued", "Queue state"]
  ];

  function revisionValue(revision, field) {
    if (field === "source") return [revision.source?.label, revision.source?.url].filter(Boolean).join("\n");
    if (field === "queued") return revision.queued ? "Queued" : "Draft";
    if (field === "goal_type") return goalTypeLabels?.get(revision.goal_type)?.full ?? revision.goal_type ?? "";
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

  function renderRevisionHistory(container, goalId, revisions, selection, inline, previous = []) {
    const key = encodeURIComponent(goalId);
    const historyURL = `#history/${key}`;
    const versionURL = (n) => `#question/${key}/revision/${n}`;
    const diffURL = (from, to) => `${historyURL}/diff/${from}/${to}`;
    const versionLink = (row) => `<a class="history-version-link" href="${versionURL(row.revision)}" data-history-version="${row.revision}">Version ${row.revision}</a>`;
    const versionDate = (row) => row.saved_at ? `<time datetime="${escape(row.saved_at)}">${escape(formatDate(row.saved_at))}</time>` : "";
    const show = (next, earlierViews = [...previous, selection]) => {
      renderRevisionHistory(container, goalId, revisions, next, inline, earlierViews);
      container.querySelector("[data-inline-history-heading]")?.focus({ preventScroll: true });
    };
    let title = "Edit history";
    let content;
    const { from, to, revision } = selection;
    if (!revisions.length) {
      content = "<p>No saved edits yet.</p>";
    } else if (revision || from) {
      const latest = revisions.find(row => row.revision === (revision || to));
      const earlier = from ? revisions.find(row => row.revision === from) : null;
      if (!latest || (from && (!earlier || earlier.revision >= latest.revision))) {
        content = "<p>This saved version or comparison is unavailable.</p>";
      } else if (earlier) {
        title = `Compare versions ${earlier.revision} and ${latest.revision}`;
        content = `<p class="history-caption">${versionLink(earlier)} → ${versionLink(latest)}</p>${revisionDiff(earlier, latest)}`;
      } else {
        title = `Version ${latest.revision}`;
        content = `<p class="history-caption">${versionDate(latest)}${revisionAuthor(latest)}${latest.approval ? `<span>Approved${approvedBy(latest.approval)}</span>` : ""}</p>${savedRevision(latest)}`;
      }
    } else {
      const multiple = revisions.length > 1;
      const rows = revisions.map((row, index) => {
        const previous = revisions[index + 1];
        const fields = previous ? changedFields(previous, row).map(([, label]) => label) : [];
        const summary = previous ? fields.join(", ") : "";
        const n = row.revision;
        return `<tr>${multiple ? `<td class="history-radio"><input type="radio" name="older" value="${n}" aria-label="Use version ${n} as earlier version"${index === 1 ? " checked" : ""}></td>
          <td class="history-radio"><input type="radio" name="newer" value="${n}" aria-label="Use version ${n} as later version"${index === 0 ? " checked" : ""}></td>` : ""}
          <td><div class="history-entry">${versionLink(row)}${versionDate(row)}</div>
          <div class="history-entry history-summary">${revisionAuthor(row)}${index === 0 ? '<span class="history-current">Current</span>' : ""}${summary ? `<span>${escape(summary)}</span>` : ""}${row.approval ? `<span>Approved${approvedBy(row.approval)}</span>` : ""}</div></td></tr>`;
      }).join("");
      const headers = multiple ? '<thead><tr><th scope="col" class="history-radio">From</th><th scope="col" class="history-radio">To</th><th scope="col"><span class="sr-only">Saved version</span></th></tr></thead>' : "";
      const table = `<table class="ticket-history" aria-label="Saved versions">${headers}<tbody>${rows}</tbody></table>`;
      content = multiple ? `<form class="history-compare">${table}<button class="button button--blue-dark" type="submit">Compare selected versions</button></form>` : table;
    }

    const heading = inline ? `<h4 tabindex="-1" data-inline-history-heading>${title}</h4>${revision || from ? `<p><a href="${historyURL}" data-history-back><span aria-hidden="true">←</span> Back to history</a></p>` : ""}` : "";
    container.innerHTML = heading + content;
    if (inline) {
      for (const link of container.querySelectorAll("[data-history-version], [data-history-back]")) {
        link.addEventListener("click", (event) => {
          if (event.metaKey || event.ctrlKey || event.altKey || event.shiftKey) return;
          event.preventDefault();
          if (link.hasAttribute("data-history-back")) show(previous.at(-1) ?? {}, previous.slice(0, -1));
          else show({ revision: Number(link.dataset.historyVersion) });
        });
      }
    }
    const form = container.querySelector(".history-compare");
    if (!form) return;
    const constrainRange = () => {
      const from = Number(form.elements.older.value);
      const to = Number(form.elements.newer.value);
      for (const radio of form.querySelectorAll("input[type=radio]")) {
        radio.disabled = radio.name === "older" ? Number(radio.value) >= to : Number(radio.value) <= from;
      }
    };
    form.addEventListener("change", constrainRange);
    constrainRange();
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      const from = Number(form.elements.older.value);
      const to = Number(form.elements.newer.value);
      if (!(from && to && from < to)) return;
      if (inline) show({ from, to });
      else openHistoryView(diffURL(from, to));
    });
  }

  async function loadRevisionHistory(container, goalId, selection = {}, inline = false) {
    try {
      const { revisions: saved } = await request(`api/goals/revisions?${new URLSearchParams({ id: goalId })}`);
      if (!container.isConnected) return;
      const revisions = [...saved].sort((a, b) => b.revision - a.revision);
      renderRevisionHistory(container, goalId, revisions, selection, inline);
    } catch {
      if (!container.isConnected) return;
      container.innerHTML = 'History could not load. <button type="button" class="text-button">Try again</button>';
      container.querySelector("button").addEventListener("click", () => {
        container.textContent = "Loading history…";
        loadRevisionHistory(container, goalId, selection, inline);
      });
    }
  }

  function renderInlineHistory(container, goalId) {
    container.textContent = "Loading history…";
    return loadRevisionHistory(container, goalId, {}, true);
  }

  function render({ goal, issue, view, goalFeedState, readOnly, edit, page, record, details, metadata, historyBack }) {
    const history = view === "history" && !issue;
    const roadmap = !issue && !history;
    const label = roadmap ? "Roadmap" : history ? "History" : "Discussion";
    root.setAttribute("aria-label", `Ticket ${label.toLowerCase()}`);
    root.setAttribute("aria-busy", String(goalFeedState === "loading"));
    const actions = ticketActions(goal, view, issue, page, record, historyBack, { readOnly, edit });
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
    bylineMarkup = issue || history ? "" : ticketByline(goal);
    const article = roadmap ? roadmapArticle(goal, edit, id, readOnly, details, actions, bylineMarkup) : `
      <article class="ticket-page" id="goal-${id}" data-ticket-id="${id}" aria-labelledby="ticket-title-${id}">
        ${actions}
        <header class="${issue ? "ticket-page-header" : "draft-heading ticket-heading"}">
          <h1 id="ticket-title-${id}" tabindex="-1">${escape(goal.title)}</h1>
          ${issue ? metadata : bylineMarkup}
        </header>
        ${history ? `<section aria-labelledby="history-title"><h2 id="history-title" tabindex="-1">${historyHeading}</h2>
          <div data-history-reader>Loading history…</div></section>` : details}
      </article>`;
    progressMarkup = history ? "" : ticketProgress(goal);
    root.innerHTML = `<div class="ticket-layout">
      ${!issue ? `<aside class="page-editorial-sidebar ticket-sidebar">${ticketNavigation(goal, view, page)}</aside>` : ""}
      ${history ? "" : `<aside class="ticket-status" aria-label="Ticket status">${progressMarkup}</aside>`}${article}</div>`;
    if (edit && needsTextareaSizing) fitEditTextareas();
    if (history) return loadRevisionHistory(root.querySelector("[data-history-reader]"), goal.id, {
      from: page?.from, to: page?.to, revision: record?.kind === "revision" ? Number(record.target) : undefined,
    });
  }

  return { discussion, render, refreshProgress, refreshReview, scrollToRoadmap, renderInlineHistory };
}
