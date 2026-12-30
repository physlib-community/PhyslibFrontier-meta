import { useArena } from "../lib/arena.jsx";

// A link of the header or the phone menu, marked when it is to the page being read.
export default function NavLink({ link, onClick, ...rest }) {
  const { route } = useArena();
  const current = link.href === `#${route.area}` ? "page" : undefined;
  // The page being read, chosen again, goes back to its top.
  const follow = (event) => {
    if (window.location.hash === link.href) window.scrollTo(0, 0);
    onClick?.(event);
  };
  return (
    <a href={link.href} aria-current={current} aria-label={link.count ? `${link.label}: ${link.count} waiting for you` : undefined} onClick={follow} {...rest}>
      {link.label}{link.count > 0 && <span className="nav-count">{link.count}</span>}
    </a>
  );
}
