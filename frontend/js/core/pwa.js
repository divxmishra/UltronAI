// Installable app, offline notice and safe updates (CLAUDE.md §19).
//
// - Registers /sw.js (offline shell; never caches /api/).
// - Shows "You're offline" while the browser reports no connection.
// - When a new version is waiting, offers "Update now", but never on the live interview page,
//   so an interview is not interrupted; the notice appears after the user leaves it.
// - Captures the browser's install prompt so Settings can offer "Install app".
import { h } from "./dom.js";
import { announce } from "./a11y.js";
import { api } from "./api.js";

const BUSY_ROUTES = [/^#\/interview\/session/];
let notices = null;
let waitingWorker = null;
let installEvent = null;
const installListeners = new Set();

function container() {
  if (notices) return notices;
  notices = h("aside", { class: "notices", "aria-label": "App notices", hidden: true });
  document.body.append(notices);
  return notices;
}

function sync() {
  const box = container();
  box.hidden = box.children.length === 0;
}

function upsert(id, ...content) {
  const box = container();
  let el = box.querySelector(`[data-notice="${id}"]`);
  if (!el) {
    el = h("div", { class: "notice", "data-notice": id, role: "status" });
    box.append(el);
  }
  el.replaceChildren(...content);
  sync();
  return el;
}

function remove(id) {
  container().querySelector(`[data-notice="${id}"]`)?.remove();
  sync();
}

// ── offline ──────────────────────────────────────────────────────────────────────────────

function showConnection() {
  if (navigator.onLine) {
    if (container().querySelector('[data-notice="offline"]')) announce("You're back online.");
    remove("offline");
  } else {
    upsert(
      "offline",
      h("p", { class: "notice__title" }, "You're offline"),
      h("p", { class: "notice__body" }, "Saved pages still open. Saving, AI answers, voice and job updates need a connection. Text you've typed stays on the page."),
    );
  }
}

// ── service status (incidents, maintenance) ──────────────────────────────────────────────

const STATUS_TTL_MS = 60_000;
let statusAt = 0;

export async function refreshStatus(force = false) {
  if (!force && Date.now() - statusAt < STATUS_TTL_MS) return;
  statusAt = Date.now();
  let s;
  try {
    s = await api.get("/status");
  } catch {
    return; // offline or unreachable: the offline notice covers it
  }
  for (const el of container().querySelectorAll('[data-notice^="incident:"]')) el.remove();
  for (const i of s.incidents) {
    const maintenance = i.feature === "all" && i.status === "maintenance";
    const title = maintenance
      ? "ULTRON is under maintenance"
      : `${i.feature_label}: ${i.status === "degraded" ? "slower than usual" : "unavailable right now"}`;
    const body = maintenance ? `${i.message} You can read your data; changes are paused.` : i.message;
    upsert(`incident:${i.id}`, h("p", { class: "notice__title" }, title), h("p", { class: "notice__body" }, body));
  }
  sync();
}

// ── updates ──────────────────────────────────────────────────────────────────────────────

function busy() {
  return BUSY_ROUTES.some((re) => re.test(location.hash));
}

function showUpdate() {
  if (!waitingWorker) return;
  if (busy()) {
    remove("update");
    return;
  }
  const btn = h("button", { type: "button", class: "btn btn--primary btn--sm" }, "Update now");
  btn.addEventListener("click", () => {
    btn.disabled = true;
    waitingWorker.postMessage("skip-waiting");
  });
  const later = h("button", { type: "button", class: "btn btn--ghost btn--sm" }, "Later");
  later.addEventListener("click", () => remove("update"));
  upsert(
    "update",
    h("p", { class: "notice__title" }, "A new version is ready"),
    h("p", { class: "notice__body" }, "Updating reloads this page. Anything already saved stays saved."),
    h("div", { class: "notice__actions" }, btn, later),
  );
}

function trackWaiting(reg) {
  if (reg.waiting && navigator.serviceWorker.controller) {
    waitingWorker = reg.waiting;
    showUpdate();
  }
  reg.addEventListener("updatefound", () => {
    const sw = reg.installing;
    sw?.addEventListener("statechange", () => {
      // "installed" with an existing controller = an update, not the first install.
      if (sw.state === "installed" && navigator.serviceWorker.controller) {
        waitingWorker = sw;
        showUpdate();
      }
    });
  });
}

// ── install ──────────────────────────────────────────────────────────────────────────────

export function installState() {
  if (window.matchMedia?.("(display-mode: standalone)").matches) return "installed";
  return installEvent ? "available" : "unavailable";
}

export function onInstallChange(fn) {
  installListeners.add(fn);
  return () => installListeners.delete(fn);
}

export async function promptInstall() {
  if (!installEvent) return "unavailable";
  const ev = installEvent;
  installEvent = null;
  ev.prompt();
  const { outcome } = await ev.userChoice;
  for (const fn of installListeners) fn(installState());
  return outcome;
}

// ── start ────────────────────────────────────────────────────────────────────────────────

export function initPwa() {
  window.addEventListener("online", showConnection);
  window.addEventListener("offline", showConnection);
  showConnection();
  window.addEventListener("hashchange", showUpdate);
  window.addEventListener("hashchange", () => refreshStatus());
  refreshStatus(true);
  window.addEventListener("beforeinstallprompt", (e) => {
    e.preventDefault(); // offer it from Settings instead of an unexpected browser banner
    installEvent = e;
    for (const fn of installListeners) fn(installState());
  });
  window.addEventListener("appinstalled", () => {
    installEvent = null;
    for (const fn of installListeners) fn("installed");
  });
  if (!("serviceWorker" in navigator)) return;
  let reloading = false;
  navigator.serviceWorker.addEventListener("controllerchange", () => {
    // Only reload for an update the user accepted (a waiting worker existed).
    if (reloading || !waitingWorker) return;
    reloading = true;
    location.reload();
  });
  navigator.serviceWorker
    .register("/sw.js", { scope: "/" })
    .then(trackWaiting)
    .catch(() => {
      /* offline shell unavailable (e.g. private mode); the app still works online */
    });
}
