import { createRoot } from "react-dom/client";
import RoadmapViewer from "./components/roadmap/RoadmapViewer";
import { NativeFilesystem } from "./native-filesystem";
import { docModules, renamed, folders } from "./official-paths.json";
import type { FrontierGoal } from "./components/roadmap/layout";
import "./embed.css";

const references = Object.assign(Object.fromEntries(docModules.map(path => [path, `/docs/${path}.html`])), renamed);
type Options = {
  sidebar?: "filesystem" | false;
  dataUrl?: string;
  onSubject?: (subject: string | null) => void;
  frontier?: FrontierGoal[];
};

export function mountLiteralGlobe(container: HTMLElement, { sidebar = false, onSubject, dataUrl, frontier }: Options = {}) {
  const root = createRoot(container);
  let selected = "";

  function reportSelection() {
    const view = container.querySelector<HTMLElement>("[data-zoom-field]");
    const field = view?.dataset.zoomField || "";
    if (field !== selected) {
      selected = field;
      onSubject?.(field || null);
    }
  }

  const observer = new MutationObserver(reportSelection);
  observer.observe(container, { childList: true, subtree: true, attributes: true, attributeFilter: ["data-zoom-field"] });

  function render(goals?: FrontierGoal[]) {
    root.render(<div className="literal-physlib-globe">
      {sidebar === "filesystem" && <NativeFilesystem />}
      <div className="literal-physlib-map"><RoadmapViewer referencePaths={references} folderPaths={folders} dataUrl={dataUrl} frontier={goals}/></div>
    </div>);
  }
  render(frontier);
  return {
    /** Replace the Frontier layer when Arena's goals or checkpoints change. */
    setFrontier: render,
    unmount() {
      observer.disconnect();
      root.unmount();
    },
  };
}

export function mountLiteralFilesystem(container: HTMLElement) {
  const root = createRoot(container);
  root.render(<div className="literal-physlib-files-only"><NativeFilesystem /></div>);
  return () => root.unmount();
}
