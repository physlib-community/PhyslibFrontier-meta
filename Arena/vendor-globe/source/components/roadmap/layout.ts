// Modified for Physlib Arena from Kernel-Science/physlib-website (Apache-2.0).
// PhyslibFrontier is Arena's layer: one mark per roadmap checkpoint, placed in the goal's Physlib folder.
export const SOURCES = ["Physlib", "PhyslibAlpha", "PhyslibFrontier", "UnformalizedClaims"] as const;
export type Source = (typeof SOURCES)[number];
export const LABELS: Record<Source, string> = {
  Physlib: "Physlib", PhyslibAlpha: "PhyslibAlpha", PhyslibFrontier: "Frontier", UnformalizedClaims: "Unformalized",
};

export type Destination = { source: Source; href: string; label?: string };
export type Declaration = {
  name: string; source: Source; kind: string; href?: string; statement?: string; open?: boolean;
  library?: "Physlib" | "PhyslibAlpha"; sourceKind?: string; line?: number; srcs?: { title?: string; url?: string; arxiv?: string }[];
};
export type DeclarationDates = ReadonlyMap<string, ReadonlyMap<string, number>>;

const pinnedModule = /^https:\/\/github\.com\/leanprover-community\/physlib\/blob\/[0-9a-f]{40}\/((?:PhyslibAlpha|Physlib|QuantumInfo)(?:\/[^?#]+)?)\.lean$/;
const declarationFiles = new WeakMap<Declaration, string | null>();

export function nativeModule(link: Destination) {
  if (link.source !== "Physlib" && link.source !== "PhyslibAlpha") return;
  return pinnedModule.exec(link.href)?.[1];
}

export function declarationFile(declaration: Declaration) {
  const cached = declarationFiles.get(declaration);
  if (cached !== undefined) return cached;
  const module = declaration.href && nativeModule({ source: declaration.source, href: declaration.href.split("#", 1)[0] });
  let file: string | null = null;
  if (module) {
    try { file = `${decodeURIComponent(module)}.lean`; } catch { /* A malformed link cannot supply a verified path. */ }
  }
  declarationFiles.set(declaration, file);
  return file;
}
export type TreeNode = {
  name: string; path: string; children?: TreeNode[]; decls?: Declaration[];
  sources?: Source[]; moduleLinks?: Destination[]; wikiPaths?: string[];
  apiMapLinks?: Destination[]; apiMapHref?: string; todoGroup?: boolean; frontierHref?: string;
};
export type MapData = { tree: TreeNode };
export type Entry = {
  node: TreeNode; kind: "folder" | "file" | "todos"; children: Entry[];
  decls: Declaration[]; results: number; weight: number; mapped: boolean; todoLibraries: Source[]; sources: Source[];
};
export type Sector = { start: number; end: number; inner: number; outer: number };
export type Dot = { x: number; y: number; radius: number; decl: Declaration; cell: Sector };
export type Tile = { plotted: boolean; entry: Entry; sector: Sector; bounds: Sector; color: string; fields: { source: Source; sector: Sector }[]; dots: Dot[]; glyphs: Partial<Record<Source, string>> };

export const pretty = (s: string) => s.replace(/([a-z])([A-Z])/g, "$1 $2").replace(/ (?:(And|Of|In|For|With|Or|the))(?= )/g, word => word.toLowerCase());
export const SUBJECT_FONT = 18;
const subjectNames: Record<string,string[]> = {
  ClassicalFieldTheory: ["Classical Fields","Class. Fields"], ClassicalMechanics: ["Classical Mechanics","CM"],
  CondensedMatter: ["Condensed Matter","Cond. Matter","CMT"], Cosmology: ["Cosmology","Cosmo"], Electromagnetism: ["Electromagnetism","EM"],
  FluidDynamics: ["Fluid Dynamics","Fluids"], LatticeQFT: ["Lattice QFT","Latt. QFT"], Mathematics: ["Mathematics","Math"],
  QFT: ["Quantum Field Theory","QFT"], QuantumInfo: ["QI"], QuantumMechanics: ["Quantum Mechanics","QM"], Relativity: ["Relativity"],
  SpaceAndTime: ["Spacetime","Space"], StatisticalMechanics: ["Statistical Mechanics","Stat Mech","Stat"], StringTheory: ["String Theory","Strings"],
  Thermodynamics: ["Thermodynamics","Thermo"],
};
export const subjectLabels = (name: string) => subjectNames[name] ?? [pretty(name)];
let labelContext: CanvasRenderingContext2D | null;
const measured = new Map<string,number>();
let labelFamily = "";
export function refreshLabelMetrics() {
  if (typeof document === "undefined") return;
  labelContext ??= document.createElement("canvas").getContext("2d");
  labelFamily = getComputedStyle(document.body).fontFamily;
  measured.clear();
}
export function labelWidth(text: string, size: number, weight: number) {
  if (!labelContext) return text.length * size * .58;
  const key = weight + " " + text;
  let width = measured.get(key);
  if (width === undefined) {
    labelContext.font = weight + " 100px " + labelFamily;
    width = labelContext.measureText(text).width / 100;
    measured.set(key,width);
  }
  return width * size;
}
const subjectWidth = (label: string) => labelWidth(label,SUBJECT_FONT,720) + SUBJECT_FONT * 1.2;
export function arcSubject(name: string, width: number) {
  return subjectLabels(name).find(label => subjectWidth(label) <= width);
}
const TAU = 2 * Math.PI;
const FRONTIER_SCALE = 12;
export function declarationVisible(d: Declaration, visible: Set<Source>) {
  return visible.has(d.source) && (d.source !== "UnformalizedClaims" || visible.has(d.library ?? "Physlib"));
}

function entries(node: TreeNode, visible: Set<Source>): Entry[] {
  const children = (node.children ?? []).flatMap(child => entries(child, visible));
  if (!node.path) return children;
  const decls = (node.decls ?? []).filter(d => declarationVisible(d,visible));
  const moduleLinks = node.moduleLinks?.filter(link => visible.has(link.source));
  const file: Entry[] = decls.length || moduleLinks?.length ? [{
    node: { ...node, moduleLinks }, kind: node.todoGroup ? "todos" : "file", children: [], decls,
    // A Frontier goal has a handful of checkpoints beside thousands of declarations, so it is drawn larger than its count.
    results: decls.length, weight: decls.length * (node.frontierHref ? FRONTIER_SCALE : 1), mapped: false,
    todoLibraries: [...new Set(decls.filter(d => d.source === "UnformalizedClaims").map(d => d.library ?? "Physlib"))],
    sources: Array.from(new Set([...decls.map(d => d.source), ...(moduleLinks ?? []).map(link => link.source)])),
  }] : [];
  // A visible TODO also keeps its own source article within reach when that
  // library's declaration markers are switched off.
  const todoMaps = new Set(children.filter(item => item.kind === "todos").map(item => item.node.apiMapHref));
  const maps = node.apiMapLinks?.filter(link => visible.has(link.source) || todoMaps.has(link.href));
  const article = maps?.[0]?.href;
  if (!children.length && !article) return file;
  const members = [...file, ...children];
  return [{
    node: { ...node, apiMapLinks: maps, apiMapHref: article },
    kind: "folder", children: members, decls: [],
    sources: Array.from(new Set([...(maps ?? []).map(link => link.source), ...members.flatMap(item => item.sources)])),
    todoLibraries: [...new Set(members.flatMap(item => item.todoLibraries))],
    results: members.reduce((n, item) => n + item.results, 0),
    weight: members.reduce((n,item) => n+item.weight,0),
    mapped: Boolean(article) || members.some(item => item.mapped),
  }];
}

export function polar(angle: number, radius: number) {
  return { x: Math.sin(angle) * radius, y: -Math.cos(angle) * radius };
}

export function arc(sector: Sector) {
  const { start, end, inner, outer } = sector;
  const a = polar(start, outer), b = polar(end, outer), c = polar(end, inner), d = polar(start, inner);
  if (end - start >= TAU - 1e-9) {
    const far = polar(start + Math.PI,outer), near = polar(start + Math.PI,inner);
    return `M${a.x} ${a.y}A${outer} ${outer} 0 1 1 ${far.x} ${far.y}A${outer} ${outer} 0 1 1 ${a.x} ${a.y}ZM${d.x} ${d.y}A${inner} ${inner} 0 1 0 ${near.x} ${near.y}A${inner} ${inner} 0 1 0 ${d.x} ${d.y}Z`;
  }
  const large = end - start > Math.PI ? 1 : 0;
  return `M${a.x} ${a.y}A${outer} ${outer} 0 ${large} 1 ${b.x} ${b.y}L${c.x} ${c.y}A${inner} ${inner} 0 ${large} 0 ${d.x} ${d.y}Z`;
}

function inset(s: Sector, gap: number): Sector {
  const radial = Math.min(gap, (s.outer - s.inner) * .08);
  const angular = Math.min(gap / s.outer, (s.end - s.start) * .08);
  return { start: s.start + angular, end: s.end - angular, inner: s.inner + radial, outer: s.outer - radial };
}

export function pointGlyph(dot: Dot) {
  const { x, y, radius: r, decl } = dot;
  if (decl.kind === "def" && decl.source !== "UnformalizedClaims") {
    // Four crossing strokes, drawn with a shared outline so the centre stays solid.
    let mark = "";
    for (let i = 0; i < 16; i++) {
      const angle = i * Math.PI / 8;
      const radius = i % 2 ? r * .38 : r * 1.28;
      // Give each spoke a flat, visible tip at overview scale.
      const spread = i % 2 ? 0 : .15;
      for (const offset of spread ? [-spread, spread] : [0]) {
        const p = polar(angle + offset, radius);
        mark += `${mark ? "L" : "M"}${(x+p.x).toFixed(2)} ${(y+p.y).toFixed(2)}`;
      }
    }
    return mark + "Z";
  }
  const circle = (radius: number) => {
    const diameter = (2 * radius).toFixed(3);
    return `M${(x-radius).toFixed(3)} ${y.toFixed(3)}a${radius} ${radius} 0 1 0 ${diameter} 0a${radius} ${radius} 0 1 0 -${diameter} 0Z`;
  };
  // Even-odd fill cuts out the centre in both themes without painting over the tile.
  // A Frontier checkpoint that is not accepted yet is a ring; an accepted one is solid.
  return decl.source === "UnformalizedClaims" || decl.open ? circle(r * 1.16) + circle(r * .65) : circle(r);
}

export function dotGrid(decls: Declaration[], s: Sector, field = s) {
  if (!decls.length) return [];
  const height = s.outer - s.inner, width = (s.end - s.start) * (s.inner + s.outer) / 2;
  const rows = Math.max(1, Math.min(decls.length, Math.round(Math.sqrt(decls.length * height / width))));
  const dots: Dot[] = [];
  for (let row = 0; row < rows; row++) {
    const start = Math.floor(row * decls.length / rows);
    const end = Math.floor((row + 1) * decls.length / rows);
    const columns = end - start;
    const ring = s.inner + (row + .5) / rows * height;
    // Checkpoint marks stay near the size of the declaration marks around them.
    const radius = Number(Math.min(decls[start]?.source === "PhyslibFrontier" ? 2 : 4.8, height / rows / 3.2, (s.end - s.start) * ring / columns / 3.2).toFixed(3));
    for (let index = start; index < end; index++) {
      const column = index - start;
      const span = s.end - s.start;
      const angle = s.start + (column + .5) / columns * span;
      const cell = {
        start: column === 0 ? field.start : s.start + column / columns * span,
        end: column + 1 === columns ? field.end : s.start + (column + 1) / columns * span,
        inner: row === 0 ? field.inner : s.inner + row / rows * height,
        outer: row + 1 === rows ? field.outer : s.inner + (row + 1) / rows * height,
      };
      dots.push({ ...polar(angle,ring), radius, decl: decls[index], cell });
    }
  }
  return dots;
}

export function mergeRowCells(cells: readonly Sector[]) {
  const runs: Sector[] = [];
  for (const cell of cells) {
    const previous = runs.at(-1);
    if (previous && previous.inner === cell.inner && previous.outer === cell.outer && previous.end === cell.start) {
      previous.end = cell.end;
    } else {
      runs.push({ ...cell });
    }
  }

  const blocks: Sector[] = [];
  const byAngles = new Map<string, Sector>();
  for (const run of runs) {
    const key = `${run.start}/${run.end}`;
    const previous = byAngles.get(key);
    if (previous?.outer === run.inner) {
      previous.outer = run.outer;
    } else {
      blocks.push(run);
      byAngles.set(key, run);
    }
  }
  return blocks;
}

function dateOrder(declarations: Declaration[], dates: DeclarationDates) {
  return declarations.map(declaration => {
    const file = declarationFile(declaration);
    const date = file ? dates.get(file)?.get(declaration.name) : undefined;
    return { declaration, date: date ?? Number.MIN_SAFE_INTEGER };
  }).sort((first, second) => first.date - second.date).map(item => item.declaration);
}

export function layout(tree: TreeNode, visible: Set<Source>, dates?: DeclarationDates) {
  const allRoots = entries(tree, visible);
  const hasArea = (entry: Entry) => entry.weight > 0;
  const roots = allRoots.filter(entry => entry.results > 0 || entry.mapped);
  const drawnRoots = roots.filter(hasArea);
  const tiles: Tile[] = [];
  // Import-only files remain searchable and can be opened from their folder. Their
  // parent bounds provide a useful zoom target without taking space in the chart.
  function indexOnly(entry: Entry, bounds: Sector) {
    tiles.push({ plotted: false, entry, sector: bounds, bounds, color: "", fields: [], dots: [], glyphs: {} });
    entry.children.forEach(child => indexOnly(child, bounds));
  }
  function place(entry: Entry, bounds: Sector, depth: number) {
    const region = bounds;
    const isFolder = entry.kind === "folder";
    const children = entry.children.filter(hasArea);
    const sector = isFolder && children.length ? {
      ...region, outer: region.inner + Math.min(depth === 0 ? 36 : 13, (region.outer - region.inner) * .17),
    } : region;
    const fields: Tile["fields"] = [];
    const dots: Dot[] = [];
    let start = sector.start;
    for (const source of SOURCES) {
      const members = entry.decls.filter(decl => decl.source === source);
      if (!members.length) continue;
      const end = start + (sector.end - sector.start) * members.length / entry.decls.length;
      const field = { ...sector, start, end };
      fields.push({ source, sector: field });
      dots.push(...dotGrid(dates ? dateOrder(members, dates) : members,inset(field,.8),field));
      start = end;
    }
    const glyphs: Tile["glyphs"] = {};
    for (const dot of dots) glyphs[dot.decl.source] = (glyphs[dot.decl.source] ?? "") + pointGlyph(dot);
    tiles.push({ plotted: true, entry, sector, bounds, color: entry.sources.includes("Physlib") ? "var(--band-physlib)" : entry.sources.includes("PhyslibAlpha") ? "var(--band-alpha)" : entry.sources.includes("PhyslibFrontier") ? "var(--band-frontier)" : "var(--band-neutral)", fields, dots, glyphs });
    entry.children.filter(child => !hasArea(child)).forEach(child => indexOnly(child, bounds));
    if (children.length) {
      divide(children, { ...region, inner: sector.outer }, depth+1);
    }
  }
  // Divide along the longer physical dimension, using annular area as weight.
  function divide(items: Entry[], region: Sector, depth: number) {
    if (items.length === 1) { place(items[0], region, depth); return; }
    const total = items.reduce((n, v) => n + v.weight, 0);
    let first = 1, weight = items[0].weight;
    while (first < items.length - 1 && weight + items[first].weight / 2 < total / 2) weight += items[first++].weight;
    const ratio = weight / total;
    let left = region, right = region;
    if ((region.end - region.start) * (region.inner + region.outer) / 2 > region.outer - region.inner) {
      const middle = region.start + ratio * (region.end - region.start);
      left = { ...region, end: middle }; right = { ...region, start: middle };
    } else {
      const middle = Math.sqrt(region.inner ** 2 + ratio * (region.outer ** 2 - region.inner ** 2));
      left = { ...region, outer: middle }; right = { ...region, inner: middle };
    }
    divide(items.slice(0, first), left, depth);
    divide(items.slice(first), right, depth);
  }
  const innerRadius = 268;
  const total = drawnRoots.reduce((n,item) => n + item.weight,0);
  allRoots.filter(item => !hasArea(item)).forEach(item => indexOnly(item, {start:0,end:TAU,inner:innerRadius,outer:492}));
  let start = 0;
  for (const root of drawnRoots) {
    const end = start + TAU * root.weight / total;
    place(root, { start, end, inner:innerRadius, outer:492 }, 0);
    start = end;
  }
  return { roots, tiles };
}

export type Camera = { x: number; y: number; size: number };
export const WHOLE: Camera = { x: 0, y: 0, size: 1140 };
export function frame(s: Sector): Camera {
  const angles = [s.start, s.end, ...[0, Math.PI/2, Math.PI, 1.5*Math.PI, TAU].filter(a => a > s.start && a < s.end)];
  const points = angles.flatMap(a => [polar(a, s.inner), polar(a, s.outer)]);
  const xx = points.map(p => p.x), yy = points.map(p => p.y);
  const left = Math.min(...xx), right = Math.max(...xx), top = Math.min(...yy), bottom = Math.max(...yy);
  return { x: (left+right)/2, y: (top+bottom)/2, size: Math.max(WHOLE.size / 2, (right-left)*1.32, (bottom-top)*1.32) };
}

export type FrontierGoal = {
  id: string; title: string; folder: string; href: string;
  checkpoints: { number: number; title: string; accepted: boolean }[];
};

/** Add Arena's goals to the reference tree: each goal is a tile in its Physlib folder, with a mark per checkpoint. */
export function withFrontier(data: MapData | undefined, goals: FrontierGoal[] | undefined): MapData | undefined {
  if (!data) return data;
  // Arena's Globe is about Frontier work: API-map entries nobody has formalized are left to the Physlib site.
  data = { tree: formalizedOnly(data.tree) };
  if (!goals?.length) return data;
  const byFolder = new Map<string, FrontierGoal[]>();
  for (const goal of goals) byFolder.set(goal.folder, [...(byFolder.get(goal.folder) ?? []), goal]);
  const children = (data.tree.children ?? []).map(folder => {
    const added = byFolder.get(folder.path);
    if (!added) return folder;
    byFolder.delete(folder.path);
    return { ...folder, children: [...(folder.children ?? []), ...added.map(goal => frontierNode(folder.path, goal))] };
  });
  // A folder Physlib has not started yet still gets its Frontier goals.
  for (const [folder, added] of byFolder) {
    children.push({ name: folder, path: folder, children: added.map(goal => frontierNode(folder, goal)) });
  }
  return { tree: { ...data.tree, children } };
}

function formalizedOnly(node: TreeNode): TreeNode {
  return {
    ...node,
    decls: node.decls?.filter(d => d.source !== "UnformalizedClaims"),
    children: node.children?.filter(child => !child.todoGroup).map(formalizedOnly),
  };
}

function frontierNode(folder: string, goal: FrontierGoal): TreeNode {
  return {
    name: goal.title, path: `${folder}.Frontier-${goal.id}`, frontierHref: goal.href,
    decls: goal.checkpoints.map(step => ({
      name: `${step.number}. ${step.title}`, source: "PhyslibFrontier" as const, kind: "checkpoint",
      href: goal.href, open: !step.accepted,
    })),
  };
}
