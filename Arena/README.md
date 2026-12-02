## The front end code for the Arena.

Imported with its existing API in `backend/`. Goals lists Arena tickets. Contributors can propose a task, discuss its prompt and roadmap, and vote. See [workflow design](WORKFLOW_DESIGN.md) for the diagram-driven direction and remaining review/execution work. See [source revisions and local setup](SOURCE_REVISIONS.md).

# PhyslibArena

The front end for the PhyslibArena

Goals shows the Physlib task catalogue and Agent Queue. Activity shows the Physlib Globe, its timeline, and recent contributions. The page and all assets needed to render it live in `public/`. [Hosted beta](https://physcode.org/arena/)

**PhyslibARENA** returns to the splash page. The header links to Goals, Activity, and About. Existing Goal and Activity deep links still work. The former example link opens the real harmonic oscillator issue when it is on the board.

## Run locally

Check out this repository and `PhyslibArena_goals` next to each other. From this checkout, run the backend with Python 3.10 or later and the public assets mounted alongside it.

```sh
python3 ../PhyslibArena_goals/server.py --frontend-dir public
```

Open [http://127.0.0.1:8876/](http://127.0.0.1:8876/). The backend creates fresh local state. Goals and Activity read public Physlib and GitHub data, so the initial feeds can take a few seconds. For read-only review, add `--public-read-only --public-origin https://arena.example.invalid`. [Backend setup](https://github.com/physlib-community/PhyslibArena_goals)

Filter Goals by goal type or physics subject. Open a real task to read its prompt and discussion. Queued tasks provide a copyable brief and a link to claims and progress. About describes the proposed workflow, diagrams, and pilot estimates. [Joseph Tooby-Smith's process sketch](https://leanprover.zulipchat.com/#narrow/channel/479953-Physlib/topic/PhyslibOracle.3F/near/644183807)

## Shared styles

Add Arena views inside the existing header and footer in [`public/index.html`](public/index.html). Load [`styles.css`](public/styles.css), which imports [`physlib-theme.css`](public/physlib-theme.css). The theme is the common source for typography, color, buttons, filters, arrows, and page frames. See the [design guide](DESIGN.md) for markup examples and the review checklist.

| Use | Reuse |
| --- | --- |
| Editorial pages | `page-editorial-layout`, `page-frame-editorial`, and `page-title-editorial` from About. [Physlib Project Priorities](https://physlib.io/sponsor) |
| Navigation and actions | `site-nav-type` for navigation text, `button` for controls, and `button--blue-dark` for sign-in and entry, and `button--secondary` for proposal and copy actions. [Physlib Get Involved](https://physlib.io/get-involved) |
| Filter groups | `site-filter-bar`, `site-filter-tabs` to select one `site-filter-row` group, and `filter-chip` buttons with `aria-pressed`. [Physics & Prompts Newsfeed](https://physicsandprompts.com/news/) · [Why We Do Physics](https://whywedophysics.com/) |
| Pagination | `site-arrow` with the shared `site-chevron-right` SVG symbol. Use `data-reverse` for the left direction and an accessible label on the button. [PaperView Feed](https://paperview.org/feed/) |

Before editing a shared control, compare the reference site’s rendered CSS and source. Verify new views in both themes, at phone and desktop widths, and with keyboard navigation.

## Hosting

Serve `public/` as static files and route `/api/*`, `/auth/github/*`, and `/briefs/*` to the goals backend on the same public origin. The browser uses these relative paths for session cookies and copied agent handoffs. If the site is mounted at `/arena/`, strip that prefix for the backend and configure its callback and cookies for `/arena/`.

The goals backend owns persistent goal, vote, session, and claim state. The Arena frontend presents those records. The planned `PhyslibArena_agents` runner and `PhyslibArena_CLI` can use the backend's claim and reporting endpoints. PhyslibX library changes and their AI review are separate from Arena goal moderation.

## Attribution

The Goals board follows [Joseph Tooby-Smith's mockup](https://leanprover.zulipchat.com/#narrow/channel/479953-Physlib/topic/PhyslibOracle.3F/near/644046072). PolyMarkov supplied SQLite vote uniqueness, TheoryBench supplied idempotent voting semantics, AlphaBot supplied the goal handoff and activity reference, and [pequalnp](https://pequalnp.com/) supplied the one-click agent entry point.

The Arena adapts the Physlib site's footer, theme, and Globe. See the [footer and theme provenance](vendor-navbar/UPSTREAM.md), [Globe provenance and build instructions](vendor-globe/UPSTREAM.md), and [Geist font license](public/fonts/OFL.txt).

### Read-only roadmap preview

The [worked ticket preview](https://physcode.org/arena/roadmap-preview/#goals) has
a separate sample board. Its three tickets, discussions and example agent report
illustrate prompt edits and draft roadmaps. Each ticket has a [discussion page](https://physcode.org/arena/#goal-preview-amps) and a [roadmap article](https://physcode.org/arena/#roadmap/preview-amps) with section links. To run it locally, from the repository
root with Node and Python 3.11:

```sh
node --input-type=module -e "import {previewRoadmaps} from './Arena/public/preview-roadmaps.js'; console.log(JSON.stringify(previewRoadmaps))" | python3.11 Arena/preview/seed.py Arena/backend/.local/roadmap-preview
python3.11 Arena/backend/server.py --frontend-dir Arena/public --port 8878 --database Arena/backend/.local/roadmap-preview/board.sqlite3 --public-read-only --public-origin https://arena.example.invalid
```
