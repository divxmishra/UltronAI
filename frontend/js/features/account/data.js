// Settings → Data and privacy: export, retention choices, deletion status, delete account.
import { api, ApiError } from "../../core/api.js";
import { announce } from "../../core/a11y.js";
import { h } from "../../core/dom.js";
import { alertBox, showError } from "../../core/form.js";
import { resetNotifications } from "../../core/notifications.js";
import { navigate } from "../../core/router.js";
import { currentUser, sessionEnded } from "../../core/session.js";
import { fmtDate, googleReauthUrl, withReauth } from "../../core/ui.js";

const KEEP = [
  ["", "Until I delete them"],
  ["30", "30 days"],
  ["90", "90 days"],
  ["180", "180 days"],
  ["365", "1 year"],
];
const POLL_MS = 4000;
const POLL_LIMIT = 30; // about two minutes, then stop and say so

function when(iso) {
  return new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

function fmtSize(n) {
  if (!n) return "";
  return n < 1024 * 1024 ? `${Math.max(1, Math.round(n / 1024))} KB` : `${(n / 1024 / 1024).toFixed(1)} MB`;
}

async function fetchExport(id) {
  const res = await fetch(`/api/v1/account/exports/${id}/download`, { credentials: "same-origin", cache: "no-store" });
  if (!res.ok) {
    let body = null;
    try {
      body = await res.json();
    } catch {
      body = null;
    }
    throw new ApiError(res.status, body);
  }
  const name = /filename="([^"]+)"/.exec(res.headers.get("Content-Disposition") || "")?.[1] || "ultron-export.zip";
  return { blob: await res.blob(), name };
}

function saveBlob({ blob, name }) {
  const url = URL.createObjectURL(blob);
  const a = h("a", { href: url, download: name, class: "visually-hidden" }, "Download");
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

function exportBlock(data, alert) {
  const status = h("div", { class: "stack", "aria-live": "polite" });
  const request = h("button", { type: "button", class: "btn btn--secondary" }, "Export my data");
  let polls = 0;

  const render = (exports) => {
    const latest = exports.find((e) => e.status !== "expired");
    if (!latest) {
      status.replaceChildren();
      return null;
    }
    if (latest.status === "pending") {
      status.replaceChildren(h("p", { class: "panel__meta" }, `Requested ${when(latest.created_at)}. Preparing your file…`));
    } else if (latest.status === "failed") {
      status.replaceChildren(h("p", { class: "field__error" }, "That export couldn't be prepared. Please request it again."));
    } else {
      const btn = h("button", { type: "button", class: "btn btn--primary btn--sm" }, "Download");
      btn.addEventListener("click", async () => {
        btn.disabled = true;
        try {
          const file = await withReauth(() => fetchExport(latest.id), alert, "Downloading your data needs a recent password check.");
          if (file) {
            saveBlob(file);
            announce("Download started.");
          }
        } catch (err) {
          showError(err, { alert });
        } finally {
          btn.disabled = false;
        }
      });
      status.replaceChildren(
        h("p", { class: "panel__meta" }, `Ready ${fmtSize(latest.size_bytes)} · available until ${when(latest.expires_at)}`),
        h("div", { class: "fact-form__actions" }, btn),
      );
    }
    return latest;
  };

  const poll = async () => {
    polls += 1;
    try {
      const d = await api.get("/account/data");
      const latest = render(d.exports);
      if (latest?.status === "pending") {
        if (polls < POLL_LIMIT) setTimeout(poll, POLL_MS);
        else status.replaceChildren(h("p", { class: "panel__meta" }, "Still preparing. Come back to this page in a little while."));
      } else if (latest?.status === "ready") {
        announce("Your data export is ready to download.");
      }
    } catch {
      /* the page shows the last known state; nothing to do */
    }
  };

  request.addEventListener("click", async () => {
    alert.hide();
    request.disabled = true;
    try {
      const r = await withReauth(() => api.post("/account/exports"), alert, "Exporting your data needs a recent password check.");
      if (r) {
        polls = 0;
        render([r]);
        setTimeout(poll, POLL_MS);
      }
    } catch (err) {
      showError(err, { alert });
    } finally {
      request.disabled = false;
    }
  });

  if (render(data.exports)?.status === "pending") setTimeout(poll, POLL_MS);
  return h(
    "div",
    { class: "stack" },
    h("h3", { class: "iv-subhead" }, "Download your data"),
    h("p", { class: "panel__meta" }, `One ZIP file with your profile, resumes, career data, roadmaps, interviews, practice and learning documents. It stays available for ${data.export_ttl_hours} hours.`),
    h("div", { class: "fact-form__actions" }, request),
    status,
  );
}

function retentionBlock(data, alert) {
  const select = (id, value) =>
    h("select", { id, class: "input" }, KEEP.map(([v, l]) => h("option", { value: v, selected: String(value ?? "") === v }, l)));
  const interviews = select("ret-int", data.retention.interviews_days);
  const practice = select("ret-pr", data.retention.practice_days);
  const save = h("button", { type: "submit", class: "btn btn--secondary btn--sm" }, "Save history settings");
  const form = h(
    "form",
    { class: "stack", novalidate: true },
    h("h3", { class: "iv-subhead" }, "Keep my history"),
    h("p", { class: "panel__meta" }, "Older items are deleted automatically once a day. Unfinished interviews are never removed."),
    h("div", { class: "field" }, h("label", { for: "ret-int" }, "Interviews and reports"), interviews),
    h("div", { class: "field" }, h("label", { for: "ret-pr" }, "Speaking practice"), practice),
    h("div", { class: "fact-form__actions" }, save),
  );
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    alert.hide();
    save.disabled = true;
    const num = (el) => (el.value ? Number(el.value) : null);
    try {
      await api.put("/account/retention", { interviews_days: num(interviews), practice_days: num(practice) });
      alert.show("Saved.", "success");
      announce("History settings saved.");
    } catch (err) {
      showError(err, { alert });
    } finally {
      save.disabled = false;
    }
  });
  return form;
}

