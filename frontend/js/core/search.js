// Global and contextual search (CLAUDE.md §3). Opens from the top bar; the scope defaults to
// the area the user is in. Results come from GET /search, which only returns the user's own
// records and the public role catalogue.
import { api } from "./api.js";
import { announce } from "./a11y.js";
import { h, icon } from "./dom.js";

const SCOPES = [
  ["all", "Everything"],
  ["career", "Career Intelligence"],
  ["interview", "Interview Studio"],
  ["learning", "Learning Hub"],
  ["progress", "Progress"],
  ["profile", "Profile"],
];
const SCOPE_FOR_NAV = { career: "career", interview: "interview", learning: "learning", progress: "progress" };
const KIND_LABEL = {
  skill: "Skill",
  experience: "Experience",
  project: "Project",
  certification: "Certification",
  education: "Education",
  resume: "Resume",
  goal: "Goal",
  role: "Role",
  interview: "Interview",
  document: "Document",
  task: "Roadmap task",
};
const MIN_QUERY = 2;
const DEBOUNCE_MS = 250;

export function searchButton(activeNav) {
  const button = h(
    "button",
    { type: "button", class: "bell", "aria-label": "Open search", title: "Search" },
    icon("search"),
  );
  button.addEventListener("click", () => openSearch(SCOPE_FOR_NAV[activeNav] || "all", button));
  return button;
}

function openSearch(initialScope, opener) {
  const input = h("input", {
    type: "search",
    id: "search-q",
    class: "input",
    autocomplete: "off",
    maxlength: "80",
    placeholder: "Skills, goals, interviews, documents…",
  });
  const scope = h(
    "select",
    { id: "search-scope", class: "input" },
    SCOPES.map(([value, label]) => h("option", { value, selected: value === initialScope }, label)),
  );
  const status = h("p", { class: "search__status", role: "status" });
  const list = h("ul", { class: "search__list", role: "list" });
  const close = h("button", { type: "button", class: "btn btn--ghost" }, "Close");
  const dialog = h(
    "dialog",
    { class: "search", "aria-labelledby": "search-title" },
    h(
      "form",
      { method: "dialog", class: "search__form", onsubmit: (e) => e.preventDefault() },
      h("h2", { id: "search-title", class: "search__title" }, "Search"),
      h(
        "div",
        { class: "search__row" },
        h("label", { class: "visually-hidden", for: "search-q" }, "Search for"),
        input,
        h("label", { class: "visually-hidden", for: "search-scope" }, "Search in"),
        scope,
      ),
      status,
      list,
      h("div", { class: "search__foot" }, close),
    ),
  );

  let timer = null;
  let seq = 0;
  const run = async () => {
    const q = input.value.trim();
    const mine = ++seq;
    list.replaceChildren();
    if (q.length < MIN_QUERY) {
      status.textContent = q ? `Type at least ${MIN_QUERY} characters.` : "";
      return;
    }
    status.textContent = "Searching…";
    try {
      const params = new URLSearchParams({ q, scope: scope.value });
      const res = await api.get(`/search?${params}`);
      if (mine !== seq) return; // a newer query is in flight
      if (!res.results.length) {
        status.textContent = "Nothing found. Try another word or search everything.";
        announce(status.textContent);
        return;
      }
      list.replaceChildren(
        ...res.results.map((r) =>
          h(
            "li",
            {},
            h(
              "a",
              { class: "search__hit", href: r.href, onclick: () => dialog.close() },
              h("span", { class: "search__kind" }, KIND_LABEL[r.kind] || r.kind),
              h("span", { class: "search__hit-title" }, r.title),
              h("span", { class: "search__detail" }, r.detail),
            ),
          ),
        ),
      );
      const n = res.results.length;
      status.textContent = `${n} result${n === 1 ? "" : "s"}${res.truncated ? " (showing the first few of each kind)" : ""}.`;
      announce(status.textContent);
    } catch (err) {
      if (mine !== seq) return;
      status.textContent = "Search isn't working right now. Please try again.";
    }
  };
  const schedule = () => {
    clearTimeout(timer);
    timer = setTimeout(run, DEBOUNCE_MS);
  };
  input.addEventListener("input", schedule);
  scope.addEventListener("change", run);
  close.addEventListener("click", () => dialog.close());
  dialog.addEventListener("close", () => {
    clearTimeout(timer);
    dialog.remove();
    opener.focus();
  });
  document.body.append(dialog);
  dialog.showModal();
  input.focus();
}
