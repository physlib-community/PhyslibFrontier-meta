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

  function render() {
    const {login, role} = snapshot;
    const tabs = Object.keys(sections).filter(key => Array.isArray(snapshot[key]));
    const tab = tabs.includes(activeTab) ? activeTab : "tasks";
    const rows = snapshot[tab].map(row => {
      const goal = encodeURIComponent(row.id);
      const link = tab === "reviews" && row.decision === "approve" ? `#question/${goal}/revision/${row.revision}` :
        (tab === "reviews" || (tab === "assignments" && row.status === "evidence-ready")) ? `#roadmap/${goal}/results` : `#roadmap/${goal}`;
      const meta = tab === "assignments" ? row.name : tab === "reviews" ? decisions[row.decision] : "";
      const date = row.date ? `<time datetime="${escape(row.date)}">${escape(formatDate(row.date))}</time>` : "";
      return `<li><a href="${link}">${escape(row.title)}</a><span class="profile-work-meta">${[escape(meta), date].filter(Boolean).join(" · ")}</span></li>`;
    });
    root.innerHTML = `<header class="profile-page-heading"><div><h1 class="page-title-editorial">Your profile</h1>
      <div class="profile-identity">${githubProfile(login, {chip: true})}<span>${escape(role)}</span></div></div>
      <button type="button" class="text-button" data-action="github-logout">Sign out</button></header>
      <nav class="site-page-tabs profile-tabs" aria-label="Your Arena work">${tabs.map(key =>
        `<a class="site-nav-type" href="#profile/${key}"${key === tab ? ' aria-current="page"' : ""}>${sections[key][0]}</a>`).join("")}</nav>
      ${rows.length ? `<ul class="profile-work-list" aria-label="${sections[tab][0]}">${rows.join("")}</ul>` : `<p class="profile-empty">${sections[tab][1]}${tab === "tasks" || tab === "assignments" ? ' <a href="#goals">Browse Goals</a>' : ""}</p>`}`;
  }

  function clear() {
    pending = null;
    session = null;
    snapshot = null;
    root.replaceChildren();
  }

  async function show(access) {
    activeTab = location.hash.split("/")[1] || "tasks";
    if (session !== access.user?.login) clear();
    if (!access.user) {
      root.innerHTML = `<h1 class="page-title-editorial">Your profile</h1><p class="profile-empty">${access.sign_in
        ? 'Sign in to see your Arena work. <button type="button" class="text-button" data-action="access">Sign in with GitHub</button>'
        : 'Profiles are available when GitHub sign-in is enabled.'}</p>`;
      return;
    }
    session = access.user.login;
    if (snapshot) return render();
    if (pending) return;
    root.innerHTML = '<h1 class="page-title-editorial">Your profile</h1><p role="status">Loading your work…</p>';
    const attempt = request("api/profile");
    pending = attempt;
    try {
      const profile = await attempt;
      if (pending !== attempt) return;
      snapshot = profile;
      render();
    } catch (error) {
      if (pending !== attempt) return;
      root.innerHTML = `<h1 class="page-title-editorial">Your profile</h1><p role="status">${escape(error.message)}
        <button type="button" class="text-button" data-profile-retry>Try again</button></p>`;
      root.querySelector("[data-profile-retry]").onclick = () => show(access);
    } finally {
      if (pending === attempt) pending = null;
    }
  }

  return {show, clear};
}
