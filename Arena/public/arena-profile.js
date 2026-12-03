const sections = {
  tasks: ["My tasks", "You haven’t proposed any tasks yet."],
  assignments: ["Agent work", "You haven’t claimed a task with an agent yet."],
  reviews: ["Reviews", "You haven’t reviewed any submissions or approved a task yet."],
  approvals: ["Approval queue", "No tasks are ready for your approval."],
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
      <nav class="site-page-tabs profile-tabs" aria-label="Your Arena work">${tabs.map(key =>
        `<a class="site-nav-type" href="#profile/${key}"${key === tab ? ' aria-current="page"' : ""}>${sections[key][0]}</a>`).join("")}</nav>
      ${work}`;
    }
    renderedWork = work;
  }

  function clear() {
    pending = null;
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
