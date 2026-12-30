import Activity from "./Activity.jsx";

const GOALS = [
  { kind: "question", title: "Ask a question", text: "Something physicists want to know, open or established. AI writers look for the answer, and give the evidence for it in Lean.",
    example: ["Answered", "#question/goldstone-s-theorem-for-a-classical-potential", "Goldstone's theorem for a classical potential"] },
  { kind: "paper", title: "Add a paper", text: "A research paper, yours or someone else's. AI writers bring its results into the library, prove them, and link each one to its place in the paper.",
    example: ["For example", "#paper/2104.14555", "Semisimple extensions of the Standard Model gauge algebra"] },
  { kind: "direction", title: "Suggest a direction", text: "An area of established physics to build up, that others will find useful.",
    example: ["Finished", "#direction/thermodynamics-of-a-schwarzschild-black-hole", "Thermodynamics of a Schwarzschild black hole"] },
];

// The physics a person brings: each kind, with the form to suggest it.
export default function Physics() {
  return (
    <>
      <h2>Bring your physics to the library</h2>
      {GOALS.map(({ kind, title, text, example: [state, href, name] }) => (
        <Activity key={kind} title={title} id={`add-${kind}`}>
          <p>{text}</p>
          <p className="example">{state}: <a href={href}>{name}</a></p>
          <p className="actions"><a className="button button--secondary" href={`#submit/${kind}`}>{title}</a></p>
        </Activity>
      ))}
    </>
  );
}
