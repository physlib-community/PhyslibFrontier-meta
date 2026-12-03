// The signed-in contributor's profile page: their tickets, agent work, reviews, the maintainer queues and
// the optional background form. Reads and saves through api/profile only. It must not decide who is a
// maintainer or what awaits review. The server sends those lists.
const sections = {
  tasks: ["My tickets", "You haven’t proposed any tickets yet."],
  assignments: ["Agent work", "You haven’t claimed a checkpoint with an agent yet."],
  reviews: ["Reviews", "You haven’t reviewed any submissions or approved a draft yet."],
  approvals: ["Drafts to approve", "No drafts are waiting for your approval."],
};
const decisions = {approve: "Approved for the queue", accept: "Accepted", "request-changes": "Requested changes", reopen: "Reopened"};

export function createArenaProfile(root, { request, escape, githubProfile, formatDate }) {
  let snapshot;
  let session;
  let pending;
  let activeTab;
  let renderedWork;

  function workRow(row, link, meta) {
    const date = row.date ? `<time datetime="${escape(row.date)}">${escape(formatDate(row.date))}</time>` : "";
    return `<li><a href="${link}">${escape(row.title)}</a><span class="profile-work-meta">${[escape(meta), date].filter(Boolean).join(" · ")}</span></li>`;
  }

  // Optional background, as chips. Nothing here is required and each choice saves when it is made.
  const groups = { fields: ["arXiv fields", true], career_stage: ["Career stage", false], lean: ["Lean experience", true] };
  const countryNames = new Intl.DisplayNames(["en"], { type: "region" });

  // Choices are kept in `draft` until Save profile sends them.
  let draft = null;
  async function saveBackground(button) {
    const status = root.querySelector(".profile-background-status");
    const typed = root.querySelector("[data-profile-country]").value.trim().toLowerCase();
    // The box holds a country's name; Arena stores its code. An empty box clears it.
    const country = typed ? snapshot.choices.country.find(item => countryNames.of(item).toLowerCase() === typed) : "";
    if (country === undefined) {
      status.textContent = "Choose a country from the suggestions.";
      return;
    }
    button.disabled = true;
    try {
      snapshot.details = (await request("api/profile", { ...(draft ?? snapshot.details), country })).details;
      draft = null;
      status.textContent = "";
      button.textContent = "Saved";
    } catch (error) {
      status.textContent = error.message;
    } finally {
      button.disabled = false;
    }
  }

  function backgroundForm() {
    const { choices } = snapshot;
    const details = draft ?? snapshot.details;
    if (!details || !choices) return "";
    return `<section class="profile-background" aria-labelledby="profile-background-heading">
      <div class="profile-chip-group"><h2 class="label-mono" id="profile-background-heading">Your background</h2><span class="profile-background-note">Optional</span></div>
      ${Object.entries(groups).map(([key, [label, many]]) => `<div class="profile-chip-group" role="group" aria-label="${label}">
        <span class="profile-chip-label">${label}</span>
        <div class="site-filter-row">${choices[key].map(([value, text]) => {
          const chosen = many ? details[key].includes(value) : details[key] === value;
          return `<button type="button" class="filter-chip" data-profile-choice="${key}" data-value="${escape(value)}" aria-pressed="${chosen}"${key === "fields" ? ` title="${escape(text)}">${escape(value)}` : `>${escape(text)}`}</button>`;
        }).join("")}</div></div>`).join("")}
      <div class="profile-chip-group"><label class="profile-chip-label" for="profile-country">Country</label>
        <div><input id="profile-country" data-profile-country list="profile-countries" autocomplete="country-name" placeholder="Start typing" value="${details.country ? escape(countryNames.of(details.country)) : ""}">
          <datalist id="profile-countries">${choices.country.map(code => `<option value="${escape(countryNames.of(code))}">`).join("")}</datalist></div></div>
      <div class="profile-background-save"><button type="button" class="button button--blue-dark" data-profile-save>Save profile</button>
        <span class="profile-background-status" role="status"></span></div></section>`;
  }

  root.addEventListener("click", async (event) => {
    const chip = event.target.closest("[data-profile-choice]");
    const save = event.target.closest("[data-profile-save]");
    if (save && snapshot?.details) return saveBackground(save);
    if (!chip || !snapshot?.details) return;
    const key = chip.dataset.profileChoice, value = chip.dataset.value;
    const previous = draft ?? snapshot.details;
    const next = { ...previous };
    if (groups[key][1]) next[key] = previous[key].includes(value) ? previous[key].filter(item => item !== value) : [...previous[key], value];
    else next[key] = previous[key] === value ? "" : value;
    draft = next;
    root.querySelector("[data-profile-save]").textContent = "Save profile";
    root.querySelector(".profile-background-status").textContent = "";
    for (const button of root.querySelectorAll(`[data-profile-choice="${key}"]`)) {
      const chosen = groups[key][1] ? next[key].includes(button.dataset.value) : next[key] === button.dataset.value;
      button.setAttribute("aria-pressed", String(chosen));
    }
  });

  root.addEventListener("input", (event) => {
    if (event.target.matches("[data-profile-country]")) root.querySelector("[data-profile-save]").textContent = "Save profile";
  });

  function render(background = false) {
    const {login, role} = snapshot;
    const tabs = Object.keys(sections).filter(key => Array.isArray(snapshot[key]));
    const tab = tabs.includes(activeTab) ? activeTab : "tasks";
    const rows = snapshot[tab].map(row => {
      const goal = encodeURIComponent(row.id);
      const link = tab === "reviews" && row.decision === "approve" ? `#question/${goal}/revision/${row.revision}` :
        (tab === "reviews" || (tab === "assignments" && row.status === "evidence-ready")) ? `#roadmap/${goal}/results` : `#roadmap/${goal}`;
      const meta = tab === "assignments" ? row.name : tab === "reviews" ? decisions[row.decision] : "";
      return workRow(row, link, meta);
    });
    const pendingRows = tab === "reviews" ? snapshot.pending_reviews ?? [] : [];
    const awaiting = pendingRows.length ? `<section aria-labelledby="profile-awaiting-review">
      <header class="panel-heading"><h2 id="profile-awaiting-review">Awaiting review</h2></header>
      <ul class="profile-work-list" aria-labelledby="profile-awaiting-review">${pendingRows.map(row =>
        workRow(row, `#roadmap/${encodeURIComponent(row.id)}/status`,
          row.checkpoint == null ? `Revision ${row.revision}` : `Checkpoint ${row.checkpoint} · Revision ${row.revision}`)).join("")}</ul></section>` : "";
    const historyHeading = awaiting ? '<header class="panel-heading"><h2 id="profile-prior-decisions">Prior decisions</h2></header>' : "";
    const historyLabel = awaiting ? 'aria-labelledby="profile-prior-decisions"' : `aria-label="${sections[tab][0]}"`;
    const history = rows.length ? `${historyHeading}<ul class="profile-work-list" ${historyLabel}>${rows.join("")}</ul>` :
      awaiting ? "" :
      `<p class="profile-empty">${sections[tab][1]}${tab === "tasks" || tab === "assignments" ? ' <a href="#goals">Browse Goals</a>' : ""}</p>`;
    const work = `<div data-profile-work>${awaiting}${history}</div>`;
    if (background) {
      const current = root.querySelector("[data-profile-work]");
      if (work === renderedWork || !current || current.contains(document.activeElement)) return;
      current.outerHTML = work;
    } else {
      root.innerHTML = `<header class="profile-page-heading"><div><h1 class="page-title-editorial">Your profile</h1>
      <div class="profile-identity">${githubProfile(login, {chip: true})}<span>${escape(role)}</span></div></div>
      <button type="button" class="text-button" data-action="github-logout">Sign out</button></header>
      ${backgroundForm()}
      <nav class="site-page-tabs profile-tabs" aria-label="Your Arena work">${tabs.map(key =>
        `<a class="site-nav-type" href="#profile/${key}"${key === tab ? ' aria-current="page"' : ""}>${sections[key][0]}</a>`).join("")}</nav>
      ${work}`;
    }
    renderedWork = work;
  }

  function clear() {
    pending = null;
    draft = null;
    session = null;
    snapshot = null;
    renderedWork = null;
    root.replaceChildren();
  }

  async function show(access, {background = false} = {}) {
    activeTab = location.hash.split("/")[1] || "tasks";
    if (session !== access.user?.login) clear();
    if (!access.user) {
      root.innerHTML = `<h1 class="page-title-editorial">Your profile</h1><p class="profile-empty">${access.sign_in
        ? 'Sign in to see your Arena work. <button type="button" class="text-button" data-action="access">Sign in with GitHub</button>'
        : 'Profiles are available when GitHub sign-in is enabled.'}</p>`;
      return;
    }
    session = access.user.login;
    const hasSnapshot = Boolean(snapshot);
    if (hasSnapshot && !background) {
      render();
      if (activeTab !== "reviews") return;
    }
    if (pending || (background && !snapshot)) return;
    if (!snapshot) root.innerHTML = '<h1 class="page-title-editorial">Your profile</h1><p role="status">Loading your work…</p>';
    const attempt = request("api/profile");
    pending = attempt;
    try {
      const profile = await attempt;
      if (pending !== attempt) return;
      snapshot = profile;
      render(background || hasSnapshot);
    } catch (error) {
      if (pending !== attempt || background || hasSnapshot) return;
      root.innerHTML = `<h1 class="page-title-editorial">Your profile</h1><p role="status">${escape(error.message)}
        <button type="button" class="text-button" data-profile-retry>Try again</button></p>`;
      root.querySelector("[data-profile-retry]").onclick = () => show(access);
    } finally {
      if (pending === attempt) pending = null;
    }
  }

  return {show, clear};
}
