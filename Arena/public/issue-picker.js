// The "Add your agent" panel on Activity: pick a ticket that has an available checkpoint and copy its handoff.
// Owns the picker and its copy button. The caller supplies the eligible tickets and the `connect` callback,
// so this module makes no API calls and holds no claim rules.
import { enhanceAgentChoice } from "./agent-choice.js?v=8";
import { agentGuideURL, revisionBriefURL, writePreparedBrief } from "./workers-ui.js?v=43";

function publicHandoff(ticket, checkpoint) {
  const url = revisionBriefURL(ticket, checkpoint);
  return checkpoint == null ? `Read ${url} and follow its prompt and roadmap.` : `Read ${url} for checkpoint ${checkpoint} of the saved roadmap.`;
}

export function createActivityTicketPicker(panel, { eligible, readOnly, checkpoint, connect, announce }) {
  const select = panel.querySelector("select");
  const handoff = panel.querySelector(".issue-copy input");
  const copy = panel.querySelector("[data-copy-ticket]");
  const notice = panel.querySelector("[data-task-notice]");
  const menu = enhanceAgentChoice(select);
  let choices = [];
  let optionsKey = "";
  let busy = false;

  function selected() {
    return select.value === "auto" ? choices[0] : choices.find(goal => goal.id === select.value);
  }

  function paint() {
    const ticket = selected();
    const ready = ticket && eligible(ticket);
    copy.disabled = !ready || busy;
    handoff.value = ready ? publicHandoff(ticket, checkpoint?.(ticket)) : `Follow ${agentGuideURL} to get started.`;
    handoff.scrollLeft = 0;
    menu.refresh();
  }

  select.addEventListener("change", paint);
  copy.addEventListener("click", async () => {
    const ticket = selected();
    if (!ticket || !eligible(ticket) || busy) return;
    busy = true;
    copy.disabled = true;
    try {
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
        handoff.value = line;
        handoff.focus();
        handoff.select();
        notice.textContent = "Copy the selected instruction and give it to your agent.";
      }
    } finally {
      busy = false;
      paint();
    }
  });

  return function update(tickets, message) {
    choices = tickets;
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
    notice.textContent = message || "";
    paint();
  };
}
