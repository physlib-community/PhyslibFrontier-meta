import { createRoot } from "react-dom/client";
import RoadmapViewer, { type NewDeclarations } from "./components/roadmap/RoadmapViewer";
import type { DeclarationDates } from "./components/roadmap/layout";
import { NativeFilesystem } from "./native-filesystem";
import { docModules, renamed, folders } from "./official-paths.json";
import "./embed.css";

const references = Object.assign(Object.fromEntries(docModules.map(path => [path, `/docs/${path}.html`])), renamed);
type Event = { date?: string; declarations?: Record<string, string[]> };
type Options = {
  sidebar?: "filesystem" | false;
  dataUrl?: string;
  onSubject?: (subject: string | null) => void;
};

function* evidence(events: readonly Event[] | null | undefined) {
  for (const { date, declarations } of events ?? []) {
    const time = Date.parse(date ?? "");
    for (const [file, names] of Object.entries(declarations ?? {})) {
      if (!Array.isArray(names)) continue;
      for (const name of names) if (typeof name === "string" && name) yield { file, name, time };
    }
  }
}

function datesFor(events?: readonly Event[]): DeclarationDates | undefined {
  const files = new Map<string, Map<string, number>>();
  for (const { file, name, time } of evidence(events)) {
    if (!Number.isFinite(time)) continue;
    const dated = files.get(file) ?? new Map<string, number>();
    dated.set(name, Math.min(dated.get(name) ?? time, time));
    files.set(file, dated);
  }
  return files.size ? files : undefined;
}

function declarationsFor(events: readonly Event[] | null, dates?: DeclarationDates): NewDeclarations | undefined {
  const files = new Map<string, Set<string>>();
  for (const { file, name, time } of evidence(events)) {
    const first = dates?.get(file)?.get(name);
    if (first !== undefined && Number.isFinite(time) && first !== time) continue;
    const names = files.get(file) ?? new Set<string>();
    names.add(name);
    files.set(file, names);
  }
  return files.size ? files : undefined;
}

export function mountLiteralGlobe(container: HTMLElement, { sidebar = false, onSubject, dataUrl }: Options = {}) {
  const root = createRoot(container);
  let selected = "";
  let previousHistory: readonly Event[] | undefined;
  let dates: DeclarationDates | undefined;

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

  function render(additions?: NewDeclarations, future?: NewDeclarations) {
    root.render(<div className="literal-physlib-globe">
      {sidebar === "filesystem" && <NativeFilesystem />}
      <div className="literal-physlib-map"><RoadmapViewer referencePaths={references} folderPaths={folders} dataUrl={dataUrl} additions={additions} future={future} dates={dates}/></div>
    </div>);
  }
  render();
  return {
    setActivity(events: readonly Event[] | null, futureEvents: readonly Event[] = [], historyEvents?: readonly Event[]) {
      if (previousHistory !== historyEvents) {
        previousHistory = historyEvents;
        dates = datesFor(historyEvents);
      }
      render(declarationsFor(events, dates), declarationsFor(futureEvents, dates));
    },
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
