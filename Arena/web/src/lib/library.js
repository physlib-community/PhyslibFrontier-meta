// The library's files as the Library page shows them: folders, names, addresses, searching, and links to
// the same place on the Core server and the mirror. The files come from the backend (`library.py`).
import { highlightLean } from "./lean.js";

export const LIBRARY = "PhyslibFrontier";

const encodePath = (path) => path.split("/").map(encodeURIComponent).join("/");
function decodePath(path) {
  try { return decodeURIComponent(path).replace(/\/+$/, ""); } catch { return null; }
}
const byName = (a, b) => a.name.localeCompare(b.name);

export const baseName = (path) => path.split("/").pop();
export const number = (n) => n.toLocaleString("en-GB");
export const count = (n, word) => `${number(n)} ${word}${n === 1 ? "" : "s"}`;
export const megabytes = (bytes) => `${(bytes / 1e6).toFixed(1)} MB`;
export const day = (seconds) => new Date(seconds * 1000).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
// A folder's name in words: "QuantumMechanics" is "Quantum Mechanics".
export const inWords = (name) => name.replace(/([a-z])([A-Z])/g, "$1 $2").replace(/-/g, " ");

// ---- Folders

function buildTree(files) {
  const folder = (path, name) => ({ path, name, folders: [], files: [] });
  const root = folder("", "");
  const known = new Map([["", root]]);
  const open = (path) => {
    if (known.has(path)) return known.get(path);
    const at = path.lastIndexOf("/");
    const made = folder(path, path.slice(at + 1));
    known.set(path, made);
    open(path.slice(0, Math.max(at, 0))).folders.push(made);
    return made;
  };
  for (const file of files) open(file.path.slice(0, Math.max(file.path.lastIndexOf("/"), 0))).files.push(file);
  for (const { folders } of known.values()) folders.sort(byName);
  return known;
}

export const filesIn = (folder) => [...folder.files, ...folder.folders.flatMap(filesIn)];

// The folders a path is in, outermost first: "a/b/c" is in "a" and "a/b".
export const parents = (path) => path.split("/").slice(0, -1).map((_, index, names) => names.slice(0, index + 1).join("/"));

// What a folder's files hold together.
export function total(files) {
  const sum = (key) => files.reduce((n, file) => n + (file[key] || 0), 0);
  return { files: files.length, results: sum("results"), definitions: sum("definitions"),
    changed: files.reduce((latest, file) => Math.max(latest, file.changed || 0), 0) || null };
}

// ---- Names

// Finds a result by its full name, or by the end of it if only one result ends so.
function nameFinder(names) {
  const full = new Map(names.map((name) => [name.full, name]));
  const short = new Map();
  for (const name of full.values()) {
    for (let at = name.full.indexOf("."); at > 0; at = name.full.indexOf(".", at + 1)) {
      const end = name.full.slice(at + 1);
      short.set(end, short.has(end) ? null : name);
    }
  }
  return (text) => full.get(text) || short.get(text) || null;
}

// The backend's answer, made ready to look things up in.
export function openLibrary(data) {
  const files = new Map(data.files.map((file) => [file.path, file]));
  const names = data.names.map(([full, file, line, kind]) => ({ full, path: data.files[file].path, line, kind }));
  return { ...data, names, files, folders: buildTree(data.files), find: nameFinder(names) };
}

// Where a name in `backticks` leads: a result, or one of the library's modules.
export function linkOf(library, text) {
  const name = library.find(text);
  if (name) return address(name.path, name.full);
  const module = text.startsWith(`${LIBRARY}.`) && `${text.replaceAll(".", "/")}.lean`;
  return library.files.has(module) ? address(module) : null;
}

// ---- Addresses: #library/<path>, then :12 or :12-20 for lines of the source, :read for the file as a
// document, or :<name of a result> for its place in that document.

