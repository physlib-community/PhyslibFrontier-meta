// Turns a native <select> of tickets into the keyboard-accessible picker used by "Add your agent".
// Owns only that widget's markup, focus and selection. It knows nothing about the API or what a choice starts.
const pickers = new WeakMap();

function upvoteText(option) {
  const raw = option?.dataset.upvotes;
  const count = Number(raw);
  return raw && Number.isSafeInteger(count) && count >= 0
    ? `${count} ${count === 1 ? "upvote" : "upvotes"}` : "";
}

export function enhanceAgentChoice(select) {
  if (pickers.has(select)) return pickers.get(select);

  const doc = select.ownerDocument;
  const labels = [...select.labels];
  const name = select.getAttribute("aria-label") || labels.map(label => label.textContent.trim()).join(" ") || "Choose an option";
  const picker = doc.createElement("div");
  picker.className = "agent-choice";
  const trigger = doc.createElement("button");
  trigger.type = "button";
  trigger.id = `${select.id}-choice-trigger`;
  trigger.className = "agent-choice-trigger";
  trigger.setAttribute("aria-haspopup", "listbox");
  trigger.setAttribute("aria-expanded", "false");
  const svgNamespace = "http://www.w3.org/2000/svg";
  const chevron = doc.createElementNS(svgNamespace, "svg");
  chevron.setAttribute("class", "site-chevron");
  chevron.setAttribute("data-direction", "down");
  chevron.setAttribute("aria-hidden", "true");
  chevron.setAttribute("focusable", "false");
  const use = doc.createElementNS(svgNamespace, "use");
  use.setAttribute("href", "#site-chevron-right");
  chevron.append(use);
  const list = doc.createElement("div");
  list.id = `${select.id}-choice-list`;
  list.className = "agent-choice-list";
  list.hidden = true;
  list.setAttribute("role", "listbox");
  list.setAttribute("aria-label", name);
  trigger.setAttribute("aria-controls", list.id);
  picker.append(trigger, list);
  let rows = [];

  function content(element, option) {
    const title = option?.label || "Choose an option";
    const count = upvoteText(option);
    const label = doc.createElement("span");
    const number = doc.createElement("span");
    label.className = "agent-choice-label";
    number.className = "agent-choice-count";
    label.textContent = title;
    number.textContent = count;
    element.replaceChildren(label, number);
    return count ? `${title}, ${count}` : title;
  }

  function focusOption(direction, preferred) {
    const options = direction < 0 ? [...rows].reverse() : rows;
    const first = options.find(row => !row.disabled);
    (preferred && !preferred.disabled ? preferred.element : first?.element)?.focus();
  }

  function close(restoreFocus = false) {
    list.hidden = true;
    trigger.setAttribute("aria-expanded", "false");
    if (restoreFocus) trigger.focus();
  }

  function open(direction = 1) {
    if (trigger.disabled) return;
    list.hidden = false;
    trigger.setAttribute("aria-expanded", "true");
    focusOption(direction, rows[select.selectedIndex]);
  }

  function refresh() {
    const focused = rows.find(row => row.element === doc.activeElement)?.option.value;
    rows = [...select.options].map((option, index) => {
      const element = doc.createElement("div");
      element.className = "agent-choice-option";
      element.setAttribute("role", "option");
      element.setAttribute("aria-selected", String(option.selected));
      element.tabIndex = -1;
      element.dataset.choiceIndex = index;
      const disabled = option.disabled || option.parentElement?.matches("optgroup:disabled");
      if (disabled) element.setAttribute("aria-disabled", "true");
      content(element, option);
      return { element, option, disabled };
    });
    list.replaceChildren(...rows.map(row => row.element));
    trigger.disabled = select.disabled || !rows.some(row => !row.disabled);
    trigger.setAttribute("aria-label", `${name}, ${content(trigger, select.selectedOptions[0])}`);
    trigger.append(chevron);
    if (trigger.disabled) close();
    else if (!list.hidden) {
      focusOption(1, rows.find(row => row.option.value === focused) ?? rows[select.selectedIndex]);
    }
  }

  function choose(index) {
    const row = rows[index];
    if (!row || row.disabled) return;
    const changed = index !== select.selectedIndex;
    select.selectedIndex = index;
    close(true);
    refresh();
    if (changed) {
      select.dispatchEvent(new Event("input", { bubbles: true }));
      select.dispatchEvent(new Event("change", { bubbles: true }));
    }
  }

  trigger.addEventListener("click", () => list.hidden ? open() : close(true));
  trigger.addEventListener("keydown", event => {
    if (event.key !== "ArrowDown" && event.key !== "ArrowUp") return;
    event.preventDefault();
    open(event.key === "ArrowUp" ? -1 : 1);
  });
  list.addEventListener("click", event => {
    const option = event.target.closest("[data-choice-index]");
    if (option) choose(Number(option.dataset.choiceIndex));
  });
  list.addEventListener("keydown", event => {
    const index = Number(event.target.dataset.choiceIndex);
    if (event.key === "Escape" || event.key === "Tab") {
      if (event.key === "Escape") event.preventDefault();
      close(true);
    } else if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      choose(index);
    } else if (["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) {
      event.preventDefault();
      const next = event.key === "ArrowDown" ? rows.slice(index + 1)
        : event.key === "ArrowUp" ? rows.slice(0, index).reverse()
        : event.key === "Home" ? rows : [...rows].reverse();
      next.find(row => !row.disabled)?.element.focus();
    }
  });
  doc.addEventListener("pointerdown", event => {
    if (!list.hidden && !picker.contains(event.target)) close();
  });
  picker.addEventListener("focusout", event => {
    if (!list.hidden && !picker.contains(event.relatedTarget)) close();
  });
  select.addEventListener("change", refresh);
  select.form?.addEventListener("reset", () => queueMicrotask(refresh));

  select.after(picker);
  for (const label of labels) label.htmlFor = trigger.id;
  select.hidden = true;
  refresh();
  const api = { refresh };
  pickers.set(select, api);
  return api;
}
