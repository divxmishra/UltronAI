// Hash router: "#/path?query". Routes declare whether they need a session.
import { currentUser } from "./session.js";

const routes = [];
let notFound = null;
let renderer = null;

/**
 * route("/login", { guest: true, view: loginView, title: "Log in" })
 * route("/dashboard", { auth: true, view: dashboardView, title: "Dashboard", nav: "dashboard" })
 */
export function route(path, options) {
  routes.push({ path, ...options });
}

export function setNotFound(options) {
  notFound = options;
}

export function parseLocation() {
  const raw = location.hash.replace(/^#/, "") || "/";
  const [path, qs = ""] = raw.split("?");
  return { path: path || "/", query: new URLSearchParams(qs) };
}

export function navigate(path, { replace = false } = {}) {
  const target = `#${path}`;
  if (replace) history.replaceState(null, "", target);
  else history.pushState(null, "", target);
  resolve();
}

export function startRouter(render) {
  renderer = render;
  // hashchange only: back/forward between hash entries fires it, and navigate() resolves
  // explicitly. Also listening to popstate rendered every fragment navigation twice, and the
  // second render lost one-time tokens that the first had already removed from the URL.
  window.addEventListener("hashchange", resolve);
  resolve();
}

export function resolve() {
  const { path, query } = parseLocation();
  const match = routes.find((r) => r.path === path) || notFound;
  const user = currentUser();
  if (match.auth && !user) {
    const next = encodeURIComponent(path);
    return navigate(`/login?next=${next}`, { replace: true });
  }
  if (match.guest && user) {
    return navigate("/dashboard", { replace: true });
  }
  renderer(match, { path, query });
}
