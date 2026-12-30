import { Fragment } from "react";
import { LIBRARY, address, baseName, count, day, filesIn, goalOf, inWords, number, parents, total } from "../../lib/library.js";
import { ExternalLink } from "../../ui/links.jsx";
import { useLibrary } from "./library.jsx";

// What each kind of goal's folder holds.
const GOALS = {
  Questions: "Physics questions and the evidence answering them",
  Directions: "Physics to formalize",
  Papers: "Research papers linked to Lean",
};

// The folders a file or folder is in, each a link.
export function Crumbs({ path }) {
  return (
    <nav className="crumbs" aria-label="Where this is">
      <a href="#code">The code</a>
      {parents(path).map((folder) => <Fragment key={folder}><span aria-hidden="true">/</span><a href={address(folder)}>{baseName(folder)}</a></Fragment>)}
      <span aria-hidden="true">/</span><span aria-current="page">{baseName(path)}</span>
    </nav>
  );
}

const folderRow = (folder, label = `${folder.name}/`) => {
  const held = total(filesIn(folder));
  return { ...held, path: folder.path, label, sub: GOALS[folder.path] || count(held.files, "file") };
};
const fileRow = (file) => ({ ...file, label: baseName(file.path), sub: file.title });

function Listing({ rows }) {
  return (
    <table className="code-table">
      <thead><tr><th scope="col">Name</th><th scope="col">Results</th><th scope="col">Definitions</th><th scope="col">Last changed</th></tr></thead>
      <tbody>
        {rows.map((row) => (
          <tr key={row.path}>
            <td><a href={address(row.path)}>{row.label}</a>{row.sub && <span className="sub">{row.sub}</span>}</td>
            <td>{row.results ? number(row.results) : "–"}</td>
            <td>{row.definitions ? number(row.definitions) : "–"}</td>
            <td>{row.changed ? day(row.changed) : "–"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

export function FolderPage({ folder }) {
  const { links } = useLibrary();
  const held = total(filesIn(folder));
  const goal = goalOf(folder.path);
  const facts = [count(held.files, "file"), held.results && count(held.results, "result"), held.definitions && count(held.definitions, "definition")];
  return (
    <>
      <Crumbs path={folder.path} />
      <div className="file-head"><h2>{folder.path === LIBRARY ? "The library" : inWords(folder.name)}</h2></div>
      <div className="file-bar">
        <p>{facts.filter(Boolean).join(" · ")}</p>
        <p className="file-links">
          {goal && <a href={goal}>Goal page</a>}
          <ExternalLink href={links.file(folder.path)}>Gerrit</ExternalLink>
          <ExternalLink href={links.mirrorFolder(folder.path)}>GitHub</ExternalLink>
        </p>
      </div>
      <Listing rows={[...folder.folders.map((inner) => folderRow(inner)), ...folder.files.map(fileRow)]} />
    </>
  );
}

function Short({ title, rows }) {
  if (!rows.length) return null;
  return (
    <>
      <h2 className="code-heading">{title}</h2>
      <ul className="code-short">{rows.map(({ path, label, sub }) => <li key={path}><a href={address(path)}>{label}</a><span className="sub">{sub}</span></li>)}</ul>
    </>
  );
}

// Before a file is chosen: the library's fields, what changed last, and the goals' folders.
export function HomePage() {
  const { library } = useLibrary();
  const own = library.folders.get(LIBRARY);
  const recent = (own ? filesIn(own) : []).filter(({ changed }) => changed).sort((a, b) => b.changed - a.changed).slice(0, 6);
  const goals = Object.keys(GOALS).filter((path) => library.folders.has(path));
  return (
    <>
      <h2 className="code-heading">The library, by field</h2>
      <Listing rows={(own?.folders || []).map((folder) => folderRow(folder, inWords(folder.name)))} />
      <Short title="Changed most recently" rows={recent.map(({ path, title, changed }) => ({ path, label: title || baseName(path), sub: `${path.replace(`${LIBRARY}/`, "")} · ${day(changed)}` }))} />
      <Short title="Goals kept with the code" rows={goals.map((path) => ({ path, label: path, sub: GOALS[path] }))} />
    </>
  );
}
