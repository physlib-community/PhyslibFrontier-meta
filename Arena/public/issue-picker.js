import { enhanceAgentChoice } from "./agent-choice.js?v=6";
import { promptWithRoadmap } from "./workers-ui.js?v=19";

export function initActivityTickets(panel) {
  const select = panel.querySelector("select");
  const picker = enhanceAgentChoice(select);
  const controls = panel.querySelector(".issue-copy");
  const handoff = controls.querySelector("input");
  const action = controls.querySelector("button");
  let choices = [];
  let optionsKey;

  function showSelection() {
    const selected = choices.find(ticket => ticket.id === select.value);
    controls.hidden = !selected;
    if (selected) {
      handoff.value = promptWithRoadmap(selected);
      action.dataset.id = selected.id;
    } else {
      handoff.value = "";
      delete action.dataset.id;
    }
  }

  select.addEventListener("change", showSelection);
  return function updateActivityTickets(tickets, { canVolunteer, message }) {
    choices = tickets;
    action.textContent = canVolunteer ? "Volunteer your agent" : "Copy prompt";
    action.dataset.action = canVolunteer ? "volunteer-agent" : "copy-prompt";
    const options = tickets.map(ticket => [ticket.id, ticket.title]);
    const key = JSON.stringify(options.length ? options : message);
    if (key !== optionsKey) {
      const previous = select.value;
      select.disabled = !options.length;
      select.replaceChildren(...(options.length
        ? options.map(([id, title]) => new Option(title, id))
        : [new Option(message, "")]));
      if (options.some(([id]) => id === previous)) select.value = previous;
      optionsKey = key;
      picker.refresh();
    }
    showSelection();
  };
}
