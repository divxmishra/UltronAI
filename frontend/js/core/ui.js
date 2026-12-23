// Shared UI building blocks: page header, empty/loading/error states, pills, typed form
// controls built from a small schema, and month formatting. Text is always set via
// textContent (see dom.js).
import { h, icon } from "./dom.js";
import { api, ApiError } from "./api.js";
import { currentUser } from "./session.js";

let uid = 0;
const nextId = (p) => `${p}-${++uid}`;

export function pageHeader(title, subtitle, ...actions) {
  return h(
    "header",
    { class: "page-head" },
    h("div", {}, h("h1", {}, title), subtitle ? h("p", { class: "page-head__sub" }, subtitle) : null),
    actions.length ? h("div", { class: "page-head__actions" }, actions) : null,
  );
}

export function pill(text, kind = "") {
  return h("span", { class: `pill${kind ? ` pill--${kind}` : ""}` }, text);
}

export function emptyState({ iconName = "target", title, body, action }) {
  return h(
    "section",
    { class: "empty" },
    h("span", { class: "empty__icon" }, icon(iconName)),
    h("h2", {}, title),
    body ? h("p", {}, body) : null,
    action || null,
  );
}

export function loading(label = "Loading…") {
  return h("p", { class: "loading", role: "status" }, h("span", { class: "spinner", "aria-hidden": "true" }), label);
}

/** Error block with a retry button. Never shows internals; shows a reference for 5xx. */
export function errorState(err, retry) {
  const msg = err instanceof ApiError ? err.message : "Something went wrong in the app.";
  const ref = err instanceof ApiError && err.status >= 500 ? err.requestId : null;
  return h(
    "div",
    { class: "alert alert--error", role: "alert" },
    icon("alert"),
    h(
      "div",
      {},
      h("p", {}, msg),
      ref ? h("p", { class: "alert__ref" }, `Reference: ${ref}`) : null,
      retry ? h("button", { type: "button", class: "btn btn--secondary btn--sm", onclick: retry }, "Try again") : null,
    ),
  );
}

