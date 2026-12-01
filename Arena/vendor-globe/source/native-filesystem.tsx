import { useEffect, useState } from "react";
import { officialUrl } from "./official-site";

const NAVBAR = officialUrl("/docs/navbar.html");
const ALLOWED_TAGS = new Set(["NAV", "H3", "DIV", "DETAILS", "SUMMARY", "A", "SPAN", "WBR", "UL", "LI"]);

function copyTree(element: Element, document: Document, group = "0"): Element | undefined {
  if (!ALLOWED_TAGS.has(element.tagName)) return;
  const copy = document.createElement(element.tagName);
  if (element.className) copy.className = element.className;
  if (element instanceof HTMLAnchorElement) {
    const href = new URL(element.getAttribute("href") ?? "", NAVBAR);
    if (href.origin !== new URL(NAVBAR).origin || !href.pathname.startsWith("/docs/")) return;
    copy.setAttribute("href", href.href);
    copy.setAttribute("rel", "noopener noreferrer");
  }
  if (element.tagName === "DETAILS") copy.setAttribute("name", `docs-folders-${group}`);
  let childIndex = 0;
  for (const child of element.childNodes) {
    if (child.nodeType === Node.TEXT_NODE) copy.append(child.textContent ?? "");
    if (child instanceof Element) {
      const node = copyTree(child, document, `${group}.${childIndex++}`);
      if (node) copy.append(node);
    }
  }
  return copy;
}

function filesystemPage(html: string) {
  const source = new DOMParser().parseFromString(html, "text/html");
  const nav = source.querySelector(".navframe > nav:has(.module_list)");
  if (!nav) throw new Error("Physlib documentation navigation unavailable");
  const clean = document.implementation.createHTMLDocument();
  const tree = copyTree(nav, clean);
  if (!tree) throw new Error("Physlib documentation navigation unavailable");
  tree.querySelectorAll(".module_list, .module_list details").forEach((parent, index) => {
    parent.querySelectorAll(":scope > details").forEach(folder => folder.setAttribute("name", `docs-${index}`));
  });
  const page = clean.createElement("div");
  page.className = "navframe";
  page.append(tree);
  return `<!doctype html><html lang="en"><head><meta charset="UTF-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>Physlib filesystem</title><base target="_blank">
    <link rel="stylesheet" href="${officialUrl("/docs/style.css")}">
    <style>html,body,.navframe{margin:0;min-width:0;width:100%;height:100%}body{overflow:auto}.navframe>.nav{position:static}</style>
    </head><body>${page.outerHTML}</body></html>`;
}

export function NativeFilesystem() {
  const [page, setPage] = useState<string>();
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    fetch(NAVBAR, { signal: controller.signal }).then(async response => {
      if (!response.ok) throw new Error(String(response.status));
      return filesystemPage(await response.text());
    }).then(setPage).catch(() => {
      if (!controller.signal.aborted) setFailed(true);
    });
    return () => controller.abort();
  }, []);

  return <aside className="literal-physlib-files" aria-label="Physlib filesystem">
    {page ? <iframe title="Physlib filesystem" sandbox="allow-popups allow-popups-to-escape-sandbox" srcDoc={page} /> :
      <p role="status">{failed ? <a href={officialUrl("/docs/index.html")}>Open Physlib Documentation ↗</a> : "Loading Physlib files…"}</p>}
  </aside>;
}
