import { promptWithRoadmap } from "./workers-ui.js?v=19";

export function initActivityTickets(panel) {
  const list = panel.querySelector("[data-task-choices]");
  const notice = panel.querySelector("[data-task-notice]");
  const pickForMe = panel.querySelector("[data-pick-ticket]");
  const controls = panel.querySelector(".issue-copy");
  const handoff = controls.querySelector("input");
  const action = controls.querySelector("button");
  let choices = [];
  let optionsKey;

  function showSelection() {
    const checked = list.querySelector("input:checked");
    const ticket = choices.find(item => item.id === checked?.value);
    controls.hidden = !ticket;
    handoff.value = ticket ? promptWithRoadmap(ticket) : "";
    if (ticket) action.dataset.id = ticket.id;
    else delete action.dataset.id;
  }

  list.addEventListener("change", showSelection);
  pickForMe.addEventListener("click", () => {
    const first = list.querySelector("input");
    if (!first) return;
    first.click();
    first.focus();
  });

  return function updateActivityTickets(tickets, { message }) {
    choices = tickets;
    const key = JSON.stringify(tickets.map(ticket => [ticket.id, ticket.title]));
    if (key !== optionsKey) {
      const previous = list.querySelector("input:checked")?.value;
      const focused = list.contains(document.activeElement) ? document.activeElement.value : null;
      const rows = tickets.map((ticket, index) => {
        const row = document.createElement("li");
        const label = document.createElement("label");
        const radio = document.createElement("input");
        radio.type = "radio";
        radio.name = "queued-arena-task";
        radio.value = ticket.id;
        radio.checked = tickets.length === 1 || ticket.id === previous;
        label.append(radio, `${index + 1}. ${ticket.title}`);
        row.append(label);
        return row;
      });
      list.replaceChildren(...rows);
      if (focused) list.querySelector(`input[value="${CSS.escape(focused)}"]`)?.focus({preventScroll: true});
      optionsKey = key;
    }
    list.hidden = !tickets.length;
    pickForMe.disabled = !tickets.length;
    notice.hidden = Boolean(tickets.length);
    if (!tickets.length) notice.textContent = message;
    showSelection();
  };
}
