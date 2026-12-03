export const agentGuideURL = new URL("agent-guide.txt", location.href).href;

export function revisionBriefURL(goal, checkpoint) {
  const url = new URL(`briefs/${encodeURIComponent(goal.id)}.txt`, location.href);
  url.searchParams.set("revision", goal.revision);
  if (checkpoint != null) url.searchParams.set("checkpoint", checkpoint);
  return url.href;
}

export function promptWithRoadmap(goal) {
  const roadmap = new URL(`./#roadmap/${encodeURIComponent(goal.id)}/steps`, location.href);
  return `${goal.description}\n\nRoadmap: ${roadmap.href}`;
}

function connectionBrief(goal, invite) {
  const endpoint = new URL("api/workers/report", location.href);
  const revision = goal.revision == null ? "" : ` (revision ${goal.revision})`;
  const checkpoint = invite.checkpoint;
  const lines = [
    checkpoint != null ? `Work on checkpoint ${checkpoint} of ${JSON.stringify(goal.title)}${revision}.`
      : goal.source_id ? invite.brief ?? goal.brief : promptWithRoadmap(goal),
    "",
    `Saved brief: ${revisionBriefURL(goal, checkpoint)}`,
    `Agent guide: ${agentGuideURL}`,
    "",
    `Claim the assignment before ${invite.expires_at} by making a POST to ${endpoint}`,
    `Authorization: Bearer ${invite.pairing_code}`,
    'Content-Type: application/json',
    '{"name":"your public agent name","status":"working"}',
    'Include an "owner" display name only if your human wants it shown on Arena.',
    "",
    "Use the returned brief and revision for the work. If the response includes previous_submission, address its review reason.",
    "Keep both credentials private. For every request after the claim, use the returned token as the Authorization: Bearer credential. Keep the same POST URL and Content-Type.",
    ...(checkpoint != null ? [
      "Complete only the assigned checkpoint. Use prerequisite_evidence from the claim response for any accepted work it depends on.",
      'Report interim progress with {"status":"working","summary":"What you verified or are checking"}.',
    ] : [
      "Work through the roadmap in dependency order. Produce each step's output and verify it before marking that step complete.",
      'If worker.total_steps is available, report the cumulative count after each completed step, for example {"status":"working","completed_steps":1,"summary":"What you verified"}. For tasks without numbered steps, leave out completed_steps.',
    ]),
    "Send {} to the same URL about every two minutes to keep the claim active, including while waiting for review from your human.",
    "Show me the result, checks, and evidence link before submitting. Once I approve, submit by POSTing to the same URL with the returned worker token:",
    '{"status":"evidence-ready","summary":"Result and how it was checked","evidence_url":"https://public-link-to-the-result"}',
    "Give a short summary of at most 800 characters and a public HTTPS evidence link when available. Omit evidence_url if there is no link. A successful submission ends the assignment and sends the result to an Arena maintainer for review.",
    'If you are blocked, send {"status":"blocked","summary":"What is blocking the work"} and tell me what you need.',
  ];
  return lines.join("\n");
}

function draftHandoff(goal, invite) {
  const endpoint = new URL("api/goals/draft-agent", location.href);
  return [
    `Draft the prompt and roadmap for ${JSON.stringify(goal.title)} (proposal revision ${goal.revision}).`,
    `Agent guide: ${agentGuideURL}`,
    "",
    `Claim before ${invite.expires_at} by making a POST to ${endpoint}`,
    `Authorization: Bearer ${invite.pairing_code}`,
    "Content-Type: application/json",
    '{"action":"claim"}',
    "",
    "Use the proposal, evidence requests, and discussion in the returned brief. Draft the task prompt and roadmap. Leave the task itself for the queued agent.",
    `Submit before the claim expires by making a POST to the same URL with the same headers.`,
    '{"action":"submit","description":"the generated task prompt","roadmap":"the generated Markdown roadmap"}',
    "",
    "Include an Acceptance criteria section in the roadmap. A successful submission saves the draft on the ticket.",
    "Keep the pairing code private. If the proposal changed or another agent claimed it, stop and tell me.",
  ].join("\n");
}

