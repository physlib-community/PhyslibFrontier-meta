// PhyslibArena: goals and directions from the repository, a form to submit
// a question or a direction, and the maintainers' holding area.
// User text is only ever set with textContent, never as HTML.

const $ = (selector) => document.querySelector(selector);
let state = { user: null, submissions_open: false, sign_in: false };

async function api(path, body) {
  const options = body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
  const response = await fetch(path, { credentials: "same-origin", ...options });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || `The Arena answered ${response.status}.`);
  return data;
}

function notice(text) {
  const box = $("#notice");
  box.textContent = text || "";
  box.hidden = !text;
}

function date(seconds) {
  return new Date(seconds * 1000).toISOString().slice(0, 10);
}

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function itemNode({ title, href, meta, text }) {
  const node = $("#item-template").content.firstElementChild.cloneNode(true);
  const heading = node.querySelector(".item-title");
  if (href) {
    const link = element("a", title);
    link.href = href;
    heading.append(link);
  } else {
    heading.textContent = title;
  }
  node.querySelector(".item-meta").textContent = meta || "";
  node.querySelector(".prose").textContent = text || "";
  node.querySelector(".prose").hidden = !text;
  return node;
}

function emptyNode(text) {
  return element("li", text, "item empty muted");
}

// The repository files start with "# Title" and end with a credit line
// after "---". Split them into the description and the credit, with the
// credit's Markdown links reduced to their text.
function parts(text) {
  const withoutTitle = text.replace(/^# .*\n+/, "");
  const cut = withoutTitle.lastIndexOf("\n---\n");
  if (cut < 0) return { body: withoutTitle.trim(), credit: "" };
  const credit = withoutTitle.slice(cut + 5).trim().replace(/\[([^\]]*)\]\([^)]*\)/g, "$1");
  return { body: withoutTitle.slice(0, cut).trim(), credit };
}

// ------------------------------------------------------------ views

async function showGoals() {
  const list = $("#goal-list");
  const { goals, error } = await api("/api/goals");
  list.replaceChildren(...goals.map((goal) => {
    const evidence = Object.entries(goal.evidence).filter(([, present]) => present).map(([name]) => name);
    return itemNode({
      title: goal.title,
      href: `#goal/${goal.id}`,
      meta: evidence.length ? `Evidence so far: ${evidence.join(", ")}` : "No evidence yet",
    });
  }));
  if (!goals.length) list.append(emptyNode("No goals yet. Submit a question to suggest one."));
  if (error) notice(error);
}

async function showGoal(id) {
  const goal = await api(`/api/goals/${encodeURIComponent(id)}`);
  const { body, credit } = parts(goal.text);
  $("#goal-title").textContent = goal.title;
  $("#goal-credit").textContent = credit;
  $("#goal-text").textContent = body;
  $("#goal-source").href = goal.url;
  const evidence = $("#goal-evidence");
  const files = Object.entries(goal.files);
  evidence.replaceChildren(...files.map(([name, text]) => {
    const block = element("details", undefined, "file");
    block.open = name === "Basic.md";
    block.append(element("summary", name), element("pre", text, name.endsWith(".lean") ? "code" : "prose"));
    return block;
  }));
  if (!files.length) evidence.append(element("p", "No evidence yet: no writer has added any.", "muted"));
}

async function showDirections() {
  const list = $("#direction-list");
  const { directions, error } = await api("/api/directions");
  list.replaceChildren(...directions.map((direction) => {
    const { body, credit } = parts(direction.text);
    return itemNode({ title: direction.title, meta: credit, text: body });
  }));
  if (!directions.length) list.append(emptyNode("No directions yet."));
  if (error) notice(error);
}

function showSubmit() {
  const closed = $("#submit-closed");
  const form = $("#submit-form");
  if (!state.submissions_open) {
    closed.textContent = "Submissions are closed on this Arena for now.";
  } else if (!state.user) {
    closed.textContent = "Sign in with GitHub to submit a question or a direction.";
  }
  closed.hidden = Boolean(state.submissions_open && state.user);
  form.hidden = !closed.hidden;
}

function statusText(submission) {
  if (submission.status === "pending") return "Waiting for a maintainer";
  if (submission.status === "rejected") return `Rejected by @${submission.decided_by}`;
  return `Approved by @${submission.decided_by}`;
}

