import { memo, useCallback, useLayoutEffect, useMemo, useRef } from "react";
import { address, lineRange, linesOf } from "../../lib/library.js";

const HEADER = 88;   // what the page's header covers, and a little more

// One line. It is an element of its own, so that later a comment can be put under it.
const Row = memo(function Row({ n, pieces, path, picked, onPick }) {
  return (
    <div className={picked ? "row picked" : "row"} id={`L${n}`}>
      <a className="row-number" href={address(path, n)} aria-label={`Line ${n}`} onClick={(event) => onPick(event, n)}>{n}</a>
      <code>{pieces.map(({ text, kind }, index) => (kind ? <span key={index} className={`lean-${kind}`}>{text}</span> : text))}</code>
    </div>
  );
});

// A file's lines. Choosing a number picks that line, and another with Shift picks all between.
export default function SourceView({ file: { path, text }, from, to }) {
  const lines = useMemo(() => linesOf(text, path.endsWith(".lean")), [text, path]);
  const start = useRef(from);
  const onPick = useCallback((event, n) => {
    if (!event.shiftKey || !start.current) {
      start.current = n;
      return;
    }
    event.preventDefault();
    window.location.hash = address(path, lineRange(Math.min(start.current, n), Math.max(start.current, n)));
  }, [path]);
  useLayoutEffect(() => {
    const target = from && document.getElementById(`L${from}`);
    if (!target) return;
    const { top, bottom } = target.getBoundingClientRect();
    if (top < HEADER || bottom > window.innerHeight) target.scrollIntoView({ block: "center" });
  }, [path, from, to]);
  return (
    <div className="source" role="region" aria-label="Source" tabIndex={0}>
      {lines.map((pieces, index) => <Row key={index} n={index + 1} pieces={pieces} path={path} picked={index + 1 >= from && index < to} onPick={onPick} />)}
    </div>
  );
}
