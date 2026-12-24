// Profile & Settings: name, theme, password, signed-in devices, optional own AI key.
import { api } from "../../core/api.js";
import { announce } from "../../core/a11y.js";
import { h } from "../../core/dom.js";
import { alertBox, field, handleSubmit, passwordField, showError } from "../../core/form.js";
import { initThemePicker } from "../../core/theme.js";
import { resetTips } from "../../core/ui.js";
import { dataPanel } from "./data.js";
import { installPanel } from "./install.js";
import { keysPanel } from "./keys.js";
import { notificationsPanel } from "./notify.js";
import { currentUser, updateUser } from "../../core/session.js";

function panel(title, ...body) {
  const id = `p-${title.toLowerCase().replace(/\W+/g, "-")}`;
  return h("section", { class: "panel", "aria-labelledby": id }, h("h2", { id }, title), ...body);
}

function profilePanel() {
  const user = currentUser();
  const fields = {
    display_name: field({
      name: "display_name",
      label: "Name",
      autocomplete: "name",
      maxlength: 120,
      value: user.display_name || "",
    }),
  };
  const alert = alertBox();
  const submit = h("button", { type: "submit", class: "btn btn--primary" }, "Save");
  const form = h(
    "form",
    { class: "form form--inline" },
    alert,
    h("p", { class: "panel__meta" }, "Email: ", h("strong", {}, user.email)),
    fields.display_name,
    submit,
  );
  handleSubmit(form, {
    fields,
    alert,
    submit,
    busyLabel: "Saving…",
    onSubmit: async (v) => {
      updateUser(await api.patch("/account/me", { display_name: v.display_name }));
      alert.show("Saved.", "success");
    },
  });
  return panel("Profile", form);
}

function themePanel() {
  const picker = h(
    "fieldset",
    { class: "segmented", "data-theme-picker": true },
    h("legend", { class: "visually-hidden" }, "Theme"),
    ["system", "dark", "light"].map((v) =>
      h("label", {}, h("input", { type: "radio", name: "theme", value: v }), h("span", {}, v[0].toUpperCase() + v.slice(1))),
    ),
  );
  queueMicrotask(() => initThemePicker(picker.parentElement || document));
  return panel("Appearance", picker);
}

function passwordPanel() {
  if (currentUser()?.has_password === false) {
    return panel(
      "Password",
      h("p", { class: "panel__meta" }, "You sign in with Google, so you don't have a password here. To add one, use “Forgot password?” on the login page with your email."),
    );
  }
  const fields = {
    current_password: passwordField({
      name: "current_password",
      label: "Current password",
      autocomplete: "current-password",
      required: true,
    }),
    new_password: passwordField({
      name: "new_password",
      label: "New password",
      autocomplete: "new-password",
      required: true,
      hint: "At least 10 characters.",
    }),
  };
  // Server reports policy problems under "password"; show them on the new-password field.
  fields.password = fields.new_password;
  const alert = alertBox();
  const submit = h("button", { type: "submit", class: "btn btn--primary" }, "Change password");
  const form = h("form", { class: "form" }, alert, fields.current_password, fields.new_password, submit);
  const submitFields = { current_password: fields.current_password, new_password: fields.new_password };
  handleSubmit(form, {
    fields: submitFields,
    alert,
    submit,
    busyLabel: "Saving…",
    onSubmit: async (v) => {
      try {
        const r = await api.post("/account/password", v);
        fields.current_password.input.value = "";
        fields.new_password.input.value = "";
        alert.show(r.message, "success");
        sessionsReload?.();
      } catch (err) {
        showError(err, { fields, alert });
      }
    },
  });
  return panel("Password", form);
}

let sessionsReload = null;

