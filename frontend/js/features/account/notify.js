// Settings → Notifications: which alerts may appear, browser notifications, quiet hours.
import { api } from "../../core/api.js";
import { announce } from "../../core/a11y.js";
import { h } from "../../core/dom.js";
import { alertBox, showError } from "../../core/form.js";
import { browserNotificationsSupported, getNotifications } from "../../core/notifications.js";

const CATEGORY_LABELS = [
  ["recovery", "Paused or interrupted interviews"],
  ["roadmap", "Roadmap changes to review"],
  ["learning", "Learning tasks and documents"],
  ["profile", "Resume suggestions to review"],
  ["security", "New sign-ins and account security"],
  ["system", "Service notices"],
];

function checkRow(input, text) {
  input.classList.add("check__box");
  return h("div", { class: "check" }, h("label", { for: input.id, class: "check__label" }, input, text));
}

export function notificationsPanel() {
  const alert = alertBox();
  const body = h("div", { class: "stack" }, h("p", { class: "panel__meta" }, "Loading…"));
  const section = h(
    "section",
    { class: "panel", "aria-labelledby": "p-notify" },
    h("h2", { id: "p-notify" }, "Notifications"),
    alert,
    body,
  );

  getNotifications(true)
    .then(({ prefs }) => {
      const boxes = CATEGORY_LABELS.map(([key, label]) => {
        const input = h("input", { type: "checkbox", id: `nc-${key}`, checked: prefs.categories[key] !== false });
        return { key, input, row: checkRow(input, label) };
      });
      const supported = browserNotificationsSupported();
      const browser = h("input", { type: "checkbox", id: "n-browser", checked: prefs.browser && supported, disabled: !supported });
      const quiet = h("input", { type: "checkbox", id: "n-quiet", checked: Boolean(prefs.quiet_hours) });
      const start = h("input", { type: "time", id: "n-start", class: "input input--sm", value: prefs.quiet_hours?.start || "22:00" });
      const end = h("input", { type: "time", id: "n-end", class: "input input--sm", value: prefs.quiet_hours?.end || "07:00" });
      const save = h("button", { type: "submit", class: "btn btn--secondary btn--sm" }, "Save notification settings");
      const form = h(
        "form",
        { class: "stack", novalidate: true },
        h("p", { class: "panel__meta" }, "Everything appears under the bell at the top. Choose which kinds may also alert you outside this tab."),
        h("fieldset", { class: "stack" }, h("legend", {}, "Alert me about"), ...boxes.map((b) => b.row)),
        checkRow(browser, "Browser notifications while ULTRON is open in a tab"),
        h(
          "p",
          { class: "field__hint" },
          supported
            ? "They show only general text, like “A roadmap change is ready to review”, never your answers or file names."
            : "This browser doesn't support notifications. You'll still see them under the bell.",
        ),
        checkRow(quiet, "Quiet hours (no browser notifications)"),
        h(
          "div",
          { class: "fact-form__actions" },
          h("label", { for: "n-start" }, "From"),
          start,
          h("label", { for: "n-end" }, "to"),
          end,
        ),
        h("div", { class: "fact-form__actions" }, save),
      );
      form.addEventListener("submit", async (e) => {
        e.preventDefault();
        alert.hide();
        save.disabled = true;
        try {
          let wantBrowser = browser.checked;
          let blocked = false;
          if (wantBrowser && Notification.permission !== "granted") {
            // Asked only now, because the user turned it on.
            const result = await Notification.requestPermission();
            if (result !== "granted") {
              wantBrowser = false;
              blocked = true;
              browser.checked = false;
              alert.show("Browser notifications are blocked. You can allow them in your browser's site settings.", "error");
            }
          }
          await api.put("/notifications/preferences", {
            categories: Object.fromEntries(boxes.map((b) => [b.key, b.input.checked])),
            browser: wantBrowser,
            quiet_hours: quiet.checked ? { start: start.value, end: end.value } : null,
          });
          await getNotifications(true);
          if (!blocked) alert.show("Saved.", "success");
          announce("Notification settings saved.");
        } catch (err) {
          showError(err, { alert });
        } finally {
          save.disabled = false;
        }
      });
      body.replaceChildren(form);
    })
    .catch((err) => {
      body.replaceChildren();
      showError(err, { alert });
    });
  return section;
}
