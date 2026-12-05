// Dark-mode theme helper. Toggles a `dark` class on <html> and persists the
// choice to localStorage. The actual colors are handled by .dark overrides in
// index.css (a global baseline, not per-component dark: variants).

const KEY = "accesspath-theme";

export function getTheme() {
  return localStorage.getItem(KEY) === "dark" ? "dark" : "light";
}

export function applyTheme(theme) {
  const root = document.documentElement;
  if (theme === "dark") root.classList.add("dark");
  else root.classList.remove("dark");
}

export function setTheme(theme) {
  localStorage.setItem(KEY, theme);
  applyTheme(theme);
}

// Apply the saved theme immediately (called once at startup).
export function initTheme() {
  applyTheme(getTheme());
}
