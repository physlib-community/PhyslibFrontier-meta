// The "Add your agent" panel on Activity. A person can choose a ticket or let their agent draw one by votes.
// The app supplies eligible tickets and callbacks. This module owns the picker and its copy button.
import { enhanceAgentChoice } from "./agent-choice.js?v=8";
import { agentGuideURL, revisionBriefURL, writePreparedBrief } from "./workers-ui.js?v=46";

function publicHandoff(ticket, checkpoint) {
  const url = revisionBriefURL(ticket, checkpoint);
  return checkpoint == null ? `Read ${url} and follow its prompt and roadmap.` : `Read ${url} for checkpoint ${checkpoint} of the saved roadmap.`;
}

export function createActivityTicketPicker(panel, { eligible, readOnly, checkpoint, connect, connectAuto, announce }) {
  const select = panel.querySelector("select");
  const handoff = panel.querySelector(".issue-copy input");
  const copy = panel.querySelector("[data-copy-ticket]");
  const notice = panel.querySelector("[data-task-notice]");
  const menu = enhanceAgentChoice(select);
  let choices = [];
  let optionsKey = "";
  let queueMessage = "";
  let autoAvailable = false;
  let busy = false;

  function selected() {
    return choices.find(goal => goal.id === select.value);
  }

  function paint() {
    const ticket = selected();
    const automatic = select.value === "auto";
    copy.disabled = busy || (automatic ? !autoAvailable : !ticket || !eligible(ticket));
    handoff.value = ticket ? publicHandoff(ticket, checkpoint?.(ticket)) : `Follow ${agentGuideURL} to get started.`;
    const message = queueMessage || (!automatic ? ""
      : autoAvailable ? "Your agent will draw one available ticket using vote scores."
      : readOnly() ? "Choose a ticket to copy its brief." : "Pick for me needs an available ticket with a positive score.");
    if (notice.textContent !== message) notice.textContent = message;
    handoff.scrollLeft = 0;
    menu.refresh();
  }

  select.addEventListener("change", paint);
  copy.addEventListener("click", async () => {
    if (copy.disabled || busy) return;
    const automatic = select.value === "auto";
    const ticket = selected();
    if (automatic ? !autoAvailable || readOnly() : !ticket || !eligible(ticket)) return;
    busy = true;
    copy.disabled = true;
    let manualCopyFailed = false;
    try {
      if (automatic) {
        await connectAuto();
        return;
      }
      if (!readOnly()) {
        await connect(ticket);
        return;
      }
      const line = publicHandoff(ticket, checkpoint?.(ticket));
      try {
        const pending = writePreparedBrief(Promise.resolve({ text: line }));
        if (!pending || !await pending) await navigator.clipboard.writeText(line);
        announce("Copied. Paste it into your agent.");
      } catch {
        manualCopyFailed = true;
      }
    } finally {
      busy = false;
      paint();
      if (manualCopyFailed && selected()?.id === ticket.id) {
        handoff.focus();
        handoff.select();
        notice.textContent = "Copy the selected instruction and give it to your agent.";
      }
    }
  });

  return function update(tickets, message, canPick) {
    choices = tickets;
    queueMessage = message;
    autoAvailable = canPick;
    const key = JSON.stringify(tickets.map(ticket => [ticket.id, ticket.title, ticket.upvotes]));
    if (key !== optionsKey) {
      const previous = select.value;
      const rows = tickets.map((ticket, index) => {
        const row = new Option(`${index + 1}. ${ticket.title}`, ticket.id);
        if (ticket.upvotes > 0) row.dataset.upvotes = ticket.upvotes;
        return row;
      });
      select.replaceChildren(new Option("Pick for me", "auto"), ...rows);
      if (tickets.some(ticket => ticket.id === previous)) select.value = previous;
      optionsKey = key;
    }
    select.disabled = !tickets.length;
    paint();
  };
}
