/* Runs synchronously in <head> (external file — CSP forbids inline scripts) so the stored
   theme applies before first paint, avoiding a light/dark flash. Theme is a non-sensitive,
   per-device preference, so localStorage is acceptable here (never used for auth). */
(function () {
  try {
    var t = localStorage.getItem("ultron.theme");
    if (t === "dark" || t === "light") document.documentElement.setAttribute("data-theme", t);
  } catch (_) {
    /* Storage blocked (private mode etc.): fall back to the system theme. */
  }
})();
