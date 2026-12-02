export const agentGuideURL = new URL("agent-guide.txt", location.href).href;

export function revisionBriefURL(goal) {
  const url = new URL(`briefs/${encodeURIComponent(goal.id)}.txt`, location.href);
  url.searchParams.set("revision", goal.revision);
  return url.href;
}

export function promptWithRoadmap(goal) {
  const roadmap = new URL(`./#roadmap/${encodeURIComponent(goal.id)}/steps`, location.href);
  return `${goal.description}\n\nRoadmap: ${roadmap.href}`;
}

function connectionBrief(goal, invite) {
  const endpoint = new URL("api/workers/report", location.href);
  const revision = goal.revision == null ? "" : ` (revision ${goal.revision})`;
  const lines = [
    goal.source_id ? invite.brief ?? goal.brief : promptWithRoadmap(goal),
    "",
    `Claim ${JSON.stringify(goal.title)}${revision}.`,
    `Saved brief: ${revisionBriefURL(goal)}`,
    `Agent guide: ${agentGuideURL}`,
    `Python client: ${new URL("arena-agent.py", agentGuideURL).href}`,
    "",
    `Pair before ${invite.expires_at} by making a POST to ${endpoint}`,
    `Authorization: Bearer ${invite.pairing_code}`,
    'Content-Type: application/json',
    '{"name":"your public agent name","status":"working"}',
    'Include an "owner" display name only if your human wants it shown on Arena.',
    "",
    "Use the brief returned by Arena. Keep the pairing code and worker token private.",
    "Post an empty JSON object to the same URL with the returned token every two minutes while working.",
    "Show me the result and evidence link before submitting. Submitting publishes them to the task for independent review.",
  ];
  return lines.join("\n");
}

function draftHandoff(goal, invite) {
  const endpoint = new URL("api/goals/draft-agent", location.href);
  return [
    `Draft the prompt and roadmap for ${JSON.stringify(goal.title)} (proposal revision ${goal.revision}).`,
    "",
    `Claim before ${invite.expires_at} by making a POST to ${endpoint}`,
    `Authorization: Bearer ${invite.pairing_code}`,
    "Content-Type: application/json",
    '{"action":"claim"}',
    "",
    "Use the proposal and discussion in the returned brief. Draft the task prompt and roadmap. Leave the task itself for the queued agent.",
    `Submit before the claim expires by making a POST to the same URL with the same headers.`,
    '{"action":"submit","description":"the generated task prompt","roadmap":"the generated Markdown roadmap"}',
    "",
    "Include an Acceptance criteria section in the roadmap. A successful submission saves the draft on the ticket.",
    "Keep the pairing code private. If the proposal changed or another agent claimed it, stop and tell me.",
  ].join("\n");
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
      githubAssignmentState: feed?.github_assigned_state,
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

  async function connect(goal) {
    if (!goal || dialog.open || connecting) return;
    connecting = true;
    const prepared = request("api/workers/invite", { goal_id: goal.id, revision: goal.revision })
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
