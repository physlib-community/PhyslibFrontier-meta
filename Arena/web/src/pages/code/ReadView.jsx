import { useLayoutEffect, useMemo } from "react";
import { LIBRARY, address, count } from "../../lib/library.js";
import { parseMarkdown } from "../../lib/markdown.js";
import LeanCode from "../../ui/LeanCode.jsx";
import Markdown from "../../ui/Markdown.jsx";
import Declaration, { kindName } from "./Declaration.jsx";
import { FileLink, Name, useLibrary } from "./library.jsx";

const TITLE = /^#\s[^\n]*\n?/;

// The file's imports, and a list of what it declares.
function Extras({ path, blocks }) {
  const imports = blocks.filter(({ type }) => type === "import");
  const declared = blocks.filter(({ type, name }) => type === "declaration" && name);
  return (
    <div className="read-extras">
      {imports.length > 0 && (
        <details>
          <summary>{count(imports.length, "import")}</summary>
          <ul>{imports.map(({ module, at }) => <li key={at}>{module.startsWith(`${LIBRARY}.`) ? <Name>{module}</Name> : <code>{module}</code>}</li>)}</ul>
        </details>
      )}
      {declared.length > 1 && (
        <details>
          <summary>Everything declared here ({declared.length})</summary>
          <ul>{declared.map(({ name, full, kind, at }) => <li key={at}><a href={address(path, full)}><code>{name}</code></a> <span className="muted">{kindName(kind)}</span></li>)}</ul>
        </details>
      )}
    </div>
  );
}

function Block({ block, path, name, line, contents }) {
  if (block.type === "text") return <Markdown {...line} contents={contents}>{block.text}</Markdown>;
  if (block.type === "code") return <LeanCode className="read-code">{block.text}</LeanCode>;
  if (block.type === "declaration") return <Declaration path={path} block={block} picked={Boolean(name) && block.full === name} line={line} />;
  return null;
}

function LeanFile({ path, blocks, line, ...rest }) {
  // A file's opening text often lists its sections, and those lines go to them.
  const contents = useMemo(() => ({ href: address(path, "read"), headings: new Set(blocks.filter(({ type }) => type === "text")
    .flatMap(({ text }) => parseMarkdown(text)).filter(({ type }) => type === "heading").map(({ text }) => text)) }), [path, blocks]);
  // The imports and the list of names go under the title, if the file starts with one.
  const first = blocks.find(({ type }) => type === "text");
  const title = TITLE.exec(first?.text || "")?.[0] || "";
  const shown = (block) => (block === first ? { ...block, text: block.text.slice(title.length) } : block);
  return (
    <>
      {title && <Markdown {...line} contents={contents}>{title}</Markdown>}
      <Extras path={path} blocks={blocks} />
      {blocks.map((block, index) => <Block key={index} block={shown(block)} path={path} line={line} contents={contents} {...rest} />)}
    </>
  );
}

// A file set out to be read: a Markdown file as it is meant to look, or a Lean file's explanations,
// statements and folded proofs. `name` is the result to go to.
export default function ReadView({ file: { path, text, blocks }, name }) {
  const { links } = useLibrary();
  useLayoutEffect(() => {
    if (name) document.getElementById(`d-${name}`)?.scrollIntoView({ block: "start" });
  }, [path, name]);
  const line = { base: links.file(path), math: true, Code: Name, Link: FileLink };
  return (
    <div className="md read">
      {blocks ? <LeanFile path={path} blocks={blocks} name={name} line={line} /> : <Markdown {...line}>{text}</Markdown>}
    </div>
  );
}
