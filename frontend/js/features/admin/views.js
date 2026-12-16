// Admin Console (CLAUDE.md §17). Separate from user navigation; every request is permission-
// checked on the server. Tabs appear only for permissions the admin holds. Sensitive actions
// ask for the password again. No private user content is ever shown here.
import { announce } from "../../core/a11y.js";
import { api, ApiError } from "../../core/api.js";
import { h } from "../../core/dom.js";
import { alertBox, showError } from "../../core/form.js";
import { emptyState, fmtDate, load, pageHeader, pill } from "../../core/ui.js";

const TABS = [
  ["overview", "Overview", null],
  ["users", "Users", "users.read"],
  ["providers", "AI providers", "providers.read"],
  ["sources", "Job sources", "sources.read"],
  ["security", "Security", "security.read"],
  ["system", "System health", "system.read"],
  ["feedback", "Feedback", "support.manage"],
  ["audit", "Audit log", "audit.read"],
];

const fmtBytes = (n) => (n === null || n === undefined ? "not measured" : n > 1e9 ? `${(n / 1e9).toFixed(1)} GB` : n > 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.round(n / 1e3)} KB`);
const when = (iso) => (iso ? fmtDate(iso) : "—");

function table(caption, head, rows) {
  if (!rows.length) return h("p", { class: "panel__meta" }, "Nothing to show.");
  return h(
    "div",
    { class: "ad-scroll", tabindex: "0", role: "region", "aria-label": `${caption} table` },
    h("table", { class: "pg-table" }, h("caption", { class: "visually-hidden" }, caption), h("thead", {}, h("tr", {}, head.map((x) => h("th", { scope: "col" }, x || h("span", { class: "visually-hidden" }, "Actions"))))), h("tbody", {}, rows.map((r) => h("tr", {}, r.map((c) => h("td", {}, c)))))),
  );
}

/** Run a sensitive action; if the server asks for the password, prompt and retry once. */
async function sensitive(fn, alert) {
  try {
    return await fn();
  } catch (err) {
    if (!(err instanceof ApiError) || err.code !== "reauth_required") throw err;
    const ok = await askPassword();
    if (!ok) {
      alert.show("Action cancelled. Nothing changed.", "error");
      return null;
    }
    return await fn();
  }
}

function askPassword() {
  return new Promise((resolve) => {
    const input = h("input", { id: "ad-pw", class: "input", type: "password", autocomplete: "current-password", required: true });
    const err = h("p", { class: "field__error", id: "ad-pw-err", "aria-live": "polite" });
    const dlg = h(
      "dialog",
      { class: "ad-dialog", "aria-labelledby": "ad-pw-h" },
      h(
        "form",
        { method: "dialog", class: "stack" },
        h("h2", { id: "ad-pw-h" }, "Confirm your password"),
        h("p", { class: "panel__meta" }, "Changes in the admin console need a recent password check."),
        h("div", { class: "field" }, h("label", { for: "ad-pw" }, "Password"), input, err),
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

function reasonField(id) {
  return h("input", { id, class: "input input--sm", minlength: 3, maxlength: 300, placeholder: "Reason (kept in the audit log)" });
}

// ── tabs ─────────────────────────────────────────────────────────────────────────────────

function overviewTab() {
  const slot = h("div");
  load(slot, () => api.get("/admin/overview"), (o) =>
    h(
      "div",
      { class: "ad-tiles" },
      [
        ["Users", `${o.users.total} total · ${o.users.verified} verified · ${o.users.restricted} restricted`],
        ["Signed in, last 7 days", String(o.users.signed_in_last_7_days)],
        ["Queue", `${o.queue.queued} queued · ${o.queue.running} running · ${o.queue.dead} failed for good`],
        ["AI providers", `${o.providers.usable} of ${o.providers.registered} usable · ${o.providers.disabled_by_admin} disabled by admin`],
        ["Job sources", Object.entries(o.sources).map(([k, v]) => `${v} ${k}`).join(" · ")],
        ["Open feedback", String(o.feedback_open)],
      ].map(([k, v]) => h("div", { class: "iv-tile" }, h("p", { class: "iv-tile__label" }, k), h("p", {}, v))),
    ),
  );
  return slot;
}

function usersTab(perms) {
  const alert = alertBox();
  const q = h("input", { id: "ad-q", class: "input input--sm", type: "search", maxlength: 120 });
  const st = h("select", { id: "ad-st", class: "input input--sm" }, [["", "Any status"], ["active", "Active"], ["restricted", "Restricted"]].map(([v, l]) => h("option", { value: v }, l)));
  const list = h("div");
  const detail = h("div");
  const search = () => {
    const params = new URLSearchParams();
    if (q.value.trim()) params.set("q", q.value.trim());
    if (st.value) params.set("status", st.value);
    load(list, () => api.get(`/admin/users?${params}`), (r) =>
      h("div", {}, h("p", { class: "panel__meta" }, `${r.total} account${r.total === 1 ? "" : "s"}`), table("Users", ["Email", "Status", "Verified", "Joined", "Last sign-in", ""], r.users.map((u) => [u.email, pill(u.status), u.verified ? "yes" : "no", when(u.created_at), when(u.last_login_at), h("button", { type: "button", class: "btn btn--secondary btn--sm", "aria-label": `Open ${u.email}`, onclick: () => openUser(u.id) }, "Open")]))),
    );
  };
  const openUser = (id) =>
    load(detail, () => api.get(`/admin/users/${id}`), (u) => {
      const reason = reasonField("ad-reason");
      const canRestrict = perms.includes("users.restrict") && u.role !== "admin";
      const act = async (verb) => {
        alert.hide();
        if (reason.value.trim().length < 3) {
          alert.show("Add a short reason first.");
          reason.focus();
          return;
        }
        try {
          const r = await sensitive(() => api.post(`/admin/users/${id}/${verb}`, { reason: reason.value.trim() }), alert);
          if (r) {
            announce(`Account ${r.status}.`);
            openUser(id);
            search();
          }
        } catch (err) {
          showError(err, { alert });
        }
      };
      return h(
        "section",
        { class: "panel", "aria-labelledby": "ad-user" },
        h("h3", { id: "ad-user" }, u.email),
        h("p", { class: "panel__meta" }, `Status ${u.status} · role ${u.role} · ${u.active_sessions} active session(s) · resumes ${u.usage.resumes} · interviews ${u.usage.interviews} · documents ${u.usage.learning_documents}`),
        h("p", { class: "panel__meta" }, "Private content (resumes, answers, documents) is not available in the console."),
        canRestrict
          ? h("div", { class: "fact-form__actions" }, h("label", { for: "ad-reason", class: "visually-hidden" }, "Reason"), reason, u.status === "active" ? h("button", { type: "button", class: "btn btn--secondary btn--sm", onclick: () => act("restrict") }, "Restrict temporarily") : h("button", { type: "button", class: "btn btn--secondary btn--sm", onclick: () => act("unrestrict") }, "Lift restriction"))
          : null,
        h("h4", { class: "iv-subhead" }, "Security events"),
        table("Security events", ["Event", "When"], u.security_events.map((e) => [e.type, when(e.at)])),
        h("h4", { class: "iv-subhead" }, "Admin actions"),
        table("Admin actions", ["Action", "By", "When"], u.admin_actions.map((e) => [e.action, e.actor, when(e.created_at)])),
      );
    });
  const form = h("form", { class: "fact-form__actions", role: "search" }, h("label", { for: "ad-q" }, "Email contains"), q, h("label", { for: "ad-st" }, "Status"), st, h("button", { type: "submit", class: "btn btn--primary btn--sm" }, "Search"));
  form.addEventListener("submit", (e) => {
    e.preventDefault();
    search();
  });
  search();
  return h("div", { class: "stack" }, alert, form, list, detail);
}

function providersTab(perms) {
  const alert = alertBox();
  const slot = h("div");
  const manage = perms.includes("providers.manage");
  const render = (items) =>
    table(
      "AI providers",
      ["Provider", "Status", "Usable", "Why not", "Last 24 h", manage ? "Kill switch" : ""],
      items.map((p) => {
        let ctl = "";
        if (manage) {
          const reason = reasonField(`ad-pr-${p.id}`);
          ctl = h("div", { class: "ad-inline" }, h("label", { for: `ad-pr-${p.id}`, class: "visually-hidden" }, `Reason for ${p.name}`), reason, h("button", { type: "button", class: "btn btn--secondary btn--sm", onclick: async () => {
            alert.hide();
            if (reason.value.trim().length < 3) return alert.show("Add a short reason first.");
            try {
              const r = await sensitive(() => api.post(`/admin/providers/${p.id}`, { disabled: !p.admin_disabled, reason: reason.value.trim() }), alert);
              if (r) {
                announce("Provider updated.");
                slot.replaceChildren(render(r));
              }
            } catch (err) {
              showError(err, { alert });
            }
          } }, p.admin_disabled ? "Enable" : "Disable"));
        }
        return [h("span", {}, p.name, h("br"), h("small", { class: "panel__meta" }, p.capabilities.join(", "))), pill(p.status), p.usable ? "yes" : "no", p.admin_disabled ? `disabled by admin: ${p.control_reason || ""}` : p.reason || "—", Object.entries(p.last_24h).map(([k, v]) => `${k} ${v}`).join(", ") || "none", ctl];
      }),
    );
  load(slot, () => api.get("/admin/providers"), render);
  return h("div", { class: "stack" }, alert, h("p", { class: "panel__meta" }, "Disabling stops new calls immediately. There is never an automatic switch to another provider, and no paid provider exists."), slot);
}

function sourcesTab(perms) {
  const alert = alertBox();
  const slot = h("div");
  const manage = perms.includes("sources.manage");
  const render = (items) =>
    items.length
      ? table("Job sources", ["Source", "Method", "State", "Health", "Last success", "Failures", manage ? "Action" : ""], items.map((s) => {
          let ctl = "";
          if (manage) {
            const reason = reasonField(`ad-src-${s.id}`);
            const actions = s.state === "approved" ? ["pause", "disable"] : s.state === "paused" ? ["resume", "disable"] : s.state === "disabled" ? [] : ["disable"];
            ctl = h("div", { class: "ad-inline" }, h("label", { for: `ad-src-${s.id}`, class: "visually-hidden" }, `Reason for ${s.name}`), reason, actions.map((a) => h("button", { type: "button", class: "btn btn--secondary btn--sm", onclick: async () => {
              alert.hide();
              if (reason.value.trim().length < 3) return alert.show("Add a short reason first.");
              try {
                const r = await sensitive(() => api.post(`/admin/sources/${s.id}`, { action: a, reason: reason.value.trim() }), alert);
                if (r) slot.replaceChildren(render(r));
              } catch (err) {
                showError(err, { alert });
              }
            } }, a[0].toUpperCase() + a.slice(1))));
          }
          return [h("span", {}, s.name, h("br"), h("small", { class: "panel__meta" }, s.domain)), s.method, pill(s.state), s.health, when(s.last_success_at), String(s.consecutive_failures), ctl];
        }))
      : emptyState({ iconName: "target", title: "No job sources registered", body: "Each source needs verified permission evidence and developer approval before it is added. None are approved yet." });
  load(slot, () => api.get("/admin/sources"), render);
  return h("div", { class: "stack" }, alert, slot);
}

function securityTab() {
  const slot = h("div");
  load(slot, () => api.get("/admin/security"), (items) => table("Security events", ["Event", "User", "When"], items.map((e) => [e.type, e.user_id ? e.user_id.slice(0, 8) : "—", when(e.at)])));
  return slot;
}

function systemTab() {
  const slot = h("div");
  load(slot, () => api.get("/admin/system"), (s) =>
    h(
      "div",
      { class: "stack" },
      h("div", { class: "ad-tiles" }, [
        ["Database", `ok · ${fmtBytes(s.database.size_bytes)}`],
        ["Disk", `${fmtBytes(s.disk.free_bytes)} free of ${fmtBytes(s.disk.total_bytes)}`],
        ["Memory", s.memory ? `${fmtBytes(s.memory.available_bytes)} free of ${fmtBytes(s.memory.total_bytes)}` : "not measured on this OS"],
        ["Load", s.load_average ? s.load_average.map((x) => x.toFixed(2)).join(" / ") : "not measured on this OS"],
        ["Stored files", fmtBytes(s.storage.bytes)],
        ["Queue", Object.entries(s.queue).map(([k, v]) => `${v} ${k}`).join(" · ")],
        ["Backups", s.backups.configured ? "configured" : s.backups.note],
        ["TLS", s.tls.note],
        ["Running since", fmtDate(s.app.started_at)],
      ].map(([k, v]) => h("div", { class: "iv-tile" }, h("p", { class: "iv-tile__label" }, k), h("p", {}, v)))),
      h("h3", { class: "iv-subhead" }, "Jobs that failed for good"),
      table("Failed jobs", ["Kind", "Attempts", "Error", "Created"], s.dead_jobs.map((j) => [j.kind, String(j.attempts), j.error_category || "—", when(j.created_at)])),
    ),
  );
  return slot;
}

function feedbackTab() {
  const alert = alertBox();
  const slot = h("div");
  const render = (items) =>
    items.length
      ? h("ul", { class: "rm-tasks", role: "list" }, items.map((i) => {
          const st = h("select", { id: `fb-${i.id}`, class: "input input--sm" }, ["open", "in_progress", "resolved", "closed"].map((v) => h("option", { value: v }, v.replace("_", " "))));
          st.value = i.status;
          const note = h("input", { id: `fbn-${i.id}`, class: "input input--sm", maxlength: 2000, value: i.admin_note || "" });
          return h(
            "li",
            { class: "rm-task" },
            h("div", { class: "rm-task__head" }, h("p", { class: "rm-task__title" }, i.message), pill(i.category)),
            h("p", { class: "panel__meta" }, `${when(i.created_at)} · ${Object.entries(i.diagnostics).map(([k, v]) => `${k}: ${v}`).join(" · ") || "no diagnostics"}`),
            h("div", { class: "rm-task__edit" }, h("label", { for: `fb-${i.id}` }, "Status"), st, h("label", { for: `fbn-${i.id}` }, "Note"), note, h("button", { type: "button", class: "btn btn--secondary btn--sm", onclick: async () => {
              try {
                await api.patch(`/admin/feedback/${i.id}`, { status: st.value, admin_note: note.value });
                announce("Feedback updated.");
              } catch (err) {
                showError(err, { alert });
              }
            } }, "Save")),
          );
        }))
      : h("p", { class: "panel__meta" }, "No feedback yet.");
  load(slot, () => api.get("/admin/feedback"), render);
  return h("div", { class: "stack" }, alert, slot);
}

function auditTab() {
  const slot = h("div");
  load(slot, () => api.get("/admin/audit"), (a) =>
    h(
      "div",
      { class: "stack" },
      h("p", { class: a.integrity.ok ? "notice" : "alert alert--error", role: a.integrity.ok ? null : "alert" }, a.integrity.ok ? `Integrity check passed (${a.integrity.checked} entries).` : `Integrity check FAILED at entry ${a.integrity.broken_at_seq}. Treat this as a security incident.`),
      table("Audit log", ["#", "Action", "By", "Target", "When"], a.events.map((e) => [String(e.seq), e.action, e.actor, e.target_id ? `${e.target_type} ${e.target_id.slice(0, 12)}` : "—", when(e.created_at)])),
    ),
  );
  return slot;
}

const RENDER = { overview: overviewTab, users: usersTab, providers: providersTab, sources: sourcesTab, security: securityTab, system: systemTab, feedback: feedbackTab, audit: auditTab };

export function adminView({ query }) {
  const slot = h("div");
  const root = h("div", { class: "page" }, pageHeader("Admin console", "Operations and support. Private user content is not shown here."), slot);
  load(slot, () => api.get("/admin/me"), (me) => {
    const allowed = TABS.filter(([, , perm]) => !perm || me.permissions.includes(perm));
    const tab = allowed.find(([id]) => id === query.get("tab"))?.[0] || "overview";
    return h(
      "div",
      { class: "stack" },
      h("nav", { class: "ad-tabs", "aria-label": "Admin sections" }, allowed.map(([id, label]) => h("a", { href: `#/admin?tab=${id}`, class: "ad-tab", "aria-current": id === tab ? "page" : null }, label))),
      h(
        "section",
        { class: "panel", "aria-labelledby": "ad-tab-h" },
        h("h2", { id: "ad-tab-h", class: "visually-hidden" }, allowed.find(([id]) => id === tab)[1]),
        RENDER[tab](me.permissions),
      ),
    );
  });
  return root;
}
