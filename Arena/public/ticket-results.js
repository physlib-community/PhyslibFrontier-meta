const decisions = {
  accept: "Result accepted",
  "request-changes": "Changes requested",
  reopen: "Result reopened",
};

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

  function artifactTitle(href) {
    const url = new URL(href);
    const path = url.pathname.replace(/\/+$/, "");
    const last = path.split("/").at(-1);
    if (url.hostname === "github.com") {
      const match = /^\/([^/]+)\/([^/]+)\/(commit|pull)\/([0-9a-f]+)\/?$/i.exec(url.pathname);
      if (match?.[3] === "commit" && /^[0-9a-f]{40}$/i.test(match[4])) return `${match[1]}/${match[2]} · commit ${match[4].slice(0, 8)}`;
      if (match?.[3] === "pull" && /^[1-9]\d*$/.test(match[4])) return `${match[1]}/${match[2]}#${match[4]}`;
    }
    if (/\.[a-z0-9]{1,12}$/i.test(last)) {
      try { return decodeURIComponent(last); } catch { return last; }
    }
    return url.hostname + path;
  }

  function submission(goal, worker, readOnly, earlier, events) {
    const previous = worker.reviews?.at(-1);
    const evidence = sourceURL(worker.evidence_url);
    const decisionsList = (worker.reviews || []).map(review => `<li>
      <strong>${escape(decisions[review.decision])}</strong> · ${review.sample_reviewer ? `${escape(review.sample_reviewer)} (sample reviewer)` : githubProfile(review.reviewer_login, { chip: true })}
      <time datetime="${escape(review.reviewed_at)}">${escape(formatDate(review.reviewed_at))}</time>
      <p>${escape(review.reason)}</p></li>`).join("");
    const canReview = !readOnly && !earlier && worker.can_review && goal.approval?.revision === worker.revision;
    const byline = [
      escape(worker.name),
      worker.owner_github ? githubProfile(worker.owner_github, { chip: true }) : escape(worker.sample_owner || worker.owner || ""),
      worker.updated_at ? `<time datetime="${escape(worker.updated_at)}">${escape(formatDate(worker.updated_at))}</time>` : "",
      earlier ? `<a href="#question/${encodeURIComponent(goal.id)}/revision/${worker.revision}">Ticket version ${worker.revision}</a>` : "",
      !earlier && !previous ? "Awaiting review" : "",
    ].filter(Boolean).join(" · ");
    const heading = earlier ? "h4" : "h3";
    return `<section class="result-submission">
      ${evidence ? `<${heading}><a href="${escape(evidence)}" rel="noreferrer">${escape(artifactTitle(evidence))}</a></${heading}>` : ""}
      ${worker.summary && !evidence ? `<p class="result-summary">${escape(worker.summary)}</p>` : ""}
      <p class="result-byline">${byline}</p>
      ${worker.summary && evidence ? `<p class="result-summary">${escape(worker.summary)}</p>` : ""}
      ${stepCount(worker) ? `<p>${stepCount(worker)}</p>` : ""}
      ${reportHistory(worker, events, true)}
      ${decisionsList ? `<ol class="result-decisions">${decisionsList}</ol>` : ""}
      ${canReview ? reviewForm(goal, worker, previous) : ""}
    </section>`;
  }

  function stepCount(worker) {
    const { completed_steps: done, total_steps: total } = worker;
    if (!Number.isInteger(done) || !Number.isInteger(total) || total < 1 || done < 0 || done > total) return "";
    return `Agent reported <span>${done} of ${total} roadmap ${total === 1 ? "step" : "steps"} complete</span>`;
  }

  function timeLabel(value) {
    return value ? `<time datetime="${escape(value)}">${escape(formatDate(value))}</time>` : "";
  }

  function reportHistory(worker, events, submitted = false) {
    const reports = events.filter(event => event.worker_id === worker.id && (event.summary || event.completed_steps != null)
      && !(submitted && event.status === "evidence-ready"))
      .sort((a, b) => b.recorded_at.localeCompare(a.recorded_at) || b.id - a.id)
      .filter((event, index, items) => !index || event.summary !== items[index - 1].summary
        || event.completed_steps !== items[index - 1].completed_steps);
    if (!reports.length) return "";
    return `<ol class="result-decisions">${reports.map(report => {
      const count = stepCount({ ...report, total_steps: worker.total_steps });
      return `<li>${timeLabel(report.recorded_at)}${count ? ` · ${count}` : ""}${report.summary ? `<p>${escape(report.summary)}</p>` : ""}</li>`;
    }).join("")}</ol>`;
  }

  function assignment(worker, events, earlier = false) {
    const owner = worker.owner_github ? githubProfile(worker.owner_github, { chip: true }) : escape(worker.sample_owner || worker.owner || "");
    const history = reportHistory(worker, events);
    const count = stepCount(worker);
    const label = worker.sample_run_in_progress ? "Sample run" : earlier ? worker.status === "done" ? "Assignment ended" : "Assignment expired" : "";
    return `<section class="result-submission"><h3>${escape(worker.name)}</h3>
      <p class="result-byline">${[label, owner && `Claimed by ${owner}`, timeLabel(worker.claimed_at)].filter(Boolean).join(" · ")}</p>
      ${count ? `<p>${count}</p>` : ""}${history}
      ${!history && worker.summary ? `<p class="result-summary">${escape(worker.summary)}</p>` : ""}
      ${worker.updated_at && !history ? `<p class="result-byline">Last report ${timeLabel(worker.updated_at)}</p>` : ""}
    </section>`;
  }

  function refresh(goal, workers, readOnly, { stage, events = [], feedState = "ready" } = {}) {
    const region = root.querySelector("[data-result-submissions]");
    if (!region || !goal) return;
    const current = [], earlier = [], active = [], ended = [];
    for (const worker of workers) {
      if (worker.revision == null) continue;
      if (worker.status !== "evidence-ready") {
        if (worker.revision === goal.revision && (worker.online || worker.sample_run_in_progress)) active.push(worker);
        else ended.push(worker);
        continue;
      }
      const decision = latestDecision(worker);
      if (goal.queued && worker.revision === goal.revision && (!decision || decision === "accept")) current.push(worker);
      else earlier.push(worker);
    }
    const approval = goal.approval?.revision === goal.revision ? goal.approval : null;
    const state = { draft: "Draft", queued: "Queued", "in-progress": "In progress", done: "Done" }[stage];
    let summary = "";
    if (stage === "draft" && goal.approval_required) summary = "Awaiting maintainer approval.";
    if (stage === "queued") summary = "Available for an agent to claim.";
    const html = `${feedState !== "ready" ? `<p role="status">${feedState === "loading" ? "Loading reports…" : "Agent reports are unavailable."}</p>` : ""}
      ${state && feedState === "ready" ? `<p><strong>${state}</strong>${summary ? ` · ${summary}` : ""}</p>` : ""}
      ${approval ? `<p class="result-byline">Approved by ${githubProfile(approval.approver_login, { chip: true })} · ${timeLabel(approval.approved_at)}</p>` : ""}
      ${active.map(worker => assignment(worker, events)).join("")}
      ${current.map(worker => submission(goal, worker, readOnly, false, events)).join("")}
      ${earlier.length ? `<h3>Earlier submissions</h3>${earlier.map(worker => submission(goal, worker, readOnly, true, events)).join("")}` : ""}
      ${ended.length ? `<h3>Earlier assignments</h3>${ended.map(worker => assignment(worker, events, true)).join("")}` : ""}`;
    if (rendered.get(region) === html) return;
    const focused = document.activeElement;
    const focusedWorker = focused?.matches(".result-review-form textarea") && focused.form.dataset.worker;
    region.innerHTML = html;
    rendered.set(region, html);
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
