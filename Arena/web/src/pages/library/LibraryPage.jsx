import { useMemo } from "react";
import { api } from "../../lib/api.js";
import { useCoreLinks } from "../../lib/arena.jsx";
import { openLibrary, outsideLinks, parseAddress } from "../../lib/library.js";
import { useLoad } from "../../lib/useLoad.js";
import LibraryHead from "./LibraryHead.jsx";
import FilePage from "./FilePage.jsx";
import FileTree from "./FileTree.jsx";
import { FolderPage, HomePage } from "./Folder.jsx";
import { LibraryContext } from "./library.jsx";

function Place({ library, at }) {
  const file = library.files.get(at.path);
  if (file) return <FilePage key={file.path} file={file} at={at} />;
  if (!at.path) return <HomePage />;
  const folder = library.folders.get(at.path);
  if (folder) return <FolderPage folder={folder} />;
  return <p>The library has no file called <code>{at.path}</code>. <a href="#library">See all of it</a></p>;
}

// The library's code: its files, and one file or folder of them. The address says which (lib/library.js).
export default function LibraryPage({ route }) {
  const { data, failed } = useLoad("code", () => api("/api/code"));
  const { core, mirror } = useCoreLinks();
  const library = useMemo(() => (data?.commit ? openLibrary(data) : null), [data]);
  const shared = useMemo(() => ({ library, links: outsideLinks({ core, mirror }) }), [library, core, mirror]);
  const at = parseAddress(route.argument);
  if (!library) {
    const words = data || failed ? "The library's code couldn't be loaded. Try again in a moment." : "Loading the library…";
    return <section data-view="library"><h1 className="view-title">Library</h1><p className="muted" role="status">{words}</p></section>;
  }
  return (
    <LibraryContext value={shared}>
      <section data-view="library" className={at.path ? "code-page code-page--inside" : "code-page"}>
        <LibraryHead />
        {library.error && <p className="notice" role="status">{library.error}</p>}
        <div className="code-layout">
          <FileTree path={at.path} />
          <div className="code-main"><Place library={library} at={at} /></div>
        </div>
      </section>
    </LibraryContext>
  );
}
