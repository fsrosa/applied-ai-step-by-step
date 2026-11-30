/** Site-wide behaviour outside the player: theme toggle and the catalog drawer. */
import { otherTheme, resolveTheme, THEME_STORAGE_KEY, type Theme } from "../lib/theme";

const root = document.documentElement;
const media = window.matchMedia("(prefers-color-scheme: dark)");

function stored(): string | null {
  try {
    return localStorage.getItem(THEME_STORAGE_KEY);
  } catch {
    return null;
  }
}

function apply(theme: Theme) {
  root.dataset["theme"] = theme;
  for (const btn of document.querySelectorAll<HTMLButtonElement>("[data-theme-toggle]")) {
    btn.setAttribute("aria-pressed", String(theme === "dark"));
  }
}

apply(resolveTheme(stored(), media.matches));

media.addEventListener("change", (e) => {
  if (stored() === null) apply(resolveTheme(null, e.matches));
});

for (const btn of document.querySelectorAll<HTMLButtonElement>("[data-theme-toggle]")) {
  btn.addEventListener("click", () => {
    const next = otherTheme(root.dataset["theme"] === "dark" ? "dark" : "light");
    try {
      localStorage.setItem(THEME_STORAGE_KEY, next);
    } catch {
      /* private mode: the choice lasts for this page only */
    }
    apply(next);
  });
}

const drawer = document.querySelector<HTMLDialogElement>("[data-drawer]");
if (drawer) {
  const opener = document.querySelector<HTMLButtonElement>("[data-drawer-open]");
  opener?.addEventListener("click", () => drawer.showModal());
  // Safari does not focus a button on click, so the dialog has nothing to hand focus back to.
  drawer.addEventListener("close", () => {
    if (opener && opener.offsetParent !== null) opener.focus();
  });
  drawer.querySelector("[data-drawer-close]")?.addEventListener("click", () => drawer.close());
  drawer.addEventListener("click", (e) => {
    if (e.target === drawer) drawer.close();
  });
  window.matchMedia("(min-width: 1200px)").addEventListener("change", (e) => {
    if (e.matches && drawer.open) drawer.close();
  });
}