export const address = (path, at = "") => `#library/${path}${at ? `:${at}` : ""}`;
export const lineRange = (from, to) => (to > from ? `${from}-${to}` : `${from}`);

export function parseAddress(argument) {
  const at = argument.indexOf(":");
  const path = (at < 0 ? argument : argument.slice(0, at)).replace(/\/+$/, "");
  const place = at < 0 ? "" : argument.slice(at + 1);
  const lines = /^(\d+)(?:-(\d+))?$/.exec(place);
  if (!lines) return { path, from: 0, to: 0, read: Boolean(place), name: place === "read" ? "" : place };
  const [a, b] = [Number(lines[1]), Number(lines[2] || lines[1])];
  return { path, from: Math.min(a, b), to: Math.max(a, b), read: false, name: "" };
}

// The page of the goal that a file belongs to, if it belongs to one.
export function goalOf(path) {
  const [, kind, id] = /^(Question|Direction|Paper)s\/([^/]+?)(?:\.md)?(?:\/|$)/.exec(path) || [];
  return kind && id !== "README" ? `#${kind.toLowerCase()}/${id}` : null;
}

// ---- The same place elsewhere

export function outsideLinks({ core, mirror }) {
  const gitiles = new URL(`plugins/gitiles/${LIBRARY}/`, core).href;
  return {
    files: `${gitiles}+/refs/heads/main/`,
    // The library's path that such an address is of, or null for any other address.
    pathOf: (href) => (href.startsWith(`${gitiles}+/refs/heads/main/`) ? decodePath(new URL(href).pathname.split("/refs/heads/main/")[1]) : null),
    file: (path, line) => `${gitiles}+/refs/heads/main/${encodePath(path)}${line ? `#${line}` : ""}`,
    history: (path) => `${gitiles}+log/refs/heads/main/${encodePath(path)}`,
    commit: (id) => new URL(`q/${id}`, core).href,
    archive: `${gitiles}+archive/refs/heads/main.tar.gz`,
    clone: `git clone ${new URL(LIBRARY, core).href}`,
    mirrorFile: (path, from, to) => `${mirror}/blob/main/${encodePath(path)}${from ? `#L${from}${to > from ? `-L${to}` : ""}` : ""}`,
    mirrorFolder: (path) => `${mirror}/tree/main/${encodePath(path)}`,
  };
}

// ---- Searching

// How well a name matches, best first: its last part is the words, starts with them or has them; or the
// whole name has them; or it has each word somewhere. Null if it doesn't match.
function score(name, more, words) {
  const joined = words.join("");
  const whole = name.toLowerCase();
  const last = whole.replace(/\.lean$/, "").split(/[./]/).pop();
  if (last === joined) return 0;
  if (last.startsWith(joined)) return 1;
  if (last.includes(joined)) return 2;
  if (whole.includes(joined)) return 3;
  return words.every((word) => more.toLowerCase().includes(word)) ? 4 : null;
}

export function search(library, query) {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  if (words.join("").length < 2) return { names: [], files: [] };
  const best = (items, name, more) => items
    .map((item) => ({ item, name: name(item), score: score(name(item), more(item), words) }))
    .filter((found) => found.score !== null)
    .sort((a, b) => a.score - b.score || a.name.length - b.name.length)
    .map(({ item }) => item);
  return {
    names: best(library.names, ({ full }) => full, ({ full }) => full),
    files: best([...library.files.values()], ({ path }) => path, ({ path, title }) => `${path} ${title || ""}`),
  };
}

// ---- Source

// A file's lines, each as its coloured pieces { text, kind }.
export function linesOf(text, isLean) {
  const lines = [[]];
  for (const { text: words, kind } of isLean ? highlightLean(text) : [{ text }]) {
    words.split("\n").forEach((part, index) => {
      if (index) lines.push([]);
      if (part) lines[lines.length - 1].push({ text: part, kind });
    });
  }
  if (text.endsWith("\n") || !text) lines.pop();
  return lines;
}
