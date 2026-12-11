# AI code review

The code review checks a change against the contribution handbook, **one page at a time**. Each page gets its own AI reviewer, which sees only the change, its task, [`Prompt.md`](Prompt.md) and that one page. It answers pass or fail and, on a fail, lists every point the author must change to pass that page. The change passes the code review only if **every** page passes. One failing page gives Code-Review −1, and the message lists the points for each failing page.

## The pages

The pages are [Physlib's contribution handbook](https://github.com/leanprover-community/physlib/tree/master/docs/ContributionHandbook), downloaded with a sparse checkout and refreshed daily, with the pages in [`handbook/`](handbook) laid over them:

- A page in `handbook/` with the **same file name** as a Physlib page **replaces** it.
- An **empty** page in `handbook/` **removes** the Physlib page of that name, for a page that doesn't apply to PhyslibFrontier.
- Any **other** page in `handbook/` is **added**.

| Page | Where it comes from |
| --- | --- |
| `Basic.md`, `CodeSafety.md`, `Documentation.md`, `Organization.md`, `Proofs.md`, `References.md`, `Scope.md` | Physlib |
| [`CopyrightAndAuthors.md`](handbook/CopyrightAndAuthors.md) | PhyslibFrontier, replacing Physlib's: copyright and authors are always "Physlib Frontier Contributors" |
| [`Task.md`](handbook/Task.md) | PhyslibFrontier only: the change names a task, makes real progress on it, and changes only what the task needs |
| [`Statement.md`](handbook/Statement.md) | PhyslibFrontier only: for a goal, the Lean states what the goal asks, and `Basic.md` claims only what is proved |
| [`Direction.md`](handbook/Direction.md) | PhyslibFrontier only: for a direction, the change does what the direction asks without changing what any result means |

## Prompt.md

[`Prompt.md`](Prompt.md) is given to every page's reviewer. It only says how to judge: strictly, against the reviewer's own page, and only on what the change adds or modifies. The rules themselves, including where PhyslibFrontier differs from Physlib, belong in the handbook pages, so to change a rule, override its page in `handbook/`.

## Cost

Each page is a separate model call, so a review costs roughly one call per page. The change is sent with prompt caching: the first page's call stores it, and the other pages, which run in parallel (`max_parallel` in `reviewer.toml`), reuse it at a fraction of the price.