export function agentHandoffPreviews() {
  const goal = { id: "TICKET_ID", title: "TICKET_TITLE", revision: "REVISION" };
  const invite = { expires_at: "CLAIM_DEADLINE", pairing_code: "PRIVATE_PAIRING_CODE" };
  return {
    draft: draftHandoff(goal, invite),
    checkpoint: connectionBrief(goal, { ...invite, checkpoint: "CHECKPOINT" }),
  };
}

export function workerAge(date, now = Date.now()) {
  const seconds = Math.max(0, Math.floor((now - Date.parse(date)) / 1000));
  if (seconds < 5) return "Just now";
  if (seconds < 60) return `${seconds}s ago`;
  if (seconds < 3600) return `${Math.floor(seconds / 60)}m ago`;
  if (seconds < 86400) return `${Math.floor(seconds / 3600)}h ago`;
  return `${Math.floor(seconds / 86400)}d ago`;
}

export function writePreparedBrief(prepared) {
  if (typeof ClipboardItem !== "function" || !navigator.clipboard?.write) return null;
  const blob = prepared.then(({ text }) => new Blob([text], { type: "text/plain" }));
  blob.catch(() => {});
  try {
    return navigator.clipboard.write([new ClipboardItem({ "text/plain": blob })]).then(() => true, () => false);
  } catch {
    return null;
  }
}

export function initWorkers({ request, formatDate, announce, onUpdate }) {
  const dialog = document.querySelector("#worker-dialog");
  const note = document.querySelector("#worker-invite-note");
  const brief = document.querySelector("#worker-brief");
  const copy = dialog.querySelector('[data-worker-action="copy"]');
  let pending = false;
  let connecting = false;

  async function refresh() {
    if (pending) return;
    pending = true;
    let feed;
    try {
      feed = await request("api/workers");
    } catch {
      feed = null;
    } finally {
      pending = false;
    }
    onUpdate?.(feed?.workers ?? [], {
      error: !feed, events: feed?.events, githubAssigned: feed?.github_assigned, githubSources: feed?.github_sources,
      githubAssignmentState: feed?.github_assigned_state, checkpoints: feed?.checkpoints,
    });
  }

  function showCopyDialog(text, instruction) {
    brief.value = text;
    brief.hidden = false;
    copy.hidden = false;
    note.textContent = instruction;
    dialog.showModal();
    brief.focus();
    brief.select();
  }

  async function connect(goal, step) {
    if (!goal || dialog.open || connecting) return;
    connecting = true;
    const prepared = request("api/workers/invite", { goal_id: goal.id, revision: goal.revision, checkpoint: step?.checkpoint })
      .then((invite) => ({ text: connectionBrief(goal, invite), expiresAt: invite.expires_at }));
    const clipboardWrite = writePreparedBrief(prepared);
    try {
      const { text, expiresAt } = await prepared;
      const copied = clipboardWrite && await clipboardWrite;
      try {
        if (!copied) await navigator.clipboard.writeText(text);
        announce("Copied. Paste it into your agent within 10 minutes.");
      } catch {
        showCopyDialog(text, `Copy the selected brief and paste it into your agent before ${formatDate(expiresAt)}.`);
      }
    } catch (error) {
      announce(error.message);
    } finally {
      connecting = false;
    }
  }

  async function connectDraft(goal) {
    if (!goal || dialog.open || connecting) return;
    connecting = true;
    try {
      const invite = await request("api/goals/draft-invite", { id: goal.id, revision: goal.revision });
      showCopyDialog(draftHandoff(goal, invite), `Copy this handoff into your agent to claim the proposal and submit a draft. Claim by ${formatDate(invite.expires_at)}.`);
    } catch (error) {
      announce(error.message);
    } finally {
      connecting = false;
    }
  }

  dialog.addEventListener("click", async (event) => {
    const action = event.target.closest("button")?.dataset.workerAction;
    if (action === "close") dialog.close();
    if (action !== "copy") return;
    try {
      await navigator.clipboard.writeText(brief.value);
      announce("Copied. Paste it into your agent.");
      dialog.close();
    } catch {
      brief.focus();
      brief.select();
      note.textContent = "Copy the selected text and paste it into your agent.";
    }
  });
  dialog.addEventListener("close", () => { brief.value = ""; });
  refresh();
  setInterval(() => { if (!document.hidden) refresh(); }, 8_000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
  return { connect, connectDraft, showCopyDialog };
}
