import { createContext, use } from "react";
import { address, linkOf } from "../../lib/library.js";
import { ExternalLink } from "../../ui/links.jsx";

// The library being shown, and the links to it elsewhere: { library, links }.
export const LibraryContext = createContext(null);
export const useLibrary = () => use(LibraryContext);

// A name in backticks, which goes to the result or file it names, if it names one.
export function Name({ children }) {
  const href = linkOf(useLibrary().library, children);
  if (!href) return <code>{children}</code>;
  return <a className="name-link" href={href}><code>{children}</code></a>;
}

// A link in a file. One to another of the library's files stays on this page.
export function FileLink({ href, children }) {
  const { library, links } = useLibrary();
  const path = links.pathOf(href);
  if (path && (library.files.has(path) || library.folders.has(path))) return <a href={address(path)}>{children}</a>;
  return <ExternalLink href={href}>{children}</ExternalLink>;
}