/** Render async content into a slot with loading and error states. */
export async function load(slot, fetcher, render) {
  slot.replaceChildren(loading());
  try {
    const data = await fetcher();
    slot.replaceChildren(render(data));
  } catch (err) {
    slot.replaceChildren(errorState(err, () => load(slot, fetcher, render)));
  }
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export function fmtMonth(ym) {
  if (!ym) return "";
  const [y, m] = ym.split("-");
  return `${MONTHS[Number(m) - 1] || ""} ${y}`.trim();
}

export function fmtRange(start, end, current = false) {
  if (!start && !end && !current) return "";
  return `${fmtMonth(start) || "?"} – ${current ? "Present" : fmtMonth(end) || "?"}`;
}

export function fmtDate(iso) {
  try {
    return new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(new Date(iso));
  } catch {
    return iso || "";
  }
}

// ---------- typed controls ----------

function wrapControl(spec, control, id) {
  const hintId = spec.hint ? `${id}-hint` : null;
  const errorId = `${id}-error`;
  control.setAttribute("aria-describedby", [hintId, errorId].filter(Boolean).join(" "));
  const error = h("p", { id: errorId, class: "field__error", hidden: true });
  const wrap = h(
    "div",
    { class: `field${spec.wide ? " field--wide" : ""}` },
    h("label", { for: id, class: "field__label" }, spec.label, spec.required ? null : h("span", { class: "field__opt" }, " (optional)")),
    spec.hint ? h("p", { id: hintId, class: "field__hint" }, spec.hint) : null,
    control,
    error,
  );
  wrap.input = control;
  wrap.setError = (message) => {
    error.textContent = message || "";
    error.hidden = !message;
    control.setAttribute("aria-invalid", message ? "true" : "false");
  };
  return wrap;
}

function textControl(spec, value) {
  const id = nextId(`f-${spec.name}`);
  const attrs = { id, name: spec.name, class: "input", required: !!spec.required, maxlength: spec.max };
  let control;
  if (spec.type === "textarea") {
    control = h("textarea", { ...attrs, rows: 3, class: "input input--area" });
    control.value = value ?? "";
  } else if (spec.type === "select") {
    control = h(
      "select",
      { ...attrs, class: "input" },
      spec.required ? null : h("option", { value: "" }, "—"),
      (spec.options || []).map(([v, label]) => h("option", { value: v }, label)),
    );
    control.value = value ?? (spec.required && spec.options?.length ? spec.options[0][0] : "");
  } else {
    const type = spec.type === "month" ? "month" : spec.type === "number" ? "number" : spec.type === "url" ? "url" : "text";
    control = h("input", {
      ...attrs,
      type,
      inputmode: spec.type === "number" ? "numeric" : undefined,
      min: spec.min,
      max: spec.type === "number" ? spec.maxValue : undefined,
      placeholder: spec.type === "month" ? "YYYY-MM" : spec.placeholder,
      pattern: spec.type === "month" ? "\\d{4}-\\d{2}" : undefined,
      autocomplete: spec.autocomplete || "off",
    });
    control.value = Array.isArray(value) ? value.join(", ") : value ?? "";
  }
  return wrapControl(spec, control, id);
}

function checkboxControl(spec, value) {
  const id = nextId(`f-${spec.name}`);
  const input = h("input", { id, type: "checkbox", name: spec.name, class: "check__box" });
  input.checked = !!value;
  const error = h("p", { class: "field__error", hidden: true });
  const wrap = h("div", { class: "field check" }, h("label", { for: id, class: "check__label" }, input, spec.label), error);
  wrap.input = input;
  wrap.setError = (m) => {
    error.textContent = m || "";
    error.hidden = !m;
  };
  return wrap;
}

/** Multi-choice chips (checkbox group) — accessible fieldset with a legend. */
export function chipGroup({ name, label, options, value = [], hint }) {
  const set = new Set(value);
  const errorId = nextId(`f-${name}-error`);
  const error = h("p", { id: errorId, class: "field__error", hidden: true });
  const fs = h(
    "fieldset",
    { class: "chips", "aria-describedby": errorId },
    h("legend", { class: "field__label" }, label),
    hint ? h("p", { class: "field__hint" }, hint) : null,
    h(
      "div",
      { class: "chips__row" },
      options.map(([v, text]) => {
        const box = h("input", { type: "checkbox", name, value: v, class: "chips__box" });
        box.checked = set.has(v);
        return h("label", { class: "chips__chip" }, box, h("span", {}, text));
      }),
    ),
    error,
  );
  fs.input = fs.querySelector("input") || fs;
  fs.read = () => [...fs.querySelectorAll("input:checked")].map((i) => i.value);
  fs.setError = (m) => {
    error.textContent = m || "";
    error.hidden = !m;
  };
  return fs;
}

/**
 * Build a set of controls from a schema. Returns { fields, nodes, read() }.
 * Types: text | textarea | select | month | number | url | tags | checkbox.
 * read() converts to the API shape: "" → null, tags → string[], number → int, checkbox → bool.
 */
export function schemaForm(schema, values = {}) {
  const fields = {};
  const nodes = [];
  for (const spec of schema) {
    const v = values[spec.name];
    const node = spec.type === "checkbox" ? checkboxControl(spec, v) : textControl(spec, v);
    node.spec = spec;
    fields[spec.name] = node;
    nodes.push(node);
  }
  const read = () => {
    const out = {};
    for (const [name, f] of Object.entries(fields)) {
      const spec = f.spec;
      if (spec.type === "checkbox") out[name] = f.input.checked;
      else {
        const raw = f.input.value.trim();
        if (spec.type === "tags") out[name] = raw ? raw.split(",").map((s) => s.trim()).filter(Boolean) : [];
        else if (spec.type === "number") out[name] = raw === "" ? null : Number.parseInt(raw, 10);
        else out[name] = raw === "" ? null : raw;
      }
    }
    return out;
  };
  return { fields, nodes, read };
}

/** Collapsible details section (progressive disclosure). */
export function disclosure(summary, ...body) {
  return h("details", { class: "disclosure" }, h("summary", {}, summary), h("div", { class: "disclosure__body" }, body));
}

/** Score meter with a text value (colour is never the only signal). */
export function scoreMeter(score, label = "Match score") {
  const band = score >= 70 ? "high" : score >= 40 ? "mid" : "low";
  // CSSOM assignment is allowed under the strict CSP (style attributes are not).
  const fill = h("span", { class: "meter__fill" });
  fill.style.width = `${Math.max(0, Math.min(100, score))}%`;
  return h(
    "div",
    { class: `meter meter--${band}` },
    h("span", { class: "meter__value" }, `${score}`, h("span", { class: "meter__max" }, "/100")),
    h(
      "span",
      { class: "meter__bar", role: "meter", "aria-label": label, "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": String(score) },
      fill,
    ),
  );
}

// ── First-use tips (CLAUDE.md §4/§5): short, dismissible, replayable from Settings ──
// The "dismissed" flag is a non-sensitive per-device UI preference, like the theme.
const TIP_PREFIX = "ultron.tip.";

export function firstUseTip(key, title, points) {
  try {
    if (localStorage.getItem(TIP_PREFIX + key) === "dismissed") return null;
  } catch {
    /* storage blocked: show the tip */
  }
  const box = h(
    "div",
    { class: "tip", role: "note", "aria-label": title },
    h("p", { class: "tip__title" }, title),
    h("ul", { class: "tip__list" }, points.map((p) => h("li", {}, p))),
    h("button", { type: "button", class: "btn btn--secondary btn--sm", onclick: () => {
      try {
        localStorage.setItem(TIP_PREFIX + key, "dismissed");
      } catch {
        /* ignore */
      }
      box.remove();
    } }, "Got it"),
  );
  return box;
}

export function resetTips() {
  try {
    Object.keys(localStorage).filter((k) => k.startsWith(TIP_PREFIX)).forEach((k) => localStorage.removeItem(k));
  } catch {
    /* ignore */
  }
}

/** Run an action that may need a recent password check: prompt once and retry. */
export async function withReauth(fn, alert, note) {
  try {
    return await fn();
  } catch (err) {
    if (!(err instanceof ApiError) || err.code !== "reauth_required") throw err;
    const ok = await askPassword(note);
    if (!ok) {
      alert.show("Action cancelled. Nothing changed.", "error");
      return null;
    }
    return await fn();
  }
}

/** Where "Confirm with Google" sends a Google-only account; it comes back to this page. */
export function googleReauthUrl() {
  const path = (location.hash.replace(/^#/, "").split("?")[0] || "/settings").slice(0, 80);
  return `/api/v1/auth/google/start?mode=reauth&next=${encodeURIComponent(path)}`;
}

function askGoogle(note) {
  return new Promise((resolve) => {
    const dlg = h(
      "dialog",
      { class: "dialog", "aria-labelledby": "reauth-g-h" },
      h(
        "div",
        { class: "stack" },
        h("h2", { id: "reauth-g-h" }, "Confirm it's you"),
        h("p", { class: "panel__meta" }, note.replace(/password check/i, "check"), " You sign in with Google, so confirm with Google. You'll come back here; then try again."),
        h(
          "div",
          { class: "fact-form__actions" },
          h("a", { class: "btn btn--primary btn--sm", href: googleReauthUrl() }, "Confirm with Google"),
          h("button", { type: "button", class: "btn btn--secondary btn--sm", onclick: () => dlg.close() }, "Cancel"),
        ),
      ),
    );
    dlg.addEventListener("close", () => {
      dlg.remove();
      resolve(false);
    });
    document.body.append(dlg);
    dlg.showModal();
  });
}

export function askPassword(note = "Please confirm your password to continue.") {
  if (currentUser()?.has_password === false) return askGoogle(note);
  return new Promise((resolve) => {
    const input = h("input", { id: "reauth-pw", class: "input", type: "password", autocomplete: "current-password", required: true });
    const err = h("p", { class: "field__error", id: "reauth-pw-err", "aria-live": "polite" });
    const dlg = h(
      "dialog",
      { class: "dialog", "aria-labelledby": "reauth-pw-h" },
      h(
        "form",
        { method: "dialog", class: "stack" },
        h("h2", { id: "reauth-pw-h" }, "Confirm your password"),
        h("p", { class: "panel__meta" }, note),
        h("div", { class: "field" }, h("label", { for: "reauth-pw" }, "Password"), input, err),
        h("div", { class: "fact-form__actions" }, h("button", { type: "submit", value: "ok", class: "btn btn--primary btn--sm" }, "Confirm"), h("button", { type: "submit", value: "cancel", class: "btn btn--secondary btn--sm", formnovalidate: true }, "Cancel")),
      ),
    );
    dlg.addEventListener("close", async () => {
      if (dlg.returnValue !== "ok") {
        dlg.remove();
        resolve(false);
        return;
      }
      try {
        await api.post("/account/reauth", { password: input.value });
        dlg.remove();
        resolve(true);
      } catch (e) {
        err.textContent = e instanceof ApiError ? e.message : "That didn't work. Try again.";
        dlg.showModal();
      }
    });
    document.body.append(dlg);
    dlg.showModal();
    input.focus();
  });
}
