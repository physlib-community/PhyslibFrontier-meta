# Develop Physlib Arena

[Run locally](#run-locally) · [Test the checkout](#test-the-checkout) · [CSS ownership and cascade](#css-ownership-and-cascade) · [Component contracts](#component-contracts) · [Review a UI change](#review-a-ui-change)

## Run locally

Run these commands in Bash or Zsh from the **PhyslibFrontier-meta** repository root. The server and portable agent client use Python 3.10 or later and the standard library. Use Node.js 22.7 or later for the fixture and JavaScript tests. The server serves browser ES modules directly from `Arena/public/`.

### Writable loopback server

```sh
arena_dev_state=$(mktemp -d)
python3 -B Arena/backend/server.py --frontend-dir Arena/public --port 8876 \
  --database "$arena_dev_state/board.sqlite3"
```

The server creates its databases and caches beside the supplied database path. Default loopback mode supports local writes without GitHub sign-in. Choose a different `--port` if the default is occupied. Open the [Arena](http://127.0.0.1:8876/), [health endpoint](http://127.0.0.1:8876/healthz), or [board API](http://127.0.0.1:8876/api/board).

### Worked-ticket fixture

```sh
(
  set -o pipefail
  arena_sample_state=$(mktemp -d) || exit 1
  node --input-type=module -e "import { previewRoadmaps } from './Arena/public/preview-roadmaps.js'; console.log(JSON.stringify(previewRoadmaps))" \
    | python3 -B Arena/preview/seed.py "$arena_sample_state/sample" || exit 1
  python3 -B Arena/backend/server.py --frontend-dir Arena/public --port 8878 \
    --database "$arena_sample_state/sample/board.sqlite3" \
    --public-read-only --public-origin https://arena.example.invalid
)
```

The seeder creates a new directory with a sample board and worker activity. Keep the server running while checking a [ticket discussion](http://127.0.0.1:8878/#goal-preview-amps), its [roadmap](http://127.0.0.1:8878/#roadmap/preview-amps), and [Activity](http://127.0.0.1:8878/#activity). The Globe's reference map and optional upstream feeds use published sources. Use the smoke harness for a self-contained HTTP test.

## Test the checkout

```sh
python3 -B -m unittest discover -s Arena/backend/tests
node --test Arena/tests/*.test.mjs
python3 -B -m unittest discover -s Arena/tests
python3 -B -m unittest discover -s Arena/preview
python3 -B -m unittest discover -s Arena/ops
python3 -B Arena/ops/smoke.py
```

The Python tests cover the backend, portable agent client, preview fixture, and operator tools. Set `ARENA_TEST_LEAN` to an installed Lean binary to include the two Lean-backed operator tests. Smoke uses temporary SQLite and loopback HTTP to check assets, local writes, the hosted workflow with synthetic sessions, and backup and restore. [Backend runbook](backend/README.md)

With the fixture running, use Chrome and the Node `playwright` package for these browser checks. For a Playwright installation outside the checkout, set `NODE_PATH` to the directory containing the `playwright` package.

```sh
node Arena/tests/page-layout.cjs http://127.0.0.1:8878/ preview-amps
node Arena/tests/activity-prs.cjs http://127.0.0.1:8878/
node Arena/tests/agent-panel.cjs http://127.0.0.1:8878/
```

## CSS ownership and cascade

| Change | Owner |
| --- | --- |
| Palette, Geist fonts, typography, page frames, forms, shared controls, editorial defaults, and footer styles | [physlib-theme.css](public/physlib-theme.css) |
| Arena shell, Goals and Activity workspaces, ticket reader, and dialog layout | [styles.css](public/styles.css) |
| Team or splash layout | [arena-team.css](public/arena-team.css), [home-studies.css](public/home-studies.css), [splash-waves.css](public/splash-waves.css), and [splash-ripple.css](public/splash-ripple.css) |
| Physlib footer markup and shadow boundary | Footer template in [index.html](public/index.html) |
| Globe internals and published Docs pane | [Globe source and bundle instructions](vendor-globe/UPSTREAM.md) |

[index.html](public/index.html) links `styles.css` first. Its `@import` loads the shared theme before Arena layout rules. Team and splash sheets follow, then the generated Globe bundle. The footer template links `physlib-theme.css` inside its declarative shadow root, where it uses the same `site-frame`, `site-wordmark`, `site-wordmark-lib`, and `label-mono` classes. The footer inherits custom properties through its shadow host from the root `data-theme` set by [physlib-navbar.js](public/physlib-navbar.js). When changing the shared theme, update its version in both the document import and the shadow-root link.

### Palette and controls

- `--interaction-blue` is `#0056b3`. It supplies light-theme `--accent` for links, focus, and selected filters, and `--action-strong` in both themes. Use `--accent-tint` for tinted surfaces and `--accent-foreground` for text on accent fills.
- `--brand-blue` is `#6caae6`, the previous header wordmark and splash title paint measured over white in Chromium. Use `--wordmark-accent` for brand lettering. Dark `--accent` mixes 70% brand blue with white, and `--night-background` derives its hue from the interaction base. Use the semantic tokens for theme-specific contrast.
- Interface text uses the type scale `--text-2xs` (11px), `--text-xs` (12px), `--text-sm` (13px), and `--text-base` (14px). Controls use `--radius`. Every card surface (guide cards, About diagrams, panels, Team cards, disclosures) takes its radius, fill, and shadow from `--card-radius`, `--card-surface`, and `--card-shadow` through the grouped card rule at the top of `styles.css`; add `site-card` to new markup. Menus use `--shadow-popover`.
- Use `--foreground` and `--muted` for text, `--background`, `--surface`, and `--surface-secondary` for fills, and `--border` for separators. Use `--font-sans` and `--mono` for type.
- Start an ordinary action with `class="button"`. Its shared minimum height is 34px, rising to 36px at 700px and below. Use `class="button button--blue-dark"` for a strong action such as Sign in or Volunteer your agent, or `class="button primary"` for a strong confirmation. Both use `--action-strong`, `--action-strong-foreground`, `--action-strong-border`, and `--action-strong-hover`. Use `button button--blue-light` for a tinted action and `button button--secondary` for a neutral secondary action.
- Use `<button class="filter-chip" type="button" aria-pressed="false">hep-th</button>` for a filter and update `aria-pressed` on selection. For a native checkbox or radio, put the `filter-chip` span immediately after the input inside its label. Both pressed and checked fills use `--accent`. Use `class="filter-chip filter-clear-chip"` for a reset button, `class="filter-chip status-chip"` for the display-only blue ticket status, and `site-tag` for other metadata. Use `site-arrow` for pager buttons and rotate the shared chevron with `data-direction="left"` on the SVG.

The pinned Globe, its embedded Docs pane, and the pre-rendered Globe artwork use upstream styles and chart colors, including `#91c1e4`. The retained compiled `physlib-navbar.css` carries upstream blues `#0485f7` and `#0a72d6` for provenance. Arena’s footer uses the shared theme. [Globe provenance](vendor-globe/UPSTREAM.md) · [Navbar and theme provenance](vendor-navbar/UPSTREAM.md) · [MathJax provenance](public/vendor/mathjax/README.md)

The standalone Library SVG loads as an image and has its own CSS. Its Physlib region fill is the rounded sRGB value of `--study-physlib` (`#91bfec`), which also paints the Library and Atlas legends. Its text uses the rounded interaction-blue shade `#002248`. Update both the image and legends when changing that palette. The splash canvas reads the computed `color` set to `--accent` in its feature stylesheet. [Library study SVG](public/home-library.svg) · [Splash canvas](public/splash-ripple.js)

## Component contracts

| Extend or replace | Start here | Preserve at the boundary |
| --- | --- | --- |
| Navigation and page composition | [index.html](public/index.html) and [app.js](public/app.js) | Fragment deep links, `data-arena-view`, active navigation, and heading focus. The app composes views, owns board state, refreshes data, and handles sign-in prompts. [Design guide](DESIGN.md) |
| Ticket reading, discussion, editing, and evidence | [ticket-reader.js](public/ticket-reader.js), [ticket-discussion.js](public/ticket-discussion.js), [roadmap-editor.js](public/roadmap-editor.js), [ticket-results.js](public/ticket-results.js) | The reader resolves ticket and history fragments and works with saved revisions. Discussion and evidence retain their IDs, parent or attempt references, and capability flags. Roadmap editing round-trips Markdown. |
| GitHub-linked issue panel | [github-issue-panel.js](public/github-issue-panel.js) | `createGitHubIssuePanel(workspace, …)` owns issue reads through `/api/issue-detail` and the prompt and comment UI for `/api/issue-write`. The app supplies `request`, access and view context, and callbacks for lifecycle changes, prompt saves, and follow-up drafting. Keep `promptMarkup`, `panelMarkup`, `refresh`, and the prompt, assignee, lifecycle, and PR lookups available to the board. |
| Activity and the reference map | [globe.js](public/globe.js) and [Globe mount API](vendor-globe/UPSTREAM.md) | The Arena adapter reads `/api/activity` and lists `library.pulls` under **Recent Activity**, one row per contributor. The backend fills `library.pulls` from the configured GitHub library, or from the Core server's changes when no library is configured, and sets each row's `author`. The adapter does not list the feed's `events` and never substitutes sample pull requests. It reads `/api/board` to mark planned and claimed checkpoints on the map. A reference map replacement reports folder selections to the adapter. |
| Ticket Status | [ticket-results.js](public/ticket-results.js) | Each checkpoint row shows one state: Available, Blocked, Claimed, Submitted, Changes requested, or Accepted. The API reports `available`, `blocked`, `in-progress`, `pending-review`, and `accepted`; Changes requested is an `available` checkpoint whose latest attempt on the current revision was returned or reopened. Only an `available` checkpoint carries **Volunteer your agent**. |
| Worker handoffs, Agent Queue panel, and clients | [workers-ui.js](public/workers-ui.js), [issue-picker.js](public/issue-picker.js), and [arena-agent.py](public/arena-agent.py) | Browser invitations use the session. The portable client uses the private credentials returned by Arena. The two handoffs, `draftHandoff` and `connectionBrief`, are short prompts that name the ticket and the claim and send the agent to [agent-guide.md](public/agent-guide.md), the single home of the drafting rules, roadmap schema, checkpoint standard, pre-upload checks and submit steps. Do not restate those rules in a handoff. Handoff URLs use the public site address from `<meta name="arena-url">` in `index.html`, not the page's own address. Maintain the revision and checkpoint selection and the corresponding brief. [Agent workflow](AGENT_WORKFLOW.md) |
| Contributor profile and review queues | [arena-profile.js](public/arena-profile.js) and [arena_profile.py](backend/arena_profile.py) | The profile reads `/api/profile` for the signed-in contributor. Keep approval and evidence review entries linked to the revision or attempt that needs the maintainer's decision. |
| HTTP transport | [server.py](backend/server.py) | `ArenaHandler` translates requests and serves assets. `make_handler` binds one runtime and the HTTP settings to the handler class. Keep same-origin relative API, auth, and brief paths, capability flags, response status, and JSON error shapes. The backend runbook lists every route with its caller, request fields and response fields. [Service boundaries](backend/README.md#service-boundaries) |
| Runtime and authentication | [arena_runtime.py](backend/arena_runtime.py) and [github_auth.py](backend/github_auth.py) | `ArenaRuntime` composes stores, auth and feeds, builds board and worker payloads, and owns the assignment lock. Tests inject temporary stores or adapters, including `issue_claims` and `issue_writer`, through `make_handler`. Keep revision checks and assignment operations under the shared runtime lock. |
| Persistent tickets, assignments, and issues | [board.py](backend/board.py), [workers.py](backend/workers.py), [roadmap_progress.py](backend/roadmap_progress.py), and [issue_claims.py](backend/issue_claims.py) | `Board` owns tickets, revisions, votes, and discussion. `Workers` owns assignments, evidence, and decisions. Roadmap parsing supplies step totals and numbered checkpoints from saved Markdown, and holds the limits an agent's draft must meet. Issue reservations use a separate SQLite store. Keep legacy records readable and dispatch pinned to the approved revision. |
| Frontier Core | [frontier_core.py](backend/frontier_core.py) | `FrontierChanges` reads changes and their three votes from a Gerrit or GitHub Core behind one interface. Arena only reads. Keep the `Goal` and `Arena-Claim` trailers as the link from a change to its ticket and claim, and keep acceptance refused unless the claim has a merged change for the same goal. |
| Upstream and feed adapters | [task_sources.py](backend/task_sources.py), [arena_issues.py](backend/arena_issues.py), [frontier_activity.py](backend/frontier_activity.py), [github_issue_sources.py](backend/github_issue_sources.py), [github_issue_detail.py](backend/github_issue_detail.py), and [github_issue_writes.py](backend/github_issue_writes.py) | Replace upstream readers at the backend boundary while retaining normalized Arena payloads, availability and cache behavior. Optional GitHub issue writes have their own configuration and authorization. |

Browser components receive focused callbacks such as `request(path, payload)`, which uses GET when called with a path and JSON POST when called with a payload. The returned JSON drives rendering. Errors go through the existing sign-in and announcement UI. Use the board capability flags to decide which actions to display and let the backend enforce writes. Keep the API calls relative so the same browser modules work at the root or an `/arena/` mount. Each module in `public/` starts with a comment that says what it owns and what it must not know about.

When adding a public asset, register its route and media type in `STATIC` in [server.py](backend/server.py). Update the version query on the loading HTML, CSS import, or JavaScript import when changing the asset. Verify the asset from loopback with smoke. Inspect the [release builder](backend/prepare_release.py) when moving Python modules or public assets.

## Review a UI change

- Reuse the shared frame and controls. Add layout rules to the owning feature sheet and keep the current footer shadow boundary.
- Check light and dark at desktop and narrow widths. Compare the shared controls where both states appear together.
- Tab through actions and verify visible focus, accessible names, current and pressed states, disabled limits, and live pagination feedback.
- Open direct links, use browser back and forward, and confirm the visible view has a single page title. For mutations, check capability flags and exercise a disposable fixture with smoke or the relevant tests.

[Arena README](README.md) · [Design patterns](DESIGN.md) · [Backend runbook](backend/README.md)
