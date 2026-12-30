import { useMemo } from "react";
import { parseInline, parseMarkdown } from "../lib/markdown.js";
import LeanCode from "./LeanCode.jsx";
import MathText from "./MathText.jsx";
import { ExternalLink, PlaceLink } from "./links.jsx";

// `Code` and `Link` are what shows a name in backticks and a link, for a page that shows them its own way.
function Piece({ piece, ...line }) {
  const { math, Code = "code", Link = ExternalLink } = line;
  const words = math ? <MathText>{piece.text}</MathText> : piece.text;
  if (piece.type === "code") return <Code>{piece.text}</Code>;
  if (piece.type === "bold") return <strong>{piece.pieces.map((inner, index) => <Piece key={index} piece={inner} {...line} />)}</strong>;
  if (piece.type === "link") return <Link href={piece.href}>{words}</Link>;
  return words;
}

// One line of Markdown: text with `code`, **bold** and links. Maths is typeset only if asked for.
export function Inline({ children, base, ...line }) {
  return parseInline(children || "", base).map((piece, index) => <Piece key={index} piece={piece} {...line} />);
}

// The id of the place a heading's text names.
const placeOf = (text) => `s-${text.replace(/[^\p{L}\p{N}]+/gu, "-").toLowerCase()}`;

function ItemText({ text, contents, ...line }) {
  // Names in it are not links of their own, since it is one.
  if (contents?.headings.has(text)) return <PlaceLink href={contents.href} place={placeOf(text)}><Inline {...line} Code="code">{text}</Inline></PlaceLink>;
  return <Inline {...line}>{text}</Inline>;
}

function List({ block, ...line }) {
  const Tag = block.ordered ? "ol" : "ul";
  return (
    <Tag className={`md-list${block.nested ? " md-sublist" : ""}`} start={block.start}>
      {block.items.map((item, index) => (
        <li key={index}>
          <ItemText {...line} text={item.text} />
          {item.children.map((child, at) => (child.type === "list" ? <List key={at} block={child} {...line} />
            : <p key={at} className="md-item-paragraph"><Inline {...line}>{child.text}</Inline></p>))}
        </li>
      ))}
    </Tag>
  );
}

function Table({ rows, ...line }) {
  return (
    <table className="md-table">
      <tbody>
        {rows.map((cells, row) => {
          const Cell = row ? "td" : "th";
          return <tr key={row}>{cells.map((cell, index) => <Cell key={index}><Inline {...line}>{cell}</Inline></Cell>)}</tr>;
        })}
      </tbody>
    </table>
  );
}

function Block({ block, ...line }) {
  if (block.type === "rule") return <hr />;
  if (block.type === "code") {
    if (/^lean4?$/.test(block.language)) return <LeanCode className="md-code">{block.text}</LeanCode>;
    return <pre className="md-code"><code>{block.text}</code></pre>;
  }
  if (block.type === "table") return <Table rows={block.rows} {...line} />;
  if (block.type === "list") return <List block={block} {...line} />;
  const Tag = { heading: `h${block.level}`, quote: "blockquote", paragraph: "p" }[block.type];
  const id = line.contents && block.type === "heading" ? placeOf(block.text) : undefined;
  return <Tag id={id}><Inline {...line}>{block.text}</Inline></Tag>;
}

// A Markdown file. `base` is its own address, which its relative links start from. With `contents`,
// { headings: a set of heading texts, href: the page's address }, a list item that is one of them goes to it.
export default function Markdown({ children, ...line }) {
  const blocks = useMemo(() => parseMarkdown(children || ""), [children]);
  return blocks.map((block, index) => <Block key={index} block={block} {...line} />);
}
