// Theme preference: "system" | "dark" | "light". Shared by every page.

const KEY = "ultron.theme";
const VALID = new Set(["system", "dark", "light"]);

export function getTheme() {
  try {
    const value = localStorage.getItem(KEY);
    return VALID.has(value) ? value : "system";
  } catch {
    return "system";
  }
}

export function setTheme(theme) {
  if (!VALID.has(theme)) return;
  const root = document.documentElement;
  if (theme === "system") root.removeAttribute("data-theme");
  else root.setAttribute("data-theme", theme);
  try {
    if (theme === "system") localStorage.removeItem(KEY);
    else localStorage.setItem(KEY, theme);
  } catch {
    /* Preference simply won't persist. */
  }
  syncThemeColor();
}

function syncThemeColor() {
  const meta = document.querySelector('meta[name="theme-color"]');
  if (!meta) return;
  const bg = getComputedStyle(document.documentElement).getPropertyValue("--c-bg").trim();
  if (bg) meta.setAttribute("content", bg);
}

/** Wire a <fieldset data-theme-picker> containing radio inputs named "theme". */
export function initThemePicker(root = document) {
  const picker = root.querySelector("[data-theme-picker]");
  if (!picker) return;
  const current = getTheme();
  for (const input of picker.querySelectorAll('input[name="theme"]')) {
    input.checked = input.value === current;
    input.addEventListener("change", () => {
      if (input.checked) setTheme(input.value);
    });
  }
  syncThemeColor();
  window.matchMedia("(prefers-color-scheme: light)").addEventListener("change", syncThemeColor);
}
