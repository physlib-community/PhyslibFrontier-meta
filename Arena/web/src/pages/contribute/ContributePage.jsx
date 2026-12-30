import { useEffect } from "react";
import { arrive } from "../../lib/anchors.js";
import Method from "./Method.jsx";
import Physics from "./Physics.jsx";
import UseMyAI from "./UseMyAI.jsx";

const AIMS = [
  { name: "ai", title: "Use my AI to help formalize physics", text: "Write new results or review them, with a subscription, an API key or a local model.", Path: UseMyAI },
  { name: "physics", title: "Bring my physics to the library", text: "Ask a question, add a paper or suggest a direction, for AI to work on.", Path: Physics },
  { name: "method", title: "Help improve the autoformalization of physics", text: "Work with others, openly, on how AI writes and checks physics in Lean.", Path: Method },
];
// The addresses of the pages this one replaced, and of the form, which is opened from Physics.
const FROM_VIEW = { writer: "ai", propose: "physics", submit: "physics" };

// What the reader wants to do (#contribute/<aim>), then the ways to do it.
export default function ContributePage({ route }) {
  const name = FROM_VIEW[route.view] || route.argument;
  const aim = AIMS.find((entry) => entry.name === name);
  useEffect(arrive, []);
  return (
    <section data-view="contribute" className="contribute" aria-labelledby="contribute-title">
      <h1 id="contribute-title" className="view-title">Contribute</h1>
      <fieldset className="ask">
        <legend>What do you want to do?</legend>
        <div className="ask-options">
          {AIMS.map(({ name: value, title, text }) => (
            <label key={value}>
              <input type="radio" name="aim" value={value} checked={aim?.name === value} onChange={() => window.location.replace(`#contribute/${value}`)} />
              <strong>{title}</strong><span>{text}</span>
            </label>
          ))}
        </div>
      </fieldset>
      {aim ? <div className="path"><aim.Path /></div> : <p className="unsure">New here? <a href="#about">How the Arena works</a></p>}
    </section>
  );
}
