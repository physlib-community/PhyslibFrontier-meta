import { address, count, lineRange } from "../../lib/library.js";
import LeanCode from "../../ui/LeanCode.jsx";
import Markdown from "../../ui/Markdown.jsx";

const SHORT = 12;   // lines of a definition shown without folding
const KINDS = { "class inductive": "class", abbrev: "abbreviation", def: "definition" };
const FOLDED = { theorem: "Proof", lemma: "Proof", instance: "Construction" };

export const kindName = (kind) => KINDS[kind] || kind;

function Statement({ block: { kind, statement, body } }) {
  const lines = body ? body.split("\n").length : 0;
  if (!lines) return <LeanCode>{statement}</LeanCode>;
  if (lines <= SHORT && !FOLDED[kind]) return <LeanCode>{statement + (/^(:=|where)/.test(body) ? " " : "\n  ") + body}</LeanCode>;
  return (
    <>
      <LeanCode>{statement}</LeanCode>
      <details className="proof">
        <summary>{FOLDED[kind] || "Definition"}, {count(lines, "line")}</summary>
        <LeanCode>{body}</LeanCode>
      </details>
    </>
  );
}

// A result or definition: what it says in words, its statement, and its proof folded away.
export default function Declaration({ path, block, picked, line }) {
  const { name, full, kind, doc, at, end } = block;
  return (
    <article className={picked ? "declaration picked" : "declaration"} id={name ? `d-${full}` : undefined}>
      <div className="declaration-head">
        <span className="kind-tag">{kindName(kind)}{block.private && ", private"}</span>
        <h4>{name ? <a href={address(path, full)} title={full}>{name}</a> : "(unnamed)"}</h4>
        <a className="text-button" href={address(path, lineRange(at, end))}>{end > at ? `Lines ${at}–${end}` : `Line ${at}`}</a>
      </div>
      {doc && <div className="declaration-doc"><Markdown {...line}>{doc}</Markdown></div>}
      <Statement block={block} />
    </article>
  );
}