function sessionsPanel() {
  const list = h("ul", { class: "sessions", role: "list" });
  const alert = alertBox();
  const others = h("button", { type: "button", class: "btn btn--secondary" }, "Sign out other devices");

  async function load() {
    try {
      const sessions = await api.get("/account/sessions");
      list.replaceChildren(
        ...sessions.map((s) =>
          h(
            "li",
            { class: "sessions__item" },
            h(
              "div",
              {},
              h("p", { class: "sessions__device" }, s.device, s.current ? h("span", { class: "pill" }, "This device") : null),
              h("p", { class: "sessions__meta" }, `Last active ${formatTime(s.last_seen_at)}`),
            ),
            s.current
              ? null
              : h(
                  "button",
                  {
                    type: "button",
                    class: "btn btn--ghost btn--sm",
                    "aria-label": `Sign out ${s.device}`,
                    onclick: () => revoke(s.id),
                  },
                  "Sign out",
                ),
          ),
        ),
      );
      others.hidden = sessions.length < 2;
    } catch (err) {
      showError(err, { alert });
    }
  }

  async function revoke(id) {
    try {
      const r = await api.del(`/account/sessions/${encodeURIComponent(id)}`);
      announce(r.message);
      await load();
    } catch (err) {
      showError(err, { alert });
    }
  }

  others.addEventListener("click", async () => {
    try {
      const r = await api.post("/account/sessions/revoke-others");
      alert.show(r.message, "success");
      await load();
    } catch (err) {
      showError(err, { alert });
    }
  });

  sessionsReload = load;
  load();
  return panel("Signed-in devices", alert, list, others);
}

function formatTime(iso) {
  try {
    return new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" }).format(new Date(iso));
  } catch {
    return iso;
  }
}

const CATEGORIES = [
  ["bug", "Something isn't working"],
  ["idea", "Idea or request"],
  ["content", "Wrong or unclear content"],
  ["account", "Account or privacy"],
  ["other", "Other"],
];

function feedbackPanel() {
  const alert = alertBox();
  const category = h("select", { id: "fb-cat", class: "input" }, CATEGORIES.map(([v, l]) => h("option", { value: v }, l)));
  const message = h("textarea", { id: "fb-msg", class: "input", rows: 4, maxlength: 2000, required: true });
  const submit = h("button", { type: "submit", class: "btn btn--primary" }, "Send feedback");
  const list = h("ul", { class: "iv-history", role: "list" });
  const renderList = (items) =>
    list.replaceChildren(...items.slice(0, 5).map((i) => h("li", { class: "iv-history__item" }, h("div", {}, h("p", { class: "iv-history__title" }, i.message), h("p", { class: "panel__meta" }, `${formatTime(i.created_at)} · ${i.status.replace("_", " ")}`)))));
  const form = h(
    "form",
    { class: "stack", novalidate: true },
    alert,
    h("p", { class: "panel__meta" }, "Only your message, the page you were on and the app version are sent. We never attach your documents, answers or profile."),
    h("div", { class: "field" }, h("label", { for: "fb-cat" }, "Type"), category),
    h("div", { class: "field" }, h("label", { for: "fb-msg" }, "Message"), message),
    h("div", { class: "fact-form__actions" }, submit),
    list,
  );
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    alert.hide();
    if (message.value.trim().length < 5) {
      alert.show("Please write a few words so we can help.");
      message.focus();
      return;
    }
    submit.disabled = true;
    try {
      await api.post("/feedback", { category: category.value, message: message.value.trim(), route: "#/settings" });
      message.value = "";
      alert.show("Thanks. Your feedback was sent.", "success");
      announce("Feedback sent.");
      renderList(await api.get("/feedback"));
    } catch (err) {
      showError(err, { alert });
    } finally {
      submit.disabled = false;
    }
  });
  api.get("/feedback").then(renderList).catch(() => {});
  return panel("Send feedback", form);
}

function reauthNotice(query) {
  const r = query?.get("reauth");
  if (r === "google") return h("p", { class: "notice", role: "status" }, "Confirmed with Google. You can continue now (for the next few minutes).");
  if (r === "failed") return h("p", { class: "notice notice--error", role: "alert" }, "Google confirmation didn't work. Use the Google account you signed up with.");
  return null;
}

export function settingsView({ query } = {}) {
  return h(
    "div",
    { class: "page page--narrow" },
    h("header", { class: "page-head" }, h("h1", {}, "Settings")),
    reauthNotice(query),
    profilePanel(),
    themePanel(),
    passwordPanel(),
    sessionsPanel(),
    panel(
      "Tips",
      h("p", { class: "panel__meta" }, "Short guidance shown the first time you open a section."),
      h("button", { type: "button", class: "btn btn--secondary btn--sm", onclick: (e) => {
        resetTips();
        e.currentTarget.textContent = "Tips will show again";
        announce("Tips will show again.");
      } }, "Show tips again"),
    ),
    notificationsPanel(),
    keysPanel(),
    installPanel(),
    dataPanel(),
    feedbackPanel(),
  );
}
