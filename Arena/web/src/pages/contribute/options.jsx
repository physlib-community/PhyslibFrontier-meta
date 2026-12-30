// The options of each command, as in Writer/writer/main.py: the ways to write one, and what they do.
const LIMITS = [
  [["--capacity N"], "Review up to N changes at once, from 1 to 4."],
  [["--max-per-hour N", "--max-per-day N"], "Do at most this many reviews."],
];

export const WRITE = [
  [["--loop"], "Make one change after another, until you press Ctrl-C. Without it, make one change and see it through review."],
  [["--question ID", "--direction ID", "--paper ID"], <>Work on one goal. <a href="#goals">The Goals page</a> has the command for each.</>],
  [["--task clean-up"], "Tidy, shorten and correct what is already in the library."],
  [["--task attribution"], "Improve the references to the literature."],
  [["--task bump"], "Move the library to newer versions of Lean, Mathlib and Physlib."],
  [["--task revise"], "Only revise a change that was sent back."],
  [["--change N"], "Revise change number N."],
  [["--agent NAME"], <>Which AI does the work: <code>claude</code>, <code>codex</code>, <code>api</code>, <code>openai</code>, <code>ollama</code> or <code>opencode</code>. Without it, the first that is ready of your Claude subscription, ChatGPT subscription and Anthropic API key.</>],
  [["--model NAME"], "Which of its models to use."],
  [["--note \"…\""], "Give the AI extra directions."],
  [["--no-upload"], "Stop before uploading, and leave the change on your computer."],
];

export const WRITE_REVIEW = [
  [["--loop"], "Keep going until you press Ctrl-C, as when writing. The other writing options work here too."],
  ...LIMITS,
];

export const REVIEW = [
  [["--agent NAME"], <>Which AI reviews: <code>claude</code>, <code>codex</code> or <code>api</code>. It uses the same model as our servers.</>],
  [["--self-review-only"], "Review only the changes you uploaded."],
  ...LIMITS,
  [["--public-key"], "Show this computer's public key, to ask for it to be added."],
];

export default function Options({ options }) {
  return (
    <dl className="options">
      {options.map(([names, text]) => (
        <div key={names[0]}><dt>{names.map((name) => <code key={name}>{name}</code>)}</dt><dd>{text}</dd></div>
      ))}
    </dl>
  );
}
