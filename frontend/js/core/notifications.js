// In-app notifications (bell in the top bar) and optional browser notifications (CLAUDE.md §19).
//
// Notices come from GET /notifications, computed from the user's own records. Browser
// notifications are opt-in (Settings), use the detail-free `public_title`, respect category
// choices and quiet hours, and only appear while ULTRON is open in a tab: there is no push
// service, so nothing is promised in the background.
import { api } from "./api.js";
import { h, icon } from "./dom.js";
import { announce } from "./a11y.js";

const TTL_MS = 60_000;
const POLL_MS = 10 * 60_000;
let cache = null; // { at, data }
let pollTimer = null;
const listeners = new Set();

export async function getNotifications(force = false) {
  if (!force && cache && Date.now() - cache.at < TTL_MS) return cache.data;
  const data = await api.get("/notifications");
  cache = { at: Date.now(), data };
  for (const fn of listeners) fn(data);
  maybeBrowserNotify(data);
  schedulePoll(data.prefs);
  return data;
}

export function onNotifications(fn) {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export function resetNotifications() {
  cache = null;
  clearTimeout(pollTimer);
  pollTimer = null;
}

export async function dismissNotice(id) {
  await api.post("/notifications/dismiss", { ids: [id] });
  return getNotifications(true);
}

// ── browser notifications ────────────────────────────────────────────────────────────────

function inQuietHours(q, now = new Date()) {
  if (!q) return false;
  const mins = now.getHours() * 60 + now.getMinutes();
  const toMin = (s) => Number(s.slice(0, 2)) * 60 + Number(s.slice(3, 5));
  const start = toMin(q.start);
  const end = toMin(q.end);
  return start <= end ? mins >= start && mins < end : mins >= start || mins < end;
}

function shownIds() {
  try {
    return new Set(JSON.parse(sessionStorage.getItem("ultron.notified") || "[]"));
  } catch {
    return new Set();
  }
}

function rememberShown(ids) {
  try {
    sessionStorage.setItem("ultron.notified", JSON.stringify([...ids].slice(-200)));
  } catch {
    /* optional */
  }
}

export function browserNotificationsSupported() {
  return "Notification" in window;
}

function maybeBrowserNotify(data) {
  const p = data.prefs;
  if (!p.browser || !browserNotificationsSupported() || Notification.permission !== "granted") return;
  const seen = shownIds();
  const fresh = data.items.filter((n) => !seen.has(n.id));
  // Only alert while the tab is in the background and outside quiet hours; mark the rest as
  // seen so they don't pop up later in a burst.
  for (const n of fresh) seen.add(n.id);
  rememberShown(seen);
  if (!document.hidden || inQuietHours(p.quiet_hours)) return;
  for (const n of fresh.filter((x) => p.categories[x.category] !== false).slice(0, 3)) {
    try {
      const note = new Notification("ULTRON AI", { body: n.public_title, tag: n.id, icon: "/icons/icon-192.png" });
      note.onclick = () => {
        window.focus();
        location.hash = n.link;
        note.close();
      };
    } catch {
      /* some browsers only allow notifications from a service worker; in-app still works */
    }
  }
}

function schedulePoll(prefs) {
  clearTimeout(pollTimer);
  pollTimer = null;
  if (!prefs?.browser) return;
  pollTimer = setTimeout(() => getNotifications(true).catch(() => {}), POLL_MS);
}

// ── bell ─────────────────────────────────────────────────────────────────────────────────

export function notificationBell() {
  const count = h("span", { class: "bell__count", "aria-hidden": "true", hidden: true });
  const label = h("span", { class: "visually-hidden" }, "Notifications");
  const button = h(
    "button",
    { type: "button", class: "bell", "aria-expanded": "false", "aria-controls": "bell-panel" },
    icon("bell"),
    label,
    count,
  );
  const list = h("ul", { class: "bell__list", role: "list" });
  const panel = h(
    "div",
    { id: "bell-panel", class: "bell__panel", hidden: true, role: "region", "aria-label": "Notifications" },
    h("p", { class: "bell__head" }, "Notifications"),
    list,
    h("a", { href: "#/settings", class: "bell__settings" }, "Notification settings"),
  );

  const render = (data) => {
    const n = data.items.length;
    count.textContent = n > 9 ? "9+" : String(n);
    count.hidden = n === 0;
    label.textContent = n ? `Notifications, ${n} new` : "Notifications";
    if (!n) {
      list.replaceChildren(h("li", { class: "bell__empty" }, "You're all caught up."));
      return;
    }
    list.replaceChildren(
      ...data.items.map((item) => {
        const dismiss = h("button", { type: "button", class: "btn btn--ghost btn--sm", "aria-label": `Dismiss: ${item.title}` }, "Dismiss");
        dismiss.addEventListener("click", async () => {
          dismiss.disabled = true;
          try {
            await dismissNotice(item.id);
            announce("Notification dismissed.");
          } catch {
            dismiss.disabled = false;
          }
        });
        return h(
          "li",
          { class: "bell__item" },
          h("p", { class: "bell__title" }, item.title),
          h(
            "div",
            { class: "bell__actions" },
            item.action ? h("a", { href: item.link, class: "btn btn--secondary btn--sm" }, item.action) : null,
            dismiss,
          ),
        );
      }),
    );
  };
  const stop = onNotifications((d) => {
    if (!button.isConnected && cache) {
      stop();
      return;
    }
    render(d);
  });
  const toggle = (open) => {
    panel.hidden = !open;
    button.setAttribute("aria-expanded", String(open));
  };
  button.addEventListener("click", () => toggle(panel.hidden));
  panel.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      toggle(false);
      button.focus();
    }
  });
  panel.addEventListener("click", (e) => {
    if (e.target.closest("a")) toggle(false);
  });
  document.addEventListener("click", (e) => {
    if (!panel.hidden && !panel.contains(e.target) && !button.contains(e.target)) toggle(false);
  });
  getNotifications().then(render).catch(() => {
    count.hidden = true;
  });
  return h("div", { class: "bell-wrap" }, button, panel);
}
