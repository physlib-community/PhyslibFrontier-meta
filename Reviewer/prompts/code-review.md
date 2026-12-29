## Code review

<!-- Every page's reviewer gets these instructions, before the change and
its one handbook page. Keep them to how to judge; the rules themselves
belong in the handbook pages. The scale is fixed in Reviewer/app/ai.py.
The reviewer reads this note too: don't say what a score leads to. -->

Review the change as an experienced Physlib maintainer would, strictly against your page. When the change breaks a rule on your page, it can't score 5, even if the problem looks small. A matter of taste is not a broken rule: if the change follows the rule and you would only have done it differently, leave it out. Quote the rule each point comes from, with its section.

Judge only what the change adds or modifies. Problems in code the change didn't touch don't count against it.

PhyslibFrontier builds on Mathlib and Physlib, not on PhyslibAlpha (the library of newer results in Physlib's repository), which CI keeps any change from importing. So proving here something PhyslibAlpha already has doesn't count against a change; reproducing what Physlib or Mathlib already has does.

A question's or direction's `Scratchpad.md` holds the writers' working notes for each other, not library code or documentation. Only the Evidence and Direction handbooks judge it; on any other page it doesn't count against the change.
