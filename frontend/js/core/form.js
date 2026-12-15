// Accessible form building blocks: labelled fields, inline errors, busy submit, alerts.
// User input is never cleared on error (CLAUDE.md §4).
import { h, icon } from "./dom.js";
import { ApiError } from "./api.js";
import { announce } from "./a11y.js";

let uid = 0;

export function field({ name, label, type = "text", autocomplete, required = false, hint, value = "", maxlength }) {
  const id = `f-${name}-${++uid}`;
  const hintId = hint ? `${id}-hint` : null;
  const errorId = `${id}-error`;
  const input = h("input", {
    id,
    name,
    type,
    autocomplete,
    required,
    maxlength,
    value,
    "aria-describedby": [hintId, errorId].filter(Boolean).join(" "),
    class: "input",
  });
  const error = h("p", { id: errorId, class: "field__error", hidden: true });
  const wrap = h(
    "div",
    { class: "field" },
    h("label", { for: id, class: "field__label" }, label),
    hint ? h("p", { id: hintId, class: "field__hint" }, hint) : null,
    input,
    error,
  );
  wrap.input = input;
  wrap.setError = (message) => {
    error.textContent = message || "";
    error.hidden = !message;
    input.setAttribute("aria-invalid", message ? "true" : "false");
  };
  return wrap;
}

export function passwordField(opts) {
  const f = field({ type: "password", ...opts });
  const toggle = h(
    "button",
    { type: "button", class: "field__toggle", "aria-pressed": "false" },
    "Show",
  );
  toggle.addEventListener("click", () => {
    const show = f.input.type === "password";
    f.input.type = show ? "text" : "password";
    toggle.textContent = show ? "Hide" : "Show";
    toggle.setAttribute("aria-pressed", String(show));
    toggle.setAttribute("aria-label", show ? "Hide password" : "Show password");
  });
  toggle.setAttribute("aria-label", "Show password");
  const row = h("div", { class: "field__row" });
  f.input.replaceWith(row);
  row.append(f.input, toggle);
  return f;
}

export function alertBox() {
  const box = h("div", { class: "alert", role: "alert", hidden: true });
  box.show = (message, kind = "error", reference = null) => {
    box.className = `alert alert--${kind}`;
    box.replaceChildren(
      icon(kind === "error" ? "alert" : "check"),
      h(
        "div",
        {},
        h("p", {}, message),
        reference ? h("p", { class: "alert__ref" }, `Reference: ${reference}`) : null,
      ),
    );
    box.hidden = false;
  };
  box.hide = () => {
    box.hidden = true;
  };
  return box;
}

/**
 * Wire a <form>: collects values, calls `onSubmit(values)`, maps API errors to fields.
 * `fields` is a map name → field wrapper.
 */
export function handleSubmit(form, { fields, alert, submit, busyLabel = "Please wait…", onSubmit }) {
  form.setAttribute("novalidate", "");
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    alert.hide();
    for (const f of Object.values(fields)) f.setError("");

    const missing = Object.values(fields).filter((f) => f.input.required && !f.input.value.trim());
    if (missing.length) {
      for (const f of missing) f.setError("This field is required.");
      missing[0].input.focus();
      announce("Some fields need attention.");
      return;
    }

    const values = Object.fromEntries(Object.entries(fields).map(([k, f]) => [k, f.input.value]));
    const label = submit.textContent;
    submit.disabled = true;
    submit.setAttribute("aria-busy", "true");
    submit.textContent = busyLabel;
    try {
      await onSubmit(values);
    } catch (err) {
      showError(err, { fields, alert });
    } finally {
      submit.disabled = false;
      submit.removeAttribute("aria-busy");
      submit.textContent = label;
    }
  });
}

export function showError(err, { fields = {}, alert }) {
  if (!(err instanceof ApiError)) {
    alert.show("Something went wrong in the app. Please reload and try again.");
    return;
  }
  const perField = err.fieldErrors();
  let focused = false;
  for (const [name, message] of Object.entries(perField)) {
    if (fields[name]) {
      fields[name].setError(message);
      if (!focused) {
        fields[name].input.focus();
        focused = true;
      }
    }
  }
  const unmatched = Object.keys(perField).filter((n) => !fields[n]);
  if (!Object.keys(perField).length || unmatched.length) {
    const reference = err.status >= 500 ? err.requestId : null;
    alert.show(err.message, "error", reference);
  }
  announce(err.message);
}
