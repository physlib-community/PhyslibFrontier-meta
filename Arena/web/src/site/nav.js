import { useArena } from "../lib/arena.jsx";

// The pages of About.
const ABOUT = [
  { label: "Overview", href: "#about" },
  { label: "Propose a goal", href: "#propose" },
  { label: "Run a writer", href: "#writer" },
  { label: "How review works", href: "#reviewing" },
  { label: "Handbooks", href: "#handbooks" },
];

// The header's tabs: a page, or a menu of links. The phone menu shows the same.
export function useNav() {
  const { state: { user, waiting } } = useArena();
  const count = waiting ? waiting.proposals + waiting.stuck + (waiting.needs_person || 0) : 0;
  return [
    { label: "Goals", href: "#goals" },
    { label: "Workflow", href: "#workflow" },
    ...(user?.maintainer ? [{ label: "Maintainer", href: "#maintainer", count }] : []),
    { label: "View the code", href: "#code" },
    { label: "About", href: "#about", links: ABOUT, also: "technical" },
  ];
}
