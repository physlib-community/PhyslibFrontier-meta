// Static markup for the Team page. Owns the list of people shown there.
// It reads no data and calls no API.
const maintainers = [
  { name: "Justin Asher", github: "justincasher" },
  { name: "Sabrina Pasterski", github: "SabrinaPasterski" },
  { name: "Joseph Tooby-Smith", github: "jstoobysmith" },
];

// Public commit contributors to Frontier and Arena.
const contributors = ["jstoobysmith", "SabrinaPasterski"];
const discussionURL = "https://leanprover.zulipchat.com/#narrow/channel/479953-Physlib/topic/PhyslibOracle.3F";

export const arenaTeamMarkup = `
  <aside class="page-editorial-sidebar">
    <nav aria-label="Team sections">
      <p class="site-nav-heading">On this page</p>
      <ul>
        <li><a class="site-nav-link site-sidebar-link" href="#team-maintainers">Maintainers</a></li>
        <li><a class="site-nav-link site-sidebar-link" href="#team-contributors">Contributors</a></li>
        <li><a class="site-nav-link site-sidebar-link" href="#team-contact">Contact</a></li>
      </ul>
    </nav>
  </aside>
  <div class="page-editorial-content">
    <article class="page-frame-editorial">
      <h1 class="page-title-editorial" id="arena-team-title" tabindex="-1">Physlib Arena Team</h1>
      <section class="page-section-editorial" id="team-maintainers" aria-labelledby="team-maintainers-title">
        <header class="page-section-heading"><h2 id="team-maintainers-title">Maintainers</h2></header>
        <p class="team-section-note">Maintainers review draft roadmaps, approve work for the queue, and assess submitted evidence.</p>
        <ul class="team-maintainers" aria-label="Arena maintainers" role="list">
          ${maintainers.map(({ name, github }) => `
            <li class="team-maintainer site-card">
              <h3>${name}</h3>
              <a href="https://github.com/${github}" aria-label="${name} on GitHub">@${github}</a>
            </li>`).join("")}
        </ul>
      </section>
      <section class="page-section-editorial" id="team-contributors" aria-labelledby="team-contributors-title">
        <header class="page-section-heading"><h2 id="team-contributors-title">Contributors</h2></header>
        <p class="team-section-note">Contributors bring physics questions, check arguments, and formalize results in Lean.</p>
        <ul class="team-contributors" aria-label="Frontier contributors" role="list">
          ${contributors.map(github => `
            <li><a class="site-tag team-contributor" href="https://github.com/${github}">
              <img src="https://avatars.githubusercontent.com/${github}?s=40" width="16" height="16" loading="lazy" alt="">${github}
            </a></li>`).join("")}
        </ul>
      </section>
      <section class="page-section-editorial" id="team-contact" aria-labelledby="team-contact-title">
        <header class="page-section-heading"><h2 id="team-contact-title">Contact</h2></header>
        <div class="prose-physlib">
          <p class="team-section-note">For questions about the Arena, <a href="mailto:spasterski@perimeterinstitute.ca">contact us by email</a> or join the discussion on <a href="${discussionURL}">Lean Zulip</a>.</p>
          <p class="team-section-note">See the <a href="#arena-policies">Arena Policies</a> for information on privacy, contributions, and community conduct.</p>
        </div>
      </section>
    </article>
  </div>
`;
