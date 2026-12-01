# Arena design and CSS

[The Arena beta](https://physcode.org/arena/) shares Physlib's typography, colors, and editorial layout. Goals and Activity use Arena's workspace layout. Use the existing header and footer in [`public/index.html`](public/index.html) for both.

## Shared styles

| File | Use |
| --- | --- |
| [`public/physlib-theme.css`](public/physlib-theme.css) | Shared fonts, light and dark tokens, base typography and forms, page frames, navigation type, buttons, filter chips, tags, and pager arrows. Use `--font-sans` and `--mono` for type, `--foreground` and `--muted` for text, `--accent` for interaction, and `--background`, `--surface`, `--surface-secondary`, and `--border` for surfaces and dividers. |
| [`public/styles.css`](public/styles.css) | Imports the shared theme. Owns the Arena header, footer, workspace, and feature layout. Scope layout adjustments to the view that needs them. |
| [`public/physlib-navbar.js`](public/physlib-navbar.js) | Applies the selected theme to the document. Use the existing switch in the shared header. |

Use `site-nav-type` for navigation text and `button` for actions. Use `button--secondary` for entry, proposal, and copy actions. It uses Physlib’s Get Involved treatment with accent text on a neutral surface. `primary` is the high-emphasis confirmation style. Use `site-tag` for status labels and `filter-chip` for selectable filters. [Physlib Get Involved](https://physlib.io/get-involved)

## Start a page

Use the About pattern for articles, diagrams, and tables. Wrap the body in `prose-physlib`, with `page-section-editorial` for sections and `page-editorial-table` around a wide table. See [About](public/index.html#L49) for the optional desktop table of contents and the Project Priorities cost-table treatment.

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

## Add filters or page through results

Use one labeled row per filter group. The rows wrap independently and stay visible together. Update `aria-pressed` on the buttons when the filter changes. Give abbreviated labels an accessible full name, as on the Goals folder chips.

```html
<div class="site-filter-bar">
  <div class="site-filter-row" role="group" aria-label="Goal type">
    <button class="filter-chip" type="button" aria-pressed="false">open problems</button>
  </div>
  <div class="site-filter-row" role="group" aria-label="Physlib folders">
    <button class="filter-chip" type="button" aria-pressed="false">optics</button>
  </div>
</div>
```

Use `site-arrow` to paginate results, with the shared icon already declared in `index.html`. Follow the Goals or Recent Contributions pager for the handlers. Point `aria-controls` at the results list, disable buttons at the ends, and update the live page count.

```html
<nav aria-label="Result pages">
  <button class="site-arrow" type="button" data-reverse aria-label="Previous page" aria-controls="results" disabled>
    <svg aria-hidden="true" focusable="false"><use href="#site-chevron-right"/></svg>
  </button>
  <span aria-live="polite">Page 1 of 3</span>
  <button class="site-arrow" type="button" aria-label="Next page" aria-controls="results">
    <svg aria-hidden="true" focusable="false"><use href="#site-chevron-right"/></svg>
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
| [Physics & Prompts Newsfeed](https://physicsandprompts.com/news/) | Filter groups and wrapping chip rows | `PhysicsAndPrompts/templates/includes/field_filters.html`, `PhysicsAndPrompts/static/css/site.css` (`.field-filters`, `.field-scroller`) |

The non-vendored source paths are relative to the ProjectTheoria checkout. Arena's shared stylesheet contains the rules it uses.

## Before review

- Compare the reference and the Arena change in both themes at phone and desktop widths.
- Check long labels and verify that both filter groups wrap in place. Confirm a chip toggles its pressed state and changes the results.
- Tab through links, chips, and pagers. Check visible focus, accessible arrow names, disabled ends, and the page count after paging.
- Open direct links and use browser back and forward. Verify the active navigation link and that each visible page has one title.
- If a served stylesheet changes, update its version query where it is loaded, then reload and confirm the changed stylesheet is the one the browser received.

Goals uses the Physics & Prompts group selector. Place the active chip panel above the row of `site-filter-tabs` radio labels and the comment sort. Keep one panel visible. Switching groups preserves selected chips. On phones the active chips scroll horizontally.
