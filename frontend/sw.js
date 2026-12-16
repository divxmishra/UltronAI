// ULTRON AI service worker: offline app shell only (CLAUDE.md §19).
//
// What is cached: the app's own static files (HTML shell, CSS, JS modules, icons, manifest).
// What is never cached: anything under /api/ (profiles, answers, documents, reports), uploads,
// downloads, audio. Those always go to the network, so nothing personal is stored here and
// there is nothing to clean up at sign-out.
//
// Strategy: network first for everything we cache, so an online user always gets the current
// version; the cache is the offline fallback. A new worker waits until the page asks it to take
// over (the page shows "Update ready" and never interrupts an interview).

const VERSION = "ultron-shell-v1";
const SHELL = [
  "/app/",
  "/manifest.webmanifest",
  "/css/tokens.css",
  "/css/base.css",
  "/css/app.css",
  "/js/core/theme-init.js",
  "/js/app.js",
  "/icons/icon.svg",
  "/icons/icon-192.png",
];
const CACHEABLE = /^\/(app\/|css\/|js\/|icons\/|manifest\.webmanifest$|$|index\.html$|privacy\.html$|browsers\.html$)/;

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(VERSION).then((c) => c.addAll(SHELL)));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) => Promise.all(keys.filter((k) => k !== VERSION).map((k) => caches.delete(k))))
      .then(() => self.clients.claim()),
  );
});

self.addEventListener("message", (event) => {
  if (event.data === "skip-waiting") self.skipWaiting();
});

async function networkFirst(request, fallbackUrl) {
  const cache = await caches.open(VERSION);
  try {
    const response = await fetch(request);
    if (response.ok && response.type === "basic") cache.put(request, response.clone());
    return response;
  } catch (err) {
    const hit = (await cache.match(request, { ignoreSearch: true })) || (fallbackUrl && (await cache.match(fallbackUrl)));
    if (hit) return hit;
    throw err;
  }
}

self.addEventListener("fetch", (event) => {
  const { request } = event;
  if (request.method !== "GET") return;
  const url = new URL(request.url);
  if (url.origin !== self.location.origin) return;
  if (url.pathname.startsWith("/api/")) return; // private data: network only, never cached
  if (request.mode === "navigate" && url.pathname.startsWith("/app")) {
    event.respondWith(networkFirst(request, "/app/"));
    return;
  }
  if (CACHEABLE.test(url.pathname)) event.respondWith(networkFirst(request));
});
