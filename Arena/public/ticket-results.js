const decisions = {
  accept: "Result accepted",
  "request-changes": "Changes requested",
  reopen: "Result reopened",
};

const submissionStates = {
  accept: ["Complete", "success"],
  "request-changes": ["Changes requested", "warning"],
  reopen: ["Reopened", "warning"],
};

const evidenceIcons = {
  file: '<path d="M4 1.5h5L12 4.5v10H4zM9 1.5v3h3M6 8h4m-4 3h4"/>',
  pull: '<circle cx="4" cy="3" r="1.5"/><circle cx="4" cy="13" r="1.5"/><circle cx="12" cy="13" r="1.5"/><path d="M4 4.5v7m8 0V7a3 3 0 0 0-3-3H8m2-2L8 4l2 2"/>',
  commit: '<circle cx="8" cy="8" r="3"/><path d="M1.5 8H5m6 0h3.5"/>',
  url: '<path d="M8 3h5v5m0-5-6 6m4 0v4H3V5h4"/>',
};

const legacyWilsonReport = "Illustrative report: waiting for the character-table convention before comparing multiplicities.";

export function latestDecision(worker) {
  return worker.reviews?.at(-1)?.decision;
}

export function createTicketResults(root, { escape, sourceURL, githubProfile, formatDate, request, onDecision }) {
  const drafts = new Map();
  const rendered = new WeakMap();

  function reviewForm(goal, worker, previous) {
    const reopen = previous?.decision === "accept";
    return `<form class="result-review-form" data-worker="${escape(worker.id)}" data-goal="${escape(goal.id)}"
      data-revision="${worker.revision}" data-previous="${previous?.id ?? ""}">
      <label>Reason for your decision<textarea name="reason" required maxlength="800" rows="2"></textarea></label>
      <div class="result-review-actions">${reopen
        ? '<button class="button" type="submit" name="decision" value="reopen">Reopen result</button>'
        : `<button class="button button--blue-dark" type="submit" name="decision" value="accept"${worker.summary || worker.evidence_url ? "" : " disabled"}>Accept result</button>
          <button class="button" type="submit" name="decision" value="request-changes">Request changes</button>`}</div>
      <p role="status" class="form-note" hidden></p>
    </form>`;
  }

  function evidenceLabel(href) {
    const url = new URL(href);
    const path = url.pathname.replace(/\/+$/, "");
    const last = path.split("/").at(-1);
    if (url.hostname === "github.com") {
      const pr = /^\/([^/]+\/[^/]+)\/pull\/([1-9][0-9]*)$/.exec(path);
      if (pr) return [`${pr[1]}#${pr[2]}`, "pull"];
      const commit = /^\/([^/]+\/[^/]+)\/commit\/([0-9a-f]{40})$/i.exec(path);
      if (commit) return [`${commit[1]} · commit ${commit[2].slice(0, 8)}`, "commit"];
    }
    if (/\.[a-z0-9]{1,12}$/i.test(last)) {
      try { return [decodeURIComponent(last), "file"]; } catch { return [last, "file"]; }
    }
    return [url.hostname + path, "url"];
  }

  function isLegacyWilsonAttempt(worker) {
    // This seeded record predates the public sample marker. Leave other reports and identities intact.
    return worker.goal_id === "preview-compactification" && worker.id === "4e18a79e14e9926b29bccaf2"
      && worker.revision === 2 && worker.status === "blocked" && !worker.owner_github && !worker.evidence_url
      && worker.name === "Example agent" && worker.owner === "Example contributor" && worker.summary === legacyWilsonReport;
  }

  function isSample(worker) {
    return Boolean(worker.sample_owner || worker.sample_run_in_progress || isLegacyWilsonAttempt(worker));
  }

  function agentName(worker, name = worker.name) {
    if (isSample(worker) && name === "orbit-enumerator (example)") return "orbit-enumerator";
    return escape(name || "");
  }

  function claimant(worker) {
    return worker.owner_github ? githubProfile(worker.owner_github) : escape(worker.sample_owner || worker.owner || "");
  }

  function versionLink(goal, worker) {
    return `<a href="#question/${encodeURIComponent(goal.id)}/revision/${worker.revision}">Ticket version ${worker.revision}</a>`;
  }

  function submissionFeedback(goal, worker, readOnly) {
    const feedback = worker.evidence_feedback;
    if (!feedback) return "";
    const { meets, needs_more: needsMore, vote } = feedback;
    if (readOnly) {
      return meets || needsMore ? `<p class="result-meta">Meets request (${escape(meets)}) · Needs more evidence (${escape(needsMore)})</p>` : "";
    }
    const id = escape(worker.id);
    const button = (key, label, value, count) => `<button type="button" class="button" id="evidence-vote-${id}-${key}"
      data-action="evidence-vote" data-id="${id}" data-goal="${escape(goal.id)}" data-revision="${escape(worker.revision)}"
      data-vote-value="${value}" aria-pressed="${vote === value}">${label} (${escape(count)})</button>`;
    return `<div class="result-evidence-feedback" role="group" aria-label="Did this submission provide the requested evidence?">
      ${button("yes", "Meets request", 1, meets)}
      ${button("no", "Needs more evidence", -1, needsMore)}
    </div>`;
  }

  function submission(goal, worker, earlier, mixed, readOnly) {
    const previous = worker.reviews?.at(-1);
    const evidence = sourceURL(worker.evidence_url);
    const [title, kind] = evidence ? evidenceLabel(evidence) : ["Agent submission", "file"];
    const [state, tone] = submissionStates[previous?.decision] ?? (earlier ? ["Submitted", ""] : ["In review", "accent"]);
    const owner = claimant(worker);
    const name = agentName(worker);
    const count = stepCount(worker);
    return `<li class="contributor result-artifact">
      <svg class="result-source-icon" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.25" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false">${evidenceIcons[kind]}</svg>
      ${evidence ? `<a class="contributor-task" href="${escape(evidence)}" rel="noreferrer">${escape(title)}</a>` : `<span class="contributor-task">${title}</span>`}
      <span class="site-tag contributor-kind${tone ? ` site-tag-${tone}` : ""}">${state}</span>
      ${owner ? `<span class="result-claimant">Claimed by ${owner}</span>` : ""}
      ${timeLabel(worker.updated_at, "contributor-count")}
      <div class="result-artifact-detail">
        <div class="history-entry result-meta">${name ? `<span>Submitted by ${name}</span>` : ""}${earlier ? versionLink(goal, worker) : ""}${mixed && isSample(worker) ? `<span>Sample</span>` : ""}${count ? `<span>Agent reported ${count}</span>` : ""}</div>
        ${worker.summary ? `<p class="result-summary">${escape(worker.summary)}</p>` : ""}
        ${submissionFeedback(goal, worker, readOnly)}
      </div>
    </li>`;
  }

  function stepCount(worker) {
    const { completed_steps: done, total_steps: total } = worker;
    if (!Number.isInteger(done) || !Number.isInteger(total) || total < 1 || done < 0 || done > total) return "";
    return `${done} of ${total} roadmap ${total === 1 ? "step" : "steps"} complete`;
  }

  function timeLabel(value, className = "") {
    return value ? `<time${className ? ` class="${className}"` : ""} datetime="${escape(value)}">${escape(formatDate(value))}</time>` : "";
  }

  function sameReport(a, b) {
    return a && a.status === b.status && a.name === b.name && a.summary === b.summary
      && a.completed_steps === b.completed_steps && a.evidence_url === b.evidence_url;
  }

  function attemptLog(goal, worker, events, active) {
    const sample = isSample(worker);
    const legacyWilson = isLegacyWilsonAttempt(worker);
    const submitted = worker.status === "evidence-ready";
    const revision = worker.revision !== goal.revision ? versionLink(goal, worker) : "";
    const owner = legacyWilson ? "" : claimant(worker);
    const actor = legacyWilson ? "" : agentName(worker);
    const rows = [];
    if (!legacyWilson && worker.claimed_at && (!submitted || worker.claimed_at !== worker.updated_at)) {
      rows.push({ label: "Assignment claimed", actor: owner || actor, at: worker.claimed_at, revision, sample });
    }
    const reports = events.filter(event => event.worker_id === worker.id && event.status !== "evidence-ready"
      && (event.status === "done" || event.status === "blocked" || event.summary || event.evidence_url || event.completed_steps != null))
      .sort((a, b) => a.recorded_at.localeCompare(b.recorded_at) || a.id - b.id)
      .filter((event, index, items) => !sameReport(items[index - 1], event));
    if (!submitted && (worker.summary || worker.evidence_url || worker.completed_steps != null
      || worker.status === "done" || worker.status === "blocked") && !sameReport(reports.at(-1), worker)) {
      reports.push({ ...worker, recorded_at: worker.updated_at });
    }
    for (const report of reports) {
      const label = { done: "Assignment ended", blocked: "Agent blocked" }[report.status] ?? "Agent report";
      const summary = legacyWilson && report.summary === legacyWilsonReport
        ? "Waiting for the character-table convention before comparing multiplicities." : report.summary;
      rows.push({ label, actor: legacyWilson ? "" : agentName(worker, report.name), at: report.recorded_at, summary,
        evidence: sourceURL(report.evidence_url), count: stepCount({ ...report, total_steps: worker.total_steps }), revision, sample });
    }
    if (!submitted && !active && worker.status !== "done") {
      const label = worker.online || worker.sample_run_in_progress ? "Earlier assignment" : "Assignment expired";
      rows.push({ label, actor: owner || actor, at: worker.updated_at, timePrefix: "Last seen", revision, sample });
    }
    for (const review of worker.reviews || []) {
      if (!decisions[review.decision]) continue;
      const reviewer = review.sample_reviewer ? escape(review.sample_reviewer)
        : review.reviewer_login ? githubProfile(review.reviewer_login) : "";
      rows.push({ label: decisions[review.decision], actor: reviewer, at: review.reviewed_at,
        summary: review.reason, revision, sample: sample || Boolean(review.sample_reviewer) });
    }
    return rows;
  }

  function logRow(row, mixed) {
    const { label, actor, at, timePrefix, revision, sample, count, evidence, summary } = row;
    return `<li><div class="history-entry result-log-byline">
      <strong>${label}</strong>${actor ? `<span>${actor}</span>` : ""}${revision || ""}${mixed && sample ? "<span>Sample</span>" : ""}
      ${at ? `<span class="result-log-time">${timePrefix ? `${timePrefix} ` : ""}${timeLabel(at)}</span>` : ""}</div>
      ${count || evidence ? `<div class="history-entry result-meta">${count ? `<span>${count}</span>` : ""}${evidence ? `<a href="${escape(evidence)}" rel="noreferrer">${escape(evidenceLabel(evidence)[0])}</a>` : ""}</div>` : ""}
      ${summary ? `<p class="result-summary">${escape(summary)}</p>` : ""}</li>`;
  }

  function refresh(goal, workers, readOnly, { stage, events = [], feedState = "ready" } = {}) {
    const region = root.querySelector("[data-result-submissions]");
    if (!region || !goal) return;
    const current = [], earlier = [], log = [];
    const approval = goal.approval?.revision === goal.revision ? goal.approval : null;
    if (approval) {
      log.push({ label: "Approved for dispatch", actor: githubProfile(approval.approver_login), at: approval.approved_at });
    }
    let anySample = false, anyLive = Boolean(approval);
    for (const worker of workers) {
      if (worker.revision == null) continue;
      anySample ||= isSample(worker);
      anyLive ||= !isSample(worker);
      const active = worker.revision === goal.revision && (worker.online || worker.sample_run_in_progress);
      log.push(...attemptLog(goal, worker, events, active));
      if (worker.status === "evidence-ready") {
        const decision = latestDecision(worker);
        if (goal.queued && worker.revision === goal.revision && (!decision || decision === "accept")) current.push(worker);
        else earlier.push(worker);
      }
    }
    // Worker times have whole-second precision. Keep approval first when it shares that second.
    const second = at => Math.floor((Date.parse(at) || 0) / 1000);
    log.sort((a, b) => second(a.at) - second(b.at));
    const mixed = anySample && anyLive;
    const artifacts = current.map(worker => submission(goal, worker, false, mixed, readOnly))
      .concat(earlier.map(worker => submission(goal, worker, true, mixed, readOnly)));
    const forms = current.filter(worker => !readOnly && worker.can_review && approval?.revision === worker.revision)
      .map(worker => reviewForm(goal, worker, worker.reviews?.at(-1)));
    const state = { proposal: "Proposal", draft: "Draft", queued: "Queued", "in-progress": "In progress", done: "Complete" }[stage];
    let summary = "";
    if (stage === "draft" && goal.review_submitted_at) summary = "Awaiting maintainer approval.";
    if (stage === "queued") summary = "Available for an agent to claim.";
    const hasCompletedSubmission = stage === "done" && current.some(worker => latestDecision(worker) === "accept");
    const showState = state && feedState === "ready" && !hasCompletedSubmission;
    const approver = approval?.approver_login ? githubProfile(approval.approver_login) : "";
    const html = `${feedState !== "ready" ? `<p role="status">${feedState === "loading" ? "Loading reports…" : "Agent reports are unavailable."}</p>` : ""}
      ${showState || approver || (anySample && !mixed) ? `<div class="history-entry result-context">${showState ? `<span class="filter-chip status-chip">${state}</span>` : ""}${approver ? `<span class="history-entry">Approved by ${approver}</span>` : ""}${summary && showState ? `<span>${summary}</span>` : ""}${anySample && !mixed ? "<span>Sample activity</span>" : ""}</div>` : ""}
      ${artifacts.length ? `<ul class="contributor-list result-artifacts" aria-label="Submissions">${artifacts.join("")}</ul>` : ""}
      ${log.length ? `<ul class="result-log" aria-label="Activity log">${log.map(row => logRow(row, mixed)).join("")}</ul>` : ""}
      ${forms.join("")}`;
    if (rendered.get(region) === html) return;
    const focused = document.activeElement;
    const focusedWorker = focused?.matches(".result-review-form textarea") && focused.form.dataset.worker;
    const focusedVote = focused?.matches('[data-action="evidence-vote"]') && region.contains(focused) ? focused.id : null;
    region.innerHTML = html;
    rendered.set(region, html);
    if (focusedVote) document.getElementById(focusedVote)?.focus({ preventScroll: true });
    for (const form of region.querySelectorAll("form")) {
      const draft = drafts.get(form.dataset.worker);
      if (draft?.previous === form.dataset.previous) form.elements.reason.value = draft.reason;
      if (focusedWorker === form.dataset.worker) form.elements.reason.focus({ preventScroll: true });
    }
  }

  root.addEventListener("input", event => {
    const form = event.target.closest(".result-review-form");
    if (form) drafts.set(form.dataset.worker, { previous: form.dataset.previous, reason: form.elements.reason.value });
  });
  root.addEventListener("submit", async event => {
    const form = event.target;
    if (!form.matches(".result-review-form")) return;
    event.preventDefault();
    const decision = event.submitter?.value;
    if (!decisions[decision] || form.dataset.saving) return;
    form.dataset.saving = "true";
    const controls = Array.from(form.querySelectorAll("button:not(:disabled)"));
    controls.forEach(button => button.disabled = true);
    const message = form.querySelector('[role="status"]');
    try {
      const response = await request("api/workers/review", {
        goal_id: form.dataset.goal, worker_id: form.dataset.worker, revision: Number(form.dataset.revision),
        previous_review_id: form.dataset.previous ? Number(form.dataset.previous) : null,
        decision, reason: form.elements.reason.value.trim(),
      });
      drafts.delete(form.dataset.worker);
      onDecision(response.workers);
      root.querySelector(".ticket-results > h2")?.focus({ preventScroll: true });
    } catch (error) {
      message.textContent = error.message;
      message.hidden = false;
    } finally {
      delete form.dataset.saving;
      controls.forEach(button => button.disabled = false);
    }
  });
  return { refresh };
}
