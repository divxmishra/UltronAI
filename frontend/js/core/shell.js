// Authenticated app chrome: exactly five primary destinations (CLAUDE.md §3), an account
// menu for Profile/Settings, sidebar on desktop and bottom bar on mobile.
import { h, icon } from "./dom.js";
import { notificationBell, resetNotifications } from "./notifications.js";
import { navigate } from "./router.js";
import { searchButton } from "./search.js";
import { currentUser, onUserChange, signOut } from "./session.js";

export const PRIMARY_NAV = [
  { id: "dashboard", label: "Dashboard", path: "/dashboard", icon: "home" },
  { id: "career", label: "Career", longLabel: "Career Intelligence", path: "/career", icon: "target" },
  { id: "interview", label: "Interview", longLabel: "Interview Studio", path: "/interview", icon: "mic" },
  { id: "learning", label: "Learning", longLabel: "Learning Hub", path: "/learning", icon: "book" },
  { id: "progress", label: "Progress", path: "/progress", icon: "chart" },
];

// One document-level listener for the whole app lifetime (closes the account menu on outside click).
let closeOpenMenu = () => {};
document.addEventListener("click", (e) => closeOpenMenu(e.target));

// Keep the account button in sync when the profile name changes (e.g. in Settings).
onUserChange((user) => {
  if (!user) return;
  const name = user.display_name || user.email;
  for (const el of document.querySelectorAll(".account__name")) el.textContent = name;
  for (const el of document.querySelectorAll(".account__button .avatar")) el.textContent = initials(name);
});

export function renderShell(root, active) {
  const user = currentUser();
  const name = (user && (user.display_name || user.email)) || "";

  const navItems = (variant) =>
    h(
      "ul",
      { class: `nav nav--${variant}`, role: "list" },
      PRIMARY_NAV.map((item) =>
        h(
          "li",
          {},
          h(
            "a",
            {
              href: `#${item.path}`,
              class: "nav__link",
              "aria-current": item.id === active ? "page" : null,
            },
            icon(item.icon),
            h("span", { class: "nav__label" }, variant === "side" ? item.longLabel || item.label : item.label),
          ),
        ),
      ),
    );

  const menuId = "account-menu";
  const menuButton = h(
    "button",
    {
      type: "button",
      class: "account__button",
      "aria-expanded": "false",
      "aria-controls": menuId,
    },
    h("span", { class: "avatar", "aria-hidden": "true" }, initials(name)),
    // Accessible name = "Account menu, <visible name>" (WCAG 2.5.3 label in name).
    h("span", { class: "visually-hidden" }, "Account menu, "),
    h("span", { class: "account__name" }, name),
  );
  const menu = h(
    "div",
    { id: menuId, class: "account__menu", hidden: true },
    h("p", { class: "account__email" }, user ? user.email : ""),
    h("a", { href: "#/profile", class: "account__item" }, icon("user"), "Profile"),
    h("a", { href: "#/settings", class: "account__item" }, icon("settings"), "Settings"),
    // Shown to admins only; every admin request is still permission-checked on the server.
    user && user.role === "admin" ? h("a", { href: "#/admin", class: "account__item" }, icon("settings"), "Admin console") : null,
    h("button", { type: "button", class: "account__item", onclick: onSignOut }, icon("logout"), "Sign out"),
  );
  const toggleMenu = (open) => {
    menu.hidden = !open;
    menuButton.setAttribute("aria-expanded", String(open));
    if (open) menu.querySelector(".account__item")?.focus();
  };
  menuButton.addEventListener("click", () => toggleMenu(menu.hidden));
  menu.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      toggleMenu(false);
      menuButton.focus();
    }
  });
  closeOpenMenu = (target) => {
    if (!menu.hidden && !menu.contains(target) && !menuButton.contains(target)) toggleMenu(false);
  };

  const main = h("main", { id: "main", class: "app-main", tabindex: "-1" });
  const shell = h(
    "div",
    { class: "app" },
    h("a", { class: "skip-link", href: "#main", onclick: skipToMain }, "Skip to content"),
    h(
      "header",
      { class: "app-top" },
      h(
        "a",
        { class: "brand", href: "#/dashboard", "aria-label": "ULTRON AI dashboard" },
        h("img", { class: "brand__mark", src: "/icons/icon.svg", alt: "", width: "28", height: "28" }),
        h("span", { class: "brand__name" }, "ULTRON ", h("span", { class: "brand__ai" }, "AI")),
      ),
      h("div", { class: "app-top__end" }, searchButton(active), notificationBell(), h("div", { class: "account" }, menuButton, menu)),
    ),
    h("nav", { class: "app-side", "aria-label": "Primary" }, navItems("side")),
    main,
    h("nav", { class: "app-bottom", "aria-label": "Primary" }, navItems("bottom")),
  );
  root.replaceChildren(shell);
  return main;
}

function skipToMain(event) {
  event.preventDefault();
  document.getElementById("main")?.focus();
}

async function onSignOut() {
  await signOut();
  resetNotifications();
  navigate("/login", { replace: true });
}

function initials(name) {
  const parts = name.replace(/@.*/, "").split(/[\s._-]+/).filter(Boolean);
  return ((parts[0]?.[0] || "") + (parts[1]?.[0] || "")).toUpperCase() || "U";
}
