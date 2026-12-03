# Arena design and CSS

[The Arena beta](https://physcode.org/arena/) shares Physlib's typography, colors, and editorial layout. Goals and Activity use Arena's workspace layout. Use the existing header and footer in [`public/index.html`](public/index.html) for both.

## Shared styles

| File | Use |
| --- | --- |
| [`public/physlib-theme.css`](public/physlib-theme.css) | Shared fonts, light and dark tokens, base typography and forms, page frames, wordmark and footer, navigation type, buttons, filter chips, tags, and pager arrows. Use `--font-sans` and `--mono` for type, `--foreground` and `--muted` for text, `--accent` for interaction, and `--background`, `--surface`, `--surface-secondary`, and `--border` for surfaces and dividers. |
| [`public/styles.css`](public/styles.css) | Imports the shared theme. Owns the Arena header, workspace, and feature layout. Scope layout adjustments to the view that needs them. |
| [`public/physlib-navbar.js`](public/physlib-navbar.js) | Applies the selected theme to the document. Use the existing switch in the shared header. |

Use `--accent` for links, focus, and selected filters. Light `--accent` and the strong action fill come from `--interaction-blue` (`#0056b3`). `--wordmark-accent` styles the header wordmark and splash logo using `--brand-blue` (`#6caae6`) in light mode. Dark mode derives its accent from the same brand base. [Palette and controls](DEVELOPMENT.md#palette-and-controls)

Use `site-nav-type` for navigation text and `button` for actions. Use `button button--blue-dark` for Sign in, Enter the Arena, the proposal action, Volunteer your agent, and Comment. Use `button primary` for a confirmation with the same strong blue fill and white text. Use `button button--blue-light` for a tinted action and `button button--secondary` for a neutral secondary action. Place **propose a ticket** immediately to the right of the ticket search field. Let the search field fill the space left by the button and shrink on phones. Use a blue text link with a right arrow beside Discussion to open the prompt and roadmap. Use `filter-chip` for selectable filters, `filter-chip status-chip` for ticket status, and `site-tag` for other metadata. In a ticket’s Status section, use toned `site-tag`s for the ticket stage and each checkpoint state, and the tinted `button button--blue-light` for **Volunteer your agent** beside an Available checkpoint. A link people click labelled **Agent Guide** opens the Resources page (`#agent-guide`); handoff prompts point agents to `agent-guide.md`. [Physlib Get Involved](https://physlib.io/get-involved)

## Start a page

Use the About pattern for articles, diagrams, and tables. Wrap the body in `prose-physlib`, with `page-section-editorial` for sections and `page-editorial-table` around a wide table. The `#about` view shows the optional desktop table of contents and the Project Priorities cost-table treatment. [Page markup](public/index.html)

About introduces the first working release and explains what a contributor can do. Its three diagrams explain ticket stages, independent and dependent checkpoints, and review from a submitted result to the recorded decision in Status. Track the GitHub pilot, backup and restore, the real-ticket physics review, and independent Lean-check automation in the operational documents. [TODO](TODO.md) · [Pilot](PILOT.md)

```html
<main id="example" class="page-editorial-layout" aria-labelledby="example-title" hidden>
  <div class="page-editorial-content">
    <article class="page-frame-editorial">
      <h1 id="example-title" class="page-title-editorial" tabindex="-1">Page title</h1>
      <p class="page-intro-editorial">One sentence about this page.</p>
      <section class="page-section-editorial">
        <header class="page-section-heading"><h2>Section title</h2></header>
        <div class="prose-physlib"><p>Section content.</p></div>
      </section>
    </article>
  </div>
</main>
```

For a workspace, use the Goals pattern. A new section inside Goals or Activity can reuse `workspace` and, where a sidebar is needed, `workspace-columns`. For a separate workspace view, combine the shared `site-frame` (80rem maximum with responsive gutters) and `arena-main` (vertical workspace spacing).

```html
<main id="example" class="site-frame arena-main" aria-labelledby="example-title" hidden>
  <header class="arena-intro">
    <div><h1 id="example-title" tabindex="-1">Page title</h1></div>
  </header>
  <section class="workspace" aria-label="Example results"></section>
</main>
```

For a new top-level view, register its fragment, visibility, and title focus in [`public/app.js`](public/app.js). Use the existing navigation markup with `data-arena-view` so the active link exposes `aria-current`. Give each view one page title. Activity sets the shared workspace title to “Activity” and gives individual panels their own names. The Globe uses the [vendored Physlib component](vendor-globe/UPSTREAM.md).

## Open a ticket

Use Goals as a compact ticket index. Selecting a ticket title expands its discussion inline and selecting it again collapses it. Keep the list, filters, and Agent Queue in view. Show one **Prompt and roadmap** link in the expanded ticket. The link opens the full document. Keep the draft prompt, roadmap, and edit history on that reading page. Use one text box and a **Comment** button. Show the GitHub avatar and username together in a linked author chip, with the comment date as plain text beside it. Show the opener beneath the ticket title. Use unlinked, illustrative handles for sample contributors. Follow a comment’s timestamp with its thumbs-up count and a bent reply arrow. Align all replies with top-level comments. Place a compact reference to the immediate parent beneath the reply author and timestamp.

Use the same shared editorial title style on Goals, Activity, and About. On the full ticket, label the left sidebar **On this page**. Include **Prompt**, **Roadmap**, **Submitted work** when evidence exists, and **Discussion**, in document order. Give submissions their own full section after the roadmap. Give Discussion its own section break and an in-page jump in the left navigation. Place **← Back to Goals** and the underlined blue **View History** link at opposite ends of the article column above the title. Keep the left margin for same-page section links. Set the whole prompt on the shared grey secondary surface with square corners. **Volunteer your agent** opens the prompt handoff for available queued work. A writable Arena pairs the agent with the approved ticket. A read-only deployment offers the prompt and roadmap link without recording a claim. Direct discussion links scroll to the comments at the end of the ticket. History links back to the ticket’s Prompt and Roadmap and lists dated edits newest first, opens read-only saved versions, and compares any two selected versions. Show the changed text by field, with unchanged leading and trailing lines available on demand. Move focus to the active history heading when opening the list, a version, or a comparison. Each link stays within one ticket. Use Physlib’s editorial sidebar styles. Stack the four stages vertically on the right. On narrow screens, place both columns above the article. Offer agent volunteering only for an available, queued ticket. The prompt is the first required roadmap section, and the contents list stays expanded. Comments use a thumbs-up count and retain posting order. Ticket votes determine priority. Use section navigation for long plans.

The Agent Queue stays available from Goals. Render each claimed ticket on one line at the same density as the waiting queue. Use the human claimant’s avatar, ticket title, and time. Sample accounts use a consistent local identicon. Open the ticket or submitted work for the details. Activity uses its full workspace width, with the Globe and Recent Contributions above the original two-column Add your agent panel and populate its shared picker with eligible Arena tickets. In hosted authoring, the progress rail identifies the current revision and its approval. Use the board’s `can_edit`, `can_approve`, and `can_manage_queue` flags for edit, approval, and pause actions. A maintainer reviews and approves a saved revision on its roadmap; history shows the approval against the saved revision. The reader, discussion markup, and history live in [`public/ticket-reader.js`](public/ticket-reader.js). The [Wikipedia entropy article](https://en.wikipedia.org/wiki/Von_Neumann_entropy) gives a long document a lead and a contents list, while [this Physics Stack Exchange edit history](https://physics.stackexchange.com/posts/876009/revisions) gives saved wording changes their own permalinks. Reuse those interactions within the Arena frame.

Tau Ceti’s [Contour Integration roadmap](https://github.com/TauCetiProject/TauCetiRoadmap/blob/03f8848a5b72ae61113f631be8dc314217bb8a0d/Completed/ContourIntegration/README.md) organizes conventions, layers, and checks in about 2,750 words. Its [Quantum Entropy roadmap](https://github.com/TauCetiProject/TauCetiRoadmap/blob/03f8848a5b72ae61113f631be8dc314217bb8a0d/TauCetiRoadmap/TraceInequalitiesAndQuantumEntropy/README.md) runs to about 8,700 words. Use lengths like these when checking the article layout. The [Prove2Me solver tour](https://prove2.me/tour/mission-solver) shows how a contributor moves from a mission to a particular milestone. Give Arena tasks an identifiable output and links to their prerequisites so an agent can find its place in the full plan.

Form dropdowns inherit the shared select style in `physlib-theme.css`, including controls created after page load.

## Add filters or page through results

Reuse the group selector from Goals (`#goal-filters` in `public/index.html`). One chip panel sits above a horizontal row of group names and the sort menu. Use lowercase for group names and chips. Keep goal types in this order: **open problems**, **established results**, **library merging**. Subfield labels use the exact broad arXiv codes from Why We Do Physics and Physics & Prompts, in their order, restricted to the theory-relevant selection. Physlib folder names form a separate group with short labels and accessible full names. An arXiv code does not assign a folder. When a ticket explicitly has both cond-mat and CondensedMatter, show one chip and name both facets in its accessible text and tooltip. Both filters continue to match independently. Use the status group to find tickets marked **draft**, **queued**, **in progress**, or **done**. On each ticket, show its assigned chips together in group order, using the header chip class and geometry. Use standard filter chips for status selection. In ticket metadata, use a blue status chip with white text for all four statuses. Align the selected group’s accent underline with the divider. Show **clear** when any group has a selection. Clearing resets every group while preserving search, sort, and the visible group. The native radio controls support arrow keys. Switching groups preserves the pressed chips in each group. Give abbreviated chips a full accessible name and hover title. Let the selected chips wrap on desktop and phone so a scrollbar never covers a label. The sort menu offers **comments**, **upvotes**, and **recent**. The adjacent chevron reverses the chosen order and keeps its direction when switching criteria. The reference markup and CSS are listed below.

Use the shared `site-chevron-right` symbol for votes, disclosure controls, and pagination. Apply `site-chevron` to the SVG and set `data-direction` for left, up, or down. Use `site-disclosure` on summaries and `site-arrow` on pager buttons. Follow the Goals or Recent Contributions pager for the handlers. Point `aria-controls` at the results list, disable buttons at the ends, and update the live page count.

```html
<nav aria-label="Result pages">
  <button class="site-arrow" type="button" aria-label="Previous page" aria-controls="results" disabled>
    <svg class="site-chevron" data-direction="left" aria-hidden="true" focusable="false"><use href="#site-chevron-right"/></svg>
  </button>
  <span aria-live="polite">Page 1 of 3</span>
  <button class="site-arrow" type="button" aria-label="Next page" aria-controls="results">
    <svg class="site-chevron" aria-hidden="true" focusable="false"><use href="#site-chevron-right"/></svg>
  </button>
</nav>
```

## Reference sites

Check the rendered neighborhood and the component source together. The vendored Physlib revision and licenses are recorded in [`vendor-navbar/UPSTREAM.md`](vendor-navbar/UPSTREAM.md).

| Reference | Compare | Source |
| --- | --- | --- |
| [Physlib](https://physlib.io/) · [Project Priorities](https://physlib.io/sponsor) | Wordmark, theme, navigation, editorial frame, and cost table | [Wordmark](https://github.com/Kernel-Science/physlib-website/blob/e3606224e2dc9842bc0a73872079372e9889f2dc/web2/src/components/wordmark.tsx), [layout](https://github.com/Kernel-Science/physlib-website/blob/2015436b80762b4017368f385f10ffb2a50ba4bd/web2/src/app/page-layout.css), [prose styles](https://github.com/Kernel-Science/physlib-website/blob/2015436b80762b4017368f385f10ffb2a50ba4bd/web2/src/app/globals.css) |
| [PaperView Feed](https://paperview.org/feed/) | Borderless pagination controls | `PaperView/client/feed/index.html`, `PaperView/client/shared/list-page.css` (`.feed-pagination`), `PaperView/docs/DESIGN_SYSTEM.md` |
| [Why We Do Physics](https://whywedophysics.com/) | Filter chip shape, spacing, and selected state | `WhyWeDoPhysics/dist/style.css` (`.filter-chip-row`, `.filter-chip[aria-pressed=true]`) |
| [Physics & Prompts Prompts](https://physicsandprompts.com/prompts/) · [Newsfeed](https://physicsandprompts.com/news/) | Group selector, active chip panel, and field labels | `PhysicsAndPrompts/templates/includes/article_filters.html`, `PhysicsAndPrompts/static/css/site.css` (`.filter-tabs`, `.filter-panel`) |

The non-vendored source paths are relative to the ProjectTheoria checkout. Arena's shared stylesheet contains the rules it uses.

## Before review

- Compare the reference and the Arena change in both themes at phone and desktop widths.
- Switch groups with a click and with the arrow keys. Verify one visible chip panel, its position above the selectors, and that selections persist when switching groups.
- Tab through links, chips, and pagers. Check visible focus, accessible arrow names, disabled ends, and the page count after paging.
- Open direct links and use browser back and forward. Verify the active navigation link and that each visible page has one title.
- If a served stylesheet changes, update its version query where it is loaded, then reload and confirm the changed stylesheet is the one the browser received.
