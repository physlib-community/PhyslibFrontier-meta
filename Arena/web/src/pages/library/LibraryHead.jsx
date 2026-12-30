import { useEffect, useRef } from "react";
import { useCoreLinks } from "../../lib/arena.jsx";
import { day, megabytes, number } from "../../lib/library.js";
import { META } from "../../site/links.js";
import CopyButton from "../../ui/CopyButton.jsx";
import { ExternalLink } from "../../ui/links.jsx";
import { useLibrary } from "./library.jsx";

// Closes an open menu on a click elsewhere, or Escape.
function useClosing(menu) {
  useEffect(() => {
    const onClick = (event) => { if (!menu.current.contains(event.target)) menu.current.open = false; };
    const onKey = (event) => {
      if (event.key !== "Escape" || !menu.current.open) return;
      menu.current.open = false;
      menu.current.querySelector("summary").focus();
    };
    document.addEventListener("click", onClick);
    document.addEventListener("keydown", onKey);
    return () => { document.removeEventListener("click", onClick); document.removeEventListener("keydown", onKey); };
  }, [menu]);
}

function Download() {
  const { library: { download }, links } = useLibrary();
  const menu = useRef(null);
  useClosing(menu);
  const unpacked = `${megabytes(download.unpacked)} unpacked`;
  return (
    <details className="download" ref={menu}>
      <summary className="button primary">Download · {unpacked}</summary>
      <div className="download-menu">
        <a href={links.archive}>
          <strong>Download as .tar.gz</strong>
          <span className="sub">All of main: {download.packed ? `${megabytes(download.packed)}, ` : ""}{unpacked}</span>
        </a>
        <div>
          <strong>Or clone it with git</strong>
          <p className="download-clone"><code>{links.clone}</code><CopyButton text={links.clone} /></p>
        </div>
      </div>
    </details>
  );
}

// What the library holds, in numbers. What isn't known is left out.
function Stats({ stats }) {
  const shown = [["Lemmas and theorems", stats.results], ["Definitions", stats.definitions], ["Unfinished proofs", stats.unfinished],
    ["Lean files", stats.files], ["Lines", stats.lines], ["Changes merged", stats.changes]]
    .filter(([, n]) => n !== null).map(([label, n]) => [label, number(n)]);
  if (stats.updated) shown.push(["Last updated", day(stats.updated)]);
  return <dl className="code-stats">{shown.map(([label, value]) => <div key={label}><dt>{label}</dt><dd>{value}</dd></div>)}</dl>;
}

export default function LibraryHead() {
  const { library, links } = useLibrary();
  const { mirror } = useCoreLinks();
  return (
    <header>
      <div className="code-head">
        <div>
          <h1 className="view-title">Library</h1>
          <p className="code-lead">PhyslibFrontier: all the Lean code written so far, checked and merged.</p>
        </div>
        <Download />
      </div>
      <Stats stats={library.stats} />
      <p className="code-outside">
        Also on <ExternalLink href={links.files}>Gerrit</ExternalLink> and the <ExternalLink href={mirror}>GitHub mirror</ExternalLink>.{" "}
        The Arena and its tools are <ExternalLink href={META}>separate code</ExternalLink>.
      </p>
    </header>
  );
}