async function showMine() {
  const list = $("#mine-list");
  const { submissions } = await api("/api/submissions/mine");
  list.replaceChildren(...submissions.map((submission) => {
    const node = itemNode({
      title: submission.title,
      meta: `${submission.kind === "question" ? "Question" : "Direction"} · ${date(submission.created_at)} · ${statusText(submission)}`,
      text: submission.text,
    });
    const actions = node.querySelector(".item-actions");
    if (submission.note) actions.append(element("p", `Maintainer's note: ${submission.note}`, "muted"));
    if (submission.change_url) {
      const link = element("a", "Its change on the Core server ↗");
      link.href = submission.change_url;
      link.target = "_blank";
      link.rel = "noopener";
      actions.append(link);
    }
    return node;
  }));
  if (!submissions.length) list.append(emptyNode("You haven't submitted anything yet."));
}

async function showReview() {
  const list = $("#review-list");
  const { submissions, can_approve: canApprove } = await api("/api/submissions/pending");
  const warning = $("#review-warning");
  warning.textContent = canApprove ? "" : "The Arena has no Gerrit account set up, so approving is turned off. Rejecting still works.";
  warning.hidden = canApprove;
  list.replaceChildren(...submissions.map((submission) => {
    const node = itemNode({
      title: submission.title,
      meta: `${submission.kind === "question" ? "Question" : "Direction"} from @${submission.author} · ${date(submission.created_at)}`,
      text: submission.text,
    });
    const actions = node.querySelector(".item-actions");
    const note = element("input");
    note.placeholder = "Optional note to the author";
    note.maxLength = 2000;
    note.className = "note";
    const approve = element("button", submission.kind === "question" ? "Approve as a goal" : "Approve as a direction", "button primary");
    const reject = element("button", "Reject", "button");
    approve.disabled = !canApprove;
    for (const [button, decision] of [[approve, "approve"], [reject, "reject"]]) {
      button.type = "button";
      button.addEventListener("click", async () => {
        approve.disabled = reject.disabled = true;
        try {
          const { submission: decided } = await api("/api/submissions/decide", { id: submission.id, decision, note: note.value });
          notice(decision === "approve" ? `Approved. Its change: ${decided.change_url}` : "Rejected.");
          await showReview();
        } catch (error) {
          notice(error.message);
          approve.disabled = !canApprove;
          reject.disabled = false;
        }
      });
    }
    actions.append(note, approve, reject);
    return node;
  }));
  if (!submissions.length) list.append(emptyNode("Nothing is waiting."));
}

const VIEWS = {
  goals: showGoals,
  goal: showGoal,
  directions: showDirections,
  submit: showSubmit,
  mine: showMine,
  review: showReview,
  about: () => {},
};

async function route() {
  const [name, argument] = (location.hash.slice(1) || "goals").split("/");
  const view = VIEWS[name] ? name : "goals";
  notice("");
  for (const section of document.querySelectorAll("main > section")) {
    section.hidden = section.dataset.view !== view;
  }
  for (const link of document.querySelectorAll(".arena-header-links a")) {
    const target = link.getAttribute("href").slice(1);
    if (target === view || (view === "goal" && target === "goals")) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  }
  try {
    await VIEWS[view](argument);
  } catch (error) {
    notice(error.message);
  }
}

// ------------------------------------------------------------ start

$("#submit-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const data = Object.fromEntries(new FormData(form));
  const button = form.querySelector("button[type=submit]");
  button.disabled = true;
  try {
    await api("/api/submissions", data);
    form.reset();
    location.hash = "#mine";
    notice("Thank you. Your submission is waiting for a maintainer.");
  } catch (error) {
    notice(error.message);
  } finally {
    button.disabled = false;
  }
});

async function start() {
  try {
    state = await api("/api/state");
  } catch (error) {
    notice(error.message);
  }
  const user = state.user;
  $("#sign-in").hidden = Boolean(user) || !state.sign_in;
  $("#sign-in").href = `/auth/github/start?return=${encodeURIComponent(location.hash || "#goals")}`;
  $("#account").hidden = !user;
  $("#sign-out").hidden = !state.sign_in;
  if (user) $("#account-login").textContent = `@${user.login}`;
  for (const node of document.querySelectorAll("[data-signed-in]")) node.hidden = !user;
  for (const node of document.querySelectorAll("[data-maintainer]")) node.hidden = !user?.maintainer;
  window.addEventListener("hashchange", route);
  await route();
}

start();
