import { api } from "../../lib/api.js";
import { address, baseName, count, day, goalOf } from "../../lib/library.js";
import { useLoad } from "../../lib/useLoad.js";
import CopyButton from "../../ui/CopyButton.jsx";
import { ExternalLink } from "../../ui/links.jsx";
import { Crumbs } from "./Folder.jsx";
import ReadView from "./ReadView.jsx";
import SourceView from "./SourceView.jsx";
import { useLibrary } from "./library.jsx";

// Hands the reader the text as a file.
function save(name, text) {
  const url = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
  Object.assign(document.createElement("a"), { href: url, download: name }).click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function Facts({ file }) {
  const { links } = useLibrary();
  const facts = [file.lines !== null && count(file.lines, "line"), file.results && count(file.results, "result"),
    file.definitions && count(file.definitions, "definition")].filter(Boolean);
  return (
    <p>
      {facts.join(" · ")}
      {file.changed && <>{facts.length > 0 && " · "}changed <ExternalLink href={links.commit(file.commit)}>{day(file.changed)}</ExternalLink></>}
    </p>
  );
}

function FileLinks({ file: { path }, at, text }) {
  const { links } = useLibrary();
  const goal = goalOf(path);
  return (
    <p className="file-links">
      {goal && <a href={goal}>Goal page</a>}
      <ExternalLink href={links.file(path, at.from)}>Gerrit</ExternalLink>
      <ExternalLink href={links.mirrorFile(path, at.from, at.to)}>GitHub</ExternalLink>
      <ExternalLink href={links.history(path)}>History</ExternalLink>
      {typeof text === "string" && <>
        <CopyButton text={text} label="Copy file" />
        <button type="button" className="text-button" onClick={() => save(baseName(path), text)}>Download</button>
      </>}
    </p>
  );
}

function Contents({ loaded, failed, at, reading }) {
  if (!loaded) return <p className="muted" role="status">{failed ? "This file couldn't be loaded. Try opening it again." : "Loading…"}</p>;
  if (loaded.text === null) return <p>This file is too long to show here, or isn't text. Gerrit and GitHub have it.</p>;
  return reading ? <ReadView file={loaded} name={at.name} /> : <SourceView file={loaded} from={at.from} to={at.to} />;
}

// One file: its source, or, for Lean and Markdown, the same file set out to be read.
export default function FilePage({ file, at }) {
  const { path } = file;
  const { data, failed } = useLoad(`code/file:${path}`, () => api(`/api/code/file?path=${encodeURIComponent(path)}`));
  const readable = /\.(lean|md)$/.test(path);
  const reading = readable && at.read;
  return (
    <>
      <Crumbs path={path} />
      <div className="file-head">
        <h2 className="file-name">{baseName(path)}</h2>
        {readable && (
          <div className="file-views" role="group" aria-label="How to show this file">
            <a href={address(path)} aria-current={reading ? undefined : "true"}>Source</a>
            <a href={address(path, "read")} aria-current={reading ? "true" : undefined}>Read</a>
          </div>
        )}
      </div>
      <div className="file-bar"><Facts file={file} /><FileLinks file={file} at={at} text={data?.text} /></div>
      <Contents loaded={data} failed={failed} at={at} reading={reading} />
    </>
  );
}
