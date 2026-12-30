import { DISCUSSION, META, metaFolder } from "../../site/links.js";
import { ExternalLink } from "../../ui/links.jsx";
import Activity from "./Activity.jsx";

const PARTS = [
  ["Reviewer/handbooks", "The handbooks", "The rules a change must follow. Add one when you see the same mistake twice."],
  ["Writer/prompts", "The writer's instructions", "What the AI is told before it works on each kind of goal."],
  ["Reviewer/CI-scripts", "The automatic checks", "Anything a script can decide, on every change."],
  ["Reviewer/prompts", "The reviewer's instructions", "How the AI judges a change, and what the security check blocks."],
  ["Arena", "This website", "Its pages, and how goals are proposed."],
];

// Working on how the AI writes and checks physics, rather than on the physics.
export default function Method() {
  return (
    <>
      <h2>Improve how AI formalizes physics</h2>
      <Activity title="Change how it works" id="change-it">
        <p>Everything that writes and checks the physics is in one open repository, PhyslibFrontier-meta. Suggest a change to any of it with a pull request.</p>
        <p className="actions"><ExternalLink className="button primary" href={META}>Open PhyslibFrontier-meta on GitHub ↗</ExternalLink></p>
        <dl className="guide-facts">
          {PARTS.map(([folder, name, text]) => <div key={folder}><dt><ExternalLink href={metaFolder(folder)}>{name}</ExternalLink></dt><dd>{text}</dd></div>)}
        </dl>
        <p><a href="#behaviour">How each part behaves</a>, situation by situation.</p>
      </Activity>
      <Activity title="Join the discussion" id="discuss">
        <p>What to try next is discussed openly on the Lean Zulip. Say hello, or tell us what you think is going wrong.</p>
        <p className="actions"><ExternalLink className="button button--secondary" href={DISCUSSION}>Open the discussion ↗</ExternalLink></p>
      </Activity>
      <Activity title="See what the AI gets wrong" id="see-logs">
        <p>Every change keeps its log: what the writer did, how each review scored it, and why it was sent back. Patterns in these are the best guide to what to improve.</p>
        <p className="actions"><a className="button button--secondary" href="#workflow">Look through the changes</a></p>
      </Activity>
      <Activity title="Report a problem" id="report">
        <p>If something is broken or unclear, open an issue. You don't need to know how to fix it.</p>
        <p><ExternalLink href={`${META}/issues/new`}>Report a problem ↗</ExternalLink></p>
      </Activity>
    </>
  );
}
