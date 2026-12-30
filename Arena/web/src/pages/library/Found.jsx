import { useEffect, useMemo, useState } from "react";
import { api } from "../../lib/api.js";
import { address, baseName, number, parents, search } from "../../lib/library.js";
import { useLibrary } from "./library.jsx";

const SHOWN = 15;   // of each kind

// The files whose text has the words, which the backend looks for once the reader stops typing. Null until then.
function useMentions(query) {
  const [found, setFound] = useState(null);
  useEffect(() => {
    let live = true;
    const timer = setTimeout(async () => {
      const answer = await api(`/api/code/search?q=${encodeURIComponent(query)}`).catch(() => ({ paths: [], count: 0 }));
      if (live) setFound({ query, ...answer });
    }, 250);
    return () => { live = false; clearTimeout(timer); };
  }, [query]);
  return found?.query === query ? found : null;
}

function Group({ title, items, row, count = items.length }) {
  if (!items.length) return null;
  return (
    <>
      <h3>{title} <span>{number(count)}</span></h3>
      <ul>
        {items.slice(0, SHOWN).map(row).map(({ href, name, where }) => (
          <li key={href}><a href={href}><span className="found-name">{name}</span><span className="found-where">{where}</span></a></li>
        ))}
      </ul>
    </>
  );
}

const nameRow = ({ path, full, kind }) => {
  const parts = full.split(".");
  return { href: address(path, full), name: parts.pop(), where: [kind, parts.join(".")].filter(Boolean).join(" · ") };
};
const fileRow = ({ path, title }) => ({ href: address(path), name: baseName(path), where: title || parents(path).pop() });

// What matches the words: results by name, files by name and title, and files that have them in their text.
export default function Found({ query }) {
  const { library } = useLibrary();
  const { names, files } = useMemo(() => search(library, query), [library, query]);
  const mentions = useMentions(query);
  const mentioned = (mentions?.paths || []).map((path) => library.files.get(path)).filter((file) => file && !files.includes(file));
  // The backend counts every file with the words, but names only the first of them.
  const count = mentions?.count > mentions?.paths.length ? mentions.count : mentioned.length;
  if (!names.length && !files.length && !mentioned.length) {
    return <p className="muted" role="status">{mentions ? "Nothing in the library matches that." : "Searching…"}</p>;
  }
  return (
    <div className="found">
      <Group title="Results and definitions" items={names} row={nameRow} />
      <Group title="Files" items={files} row={fileRow} />
      <Group title="Mentioned in" items={mentioned} row={fileRow} count={count} />
    </div>
  );
}
