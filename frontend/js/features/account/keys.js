// Settings → "Your own AI key" (optional BYOK, CLAUDE.md §12). Never needed for basic use.
// The key is write-only: the page sends it once and never receives it back.
import { api } from "../../core/api.js";
import { announce } from "../../core/a11y.js";
import { h } from "../../core/dom.js";
import { alertBox, passwordField, showError } from "../../core/form.js";
import { fmtDate, withReauth } from "../../core/ui.js";

const NAMES = { groq: "GroqCloud" };

export function keysPanel() {
  const body = h("div", { class: "stack" }, h("p", { class: "panel__meta" }, "Loading…"));
  const section = h(
    "section",
    { class: "panel", "aria-labelledby": "p-own-key" },
    h("h2", { id: "p-own-key" }, "Your own AI key (optional)"),
    body,
  );
  const render = (data) => {
    if (!data.available) {
      section.hidden = true;
      return;
    }
    section.hidden = false;
    body.replaceChildren(
      h("p", { class: "panel__meta" }, "Use your own free key if ULTRON's shared AI limit runs out. Everything works without one."),
      ...data.providers.map((p) => providerBlock(p, render)),
    );
  };
  api
    .get("/account/provider-keys")
    .then(render)
    .catch(() => {
      section.hidden = true;
    });
  return section;
}

function providerBlock(p, rerender) {
  const name = NAMES[p.provider_id] || p.provider_id;
  const alert = alertBox();
  const uses = h("p", { class: "panel__meta" }, `Used for: ${p.features.join(", ")}. Passages from the documents you choose are sent to ${name} on your key.`);
  if (p.has_key) {
    const remove = h("button", { type: "button", class: "btn btn--secondary btn--sm" }, "Remove key");
    remove.addEventListener("click", async () => {
      try {
        const data = await withReauth(() => api.del(`/account/provider-keys/${p.provider_id}`), alert);
        if (data) {
          announce(`${name} key removed.`);
          rerender(data);
        }
      } catch (err) {
        showError(err, { alert });
      }
    });
    return h(
      "div",
      { class: "stack" },
      h("h3", {}, name),
      alert,
      h("p", {}, `Key saved on ${fmtDate(p.added_at)}. ${p.last_used_at ? `Last used ${fmtDate(p.last_used_at)}.` : "Not used yet."}`),
      uses,
      h("div", { class: "fact-form__actions" }, remove),
    );
  }
  const keyField = passwordField({ name: "api_key", label: `${name} API key`, autocomplete: "off", required: true, maxlength: 400 });
  const consentId = `consent-${p.provider_id}`;
  const consent = h("input", { type: "checkbox", id: consentId });
  const save = h("button", { type: "submit", class: "btn btn--primary btn--sm" }, "Save key");
  const form = h(
    "form",
    { class: "form" },
    alert,
    uses,
    keyField,
    h("div", { class: "check" }, h("label", { for: consentId, class: "check__label" }, consent, `I understand these features will send data to ${name} using my key.`)),
    save,
  );
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    if (!consent.checked) {
      alert.show("Please tick the box to confirm.", "error");
      consent.focus();
      return;
    }
    save.disabled = true;
    try {
      const value = keyField.input.value;
      const data = await withReauth(
        () => api.put(`/account/provider-keys/${p.provider_id}`, { api_key: value, consent: true }),
        alert,
      );
      if (data) {
        keyField.input.value = "";
        announce(`${name} key saved.`);
        rerender(data);
      }
    } catch (err) {
      showError(err, { fields: { api_key: keyField }, alert });
    } finally {
      save.disabled = false;
    }
  });
  return h("div", { class: "stack" }, h("h3", {}, name), form);
}
