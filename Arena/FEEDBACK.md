# Physlib Arena feedback

Send Arena feedback through the **Arena TODO and feedback editor** chat or to an Arena maintainer through an existing project channel. Include the page or ticket link, what you expected, and what happened. For a bug, add the steps to reproduce, the environment (production or local), and your role if it matters. A cropped screenshot can help with layout issues. Leave credentials, private messages, and personal contact details out of the record.

The named editor chat owns intake, deduplication, and updates to the [TODO](TODO.md). For each report, confirm the behavior where possible, add or link one action in the TODO, and record the priority and acceptance check. Give workflow blockers, incorrect Status or provenance, and release gates first priority. Mark observations as reported, verified locally, or observed on production, and include the date and a reproducible link or check when available.

The Arena maintainer owns release decisions and can reassign implementation. When intake changes hands, pass along unresolved reports, their TODO links, and the latest verification. For the current build, the initiating chat owns final integration and the build referee reviews the candidate against the recorded criteria.

## December 2, 2026 intake

| Report | Follow-up |
| --- | --- |
| Status needs a clearer hierarchy. A prior accepted result can read like the outcome of a currently queued revision. | [Status and sample provenance](TODO.md#status-and-sample-provenance) |
| While sample data is in use, the lower-right Prototype warning should be the only sample indicator on every page. Restore sample Recent Contributions when the library is unconfigured. Keep examples and artifacts in seed data, and make sure controls and agent prompts work on writable sample boards. | Activity and the warning verified locally on desktop and phone. Both handoffs passed in a disposable clone of the seeded board. [Status and sample provenance](TODO.md#status-and-sample-provenance) |
| About should match the real Physlib font, paragraph justification, text weights, and blue accents, with useful diagrams restored in that style. The landing hero also looks too tall. | [About and homepage](TODO.md#about-and-homepage) |
| Goals opened slightly scrolled. Goals, Activity, and About should start at the top with matching heading height and position. | Verified locally in Chrome on desktop and phone in both themes. [About and homepage](TODO.md#about-and-homepage) |
| The Wilson-line question moved down 4 px when its Goals card expanded. | Fixed and verified locally in Chrome. The gap from title to question is 8 px both before and after expansion at 1440 and 390 px. |
| Confirm actual production sign-in and exercise the Arena through submission and review. Make evidence awaiting a decision easy for the eligible maintainer to find. | [Maintainer review and release](TODO.md#maintainer-review-and-release) |
