// Light and dark theme button for the Arena header. Remembers the choice in localStorage.
const themeButton = document.querySelector("[data-arena-theme]");

if (themeButton) {
  const moon = themeButton.querySelector('[data-theme-icon="light"]');
  const sun = themeButton.querySelector('[data-theme-icon="dark"]');
  const storageKey = "physlib-arena-theme";
  let preference = "light";

  try {
    preference = localStorage.getItem(storageKey) ?? "light";
  } catch {
    // Theme changes still work if browser storage is unavailable.
  }

  function applyTheme() {
    const dark = preference === "dark";
    document.documentElement.dataset.theme = dark ? "dark" : "light";
    themeButton.setAttribute("aria-label", dark ? "Switch to light mode" : "Switch to dark mode");
    moon.toggleAttribute("hidden", dark);
    sun.toggleAttribute("hidden", !dark);
  }

  applyTheme();
  themeButton.addEventListener("click", () => {
    preference = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    applyTheme();
    try {
      localStorage.setItem(storageKey, preference);
    } catch {
      // The choice stays active for the current page.
    }
  });
}