function deletionStatus(data) {
  const d = data.deletions;
  if (!d.deleted_items) return null;
  const lines = [`${d.deleted_items} item${d.deleted_items === 1 ? "" : "s"} deleted from ULTRON.`];
  if (d.backup_copies_pending) lines.push(`Copies inside encrypted backups expire by ${fmtDate(d.backups_clear_by)}.`);
  return h("p", { class: "panel__meta" }, lines.join(" "));
}

function deleteAccountDialog() {
  const googleOnly = currentUser()?.has_password === false;
  const pw = h("input", { id: "del-pw", class: "input", type: "password", autocomplete: "current-password", required: true });
  const confirm = h("input", { id: "del-confirm", class: "input", autocomplete: "off", required: true, "aria-describedby": "del-confirm-hint" });
  const err = h("p", { class: "field__error", id: "del-err", role: "alert" });
  const go = h("button", { type: "submit", class: "btn btn--danger btn--sm" }, "Delete account");
  const cancel = h("button", { type: "button", class: "btn btn--secondary btn--sm" }, "Cancel");
  const form = h(
    "form",
    { class: "stack", novalidate: true },
    h("h2", { id: "del-h" }, "Delete your account?"),
    h("p", { class: "panel__meta" }, "Everything is removed now. This can't be undone. Download your data first if you want a copy."),
    googleOnly
      ? h("p", { class: "panel__meta" }, "You sign in with Google. If we ask, ", h("a", { href: googleReauthUrl() }, "confirm with Google"), " first, then come back and delete.")
      : h("div", { class: "field" }, h("label", { for: "del-pw" }, "Password"), pw),
    h("div", { class: "field" }, h("label", { for: "del-confirm" }, "Type DELETE to confirm"), h("p", { class: "field__hint", id: "del-confirm-hint" }, "Capital letters."), confirm),
    err,
    h("div", { class: "fact-form__actions" }, go, cancel),
  );
  const dlg = h("dialog", { class: "dialog", "aria-labelledby": "del-h" }, form);
  cancel.addEventListener("click", () => dlg.close());
  dlg.addEventListener("close", () => dlg.remove());
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    err.textContent = "";
    if (confirm.value.trim().toUpperCase() !== "DELETE") {
      err.textContent = "Type DELETE to confirm.";
      confirm.focus();
      return;
    }
    go.disabled = true;
    try {
      await api.post("/account/delete", googleOnly ? { confirm: confirm.value } : { password: pw.value, confirm: confirm.value });
      dlg.close();
      resetNotifications();
      sessionEnded();
      navigate("/login?deleted=1", { replace: true });
      announce("Your account was deleted.");
    } catch (ex) {
      err.textContent = ex instanceof ApiError ? ex.message : "That didn't work. Nothing was deleted.";
      go.disabled = false;
    }
  });
  document.body.append(dlg);
  dlg.showModal();
  (googleOnly ? confirm : pw).focus();
}

export function dataPanel() {
  const alert = alertBox();
  const body = h("div", { class: "stack" }, h("p", { class: "panel__meta" }, "Loading…"));
  const section = h("section", { class: "panel", "aria-labelledby": "p-data" }, h("h2", { id: "p-data" }, "Data and privacy"), alert, body);
  api
    .get("/account/data")
    .then((data) => {
      const del = h("button", { type: "button", class: "btn btn--danger" }, "Delete my account…");
      del.addEventListener("click", deleteAccountDialog);
      body.replaceChildren(
        ...[
          exportBlock(data, alert),
          retentionBlock(data, alert),
          deletionStatus(data),
          h(
            "div",
            { class: "stack" },
            h("h3", { class: "iv-subhead" }, "Delete account"),
            h("p", { class: "panel__meta" }, `Removes your account and everything in it right away. Copies inside encrypted backups expire within ${data.backup_retention_days} days. Accounts unused for ${data.inactive_account_months} months are deleted after an email notice.`),
            h("div", { class: "fact-form__actions" }, del),
          ),
        ].filter(Boolean),
      );
    })
    .catch((err) => {
      body.replaceChildren();
      showError(err, { alert });
    });
  return section;
}

