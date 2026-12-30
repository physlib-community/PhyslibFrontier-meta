import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { LIBRARY, address, baseName, parents } from "../../lib/library.js";
import SearchBox from "../../ui/SearchBox.jsx";
import Found from "./Found.jsx";
import { useLibrary } from "./library.jsx";

const WIDE = "(min-width: 901px)";

function Branch({ folder, depth, ...tree }) {
  const { path, opened, toggle } = tree;
  const indent = { "--depth": depth };
  const current = (it) => (it.path === path ? "page" : undefined);
  return (
    <ul>
      {folder.folders.map((inner) => {
        const open = opened.has(inner.path);
        return (
          <li key={inner.path}>
            <div className="tree-row" style={indent}>
              <button type="button" className="tree-toggle" aria-expanded={open} aria-label={`${open ? "Close" : "Open"} ${inner.name}`} onClick={() => toggle(inner.path)}>›</button>
              <a href={address(inner.path)} aria-current={current(inner)} onClick={() => { if (current(inner)) toggle(inner.path); }}>{inner.name}</a>
            </div>
            {open && <Branch folder={inner} depth={depth + 1} {...tree} />}
          </li>
        );
      })}
      {folder.files.map((file) => (
        <li key={file.path}>
          <div className="tree-row tree-file" style={indent}><a href={address(file.path)} aria-current={current(file)}>{baseName(file.path)}</a></div>
        </li>
      ))}
    </ul>
  );
}

// On a wide screen the files are always beside the page. On a phone they fold away, and again on going to one.
function useFolding(path) {
  const [wide, setWide] = useState(() => window.matchMedia(WIDE).matches);
  const [open, setOpen] = useState(false);
  const [last, setLast] = useState(path);
  if (last !== path) { setLast(path); setOpen(false); }
  useEffect(() => {
    const screen = window.matchMedia(WIDE);
    const follow = () => { setWide(screen.matches); setOpen(false); };
    screen.addEventListener("change", follow);
    return () => screen.removeEventListener("change", follow);
  }, []);
  // The page opens and closes it, not the browser, so that both agree.
  const onSummary = (event) => { event.preventDefault(); setOpen(!open); };
  return [wide || open, onSummary];
}

// The folders that are open: those the reader opened, and those that lead to where they are.
function useOpened(path) {
  const leading = (to) => [...parents(to), to];
  const [opened, setOpened] = useState(() => new Set([LIBRARY, ...leading(path)]));
  const [last, setLast] = useState(path);
  if (last !== path) { setLast(path); setOpened(new Set([...opened, ...leading(path)])); }
  const toggle = (folder) => setOpened((was) => {
    const next = new Set(was);
    if (!next.delete(folder)) next.add(folder);
    return next;
  });
  return [opened, toggle];
}

export default function FileTree({ path }) {
  const { library } = useLibrary();
  const [query, setQuery] = useState("");
  const [open, onSummary] = useFolding(path);
  const [opened, toggle] = useOpened(path);
  const box = useRef(null);
  const words = query.trim();
  const searching = words.length > 1;
  useLayoutEffect(() => {
    const current = box.current.querySelector("[aria-current]");
    if (!searching) box.current.scrollTop = current ? Math.max(0, current.offsetTop - box.current.clientHeight / 2) : 0;
  }, [path, searching, open]);
  return (
    <details className="browse" open={open}>
      <summary onClick={onSummary}>Browse and search the files</summary>
      <SearchBox label="Find a file or result" value={query} onChange={setQuery} />
      <nav className="tree" aria-label="The library's files" ref={box}>
        {searching ? <Found query={words} /> : <Branch folder={library.folders.get("")} depth={0} path={path} opened={opened} toggle={toggle} />}
      </nav>
    </details>
  );
}
