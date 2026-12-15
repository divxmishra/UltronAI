// Profile fact sections: confirmed list with edit/delete/history, add form, and the review
// queue for suggestions (accept / edit / reject) with source evidence and conflicts.
import { api } from "../../core/api.js";
import { announce } from "../../core/a11y.js";
import { h } from "../../core/dom.js";
import { alertBox, showError } from "../../core/form.js";
import { disclosure, fmtDate, fmtMonth, fmtRange, pill, schemaForm } from "../../core/ui.js";

const LEVELS = [
  ["beginner", "Beginner"],
  ["intermediate", "Intermediate"],
  ["advanced", "Advanced"],
];

export const KINDS = {
  education: {
    title: "Education",
    noun: "education",
    empty: "No education added. Any qualification counts — or none.",
    schema: [
      { name: "qualification", label: "Qualification", required: true, max: 160, placeholder: "e.g. B.Tech, Class 12, Diploma" },
      {
        name: "level",
        label: "Level",
        type: "select",
        options: [
          ["none", "No formal qualification"],
          ["secondary", "Class 10"],
          ["higher_secondary", "Class 12"],
          ["certificate", "Certificate"],
          ["diploma", "Diploma"],
          ["undergraduate", "Bachelor's"],
          ["postgraduate", "Master's"],
          ["doctorate", "Doctorate"],
          ["other", "Other"],
        ],
      },
      {
        name: "status",
        label: "Status",
        type: "select",
        required: true,
        options: [
          ["completed", "Completed"],
          ["pursuing", "Pursuing"],
          ["awaiting_results", "Awaiting results"],
          ["on_hold", "On hold"],
          ["discontinued", "Discontinued"],
          ["no_formal_qualification", "No formal qualification"],
        ],
      },
      { name: "field_of_study", label: "Field of study", max: 120 },
      { name: "institution", label: "Institution", max: 200 },
      { name: "start_month", label: "Start", type: "month" },
      { name: "end_month", label: "End", type: "month" },
      { name: "expected_completion", label: "Expected completion", type: "month" },
      {
        name: "grading_system",
        label: "Grading system",
        type: "select",
        options: [
          ["cgpa_10", "CGPA (out of 10)"],
          ["cgpa_4", "CGPA (out of 4)"],
          ["percentage", "Percentage"],
          ["gpa_4", "GPA (out of 4)"],
          ["grade", "Grade/Division"],
          ["pass_fail", "Pass/Fail"],
          ["other", "Other"],
          ["none", "Not graded"],
        ],
      },
      { name: "score", label: "Score", max: 32, hint: "Exactly as on your marksheet. We never convert it." },
      { name: "active_backlogs", label: "Active backlogs", type: "number", min: 0, maxValue: 99 },
    ],
    title_of: (f) => f.qualification,
    meta_of: (f) =>
      [f.field_of_study, f.institution, label(KINDS.education.schema, "status", f.status), fmtRange(f.start_month, f.end_month), f.score ? `${f.score} (${label(KINDS.education.schema, "grading_system", f.grading_system)})` : null]
        .filter(Boolean)
        .join(" · "),
  },
  skills: {
    title: "Skills",
    noun: "skill",
    empty: "No skills yet. Add the ones you can show evidence for.",
    schema: [
      { name: "name", label: "Skill", required: true, max: 80, placeholder: "e.g. SQL, Tally, Communication" },
      { name: "level", label: "Level", type: "select", options: LEVELS },
      { name: "evidence", label: "Evidence", type: "textarea", max: 4000, hint: "Where you used it. Helps explain your matches.", wide: true },
    ],
    title_of: (f) => f.name,
    meta_of: (f) => [label(KINDS.skills.schema, "level", f.level), f.evidence].filter(Boolean).join(" · "),
  },
  experience: {
    title: "Experience",
    noun: "experience",
    empty: "No experience added. Internships, academic and personal work count too.",
    schema: [
      {
        name: "kind",
        label: "Type",
        type: "select",
        required: true,
        options: [
          ["employment", "Job"],
          ["internship", "Internship"],
          ["academic", "Academic"],
          ["personal", "Personal"],
        ],
      },
      { name: "title", label: "Title", required: true, max: 160 },
      { name: "organization", label: "Organisation", max: 200 },
      { name: "location", label: "Location", max: 120 },
      { name: "start_month", label: "Start", type: "month" },
      { name: "end_month", label: "End", type: "month" },
      { name: "is_current", label: "I currently do this", type: "checkbox" },
      { name: "skills_used", label: "Skills used", type: "tags", hint: "Comma-separated.", wide: true },
      { name: "description", label: "What you did", type: "textarea", max: 4000, wide: true },
    ],
    title_of: (f) => f.title,
    meta_of: (f) =>
      [label(KINDS.experience.schema, "kind", f.kind), f.organization, fmtRange(f.start_month, f.end_month, f.is_current)].filter(Boolean).join(" · "),
  },
  projects: {
    title: "Projects",
    noun: "project",
    empty: "No projects yet. Academic and personal projects are welcome.",
    schema: [
      { name: "name", label: "Project name", required: true, max: 160 },
      { name: "role", label: "Your role", max: 120 },
      { name: "url", label: "Link", type: "url", max: 500, hint: "Starts with https://" },
      { name: "start_month", label: "Start", type: "month" },
      { name: "end_month", label: "End", type: "month" },
      { name: "skills_used", label: "Skills used", type: "tags", hint: "Comma-separated.", wide: true },
      { name: "description", label: "Description", type: "textarea", max: 4000, wide: true },
    ],
    title_of: (f) => f.name,
    meta_of: (f) => [f.role, fmtRange(f.start_month, f.end_month), (f.skills_used || []).join(", ")].filter(Boolean).join(" · "),
  },
  certifications: {
    title: "Certifications",
    noun: "certification",
    empty: "No certifications added.",
    schema: [
      { name: "name", label: "Certification", required: true, max: 200 },
      { name: "issuer", label: "Issuer", max: 200 },
      { name: "issued_month", label: "Issued", type: "month" },
      { name: "expires_month", label: "Expires", type: "month" },
      { name: "credential_id", label: "Credential ID", max: 120 },
      { name: "url", label: "Link", type: "url", max: 500 },
    ],
    title_of: (f) => f.name,
    meta_of: (f) => [f.issuer, fmtMonth(f.issued_month)].filter(Boolean).join(" · "),
  },
};

function label(schema, name, value) {
  const spec = schema.find((s) => s.name === name);
  return spec?.options?.find(([v]) => v === value)?.[1] || value || "";
}

const EVIDENCE = { declared: "You added this", document: "From your document", corroborated: "Corroborated" };

function factForm(kind, values, { submitLabel, onSubmit, onCancel }) {
  const def = KINDS[kind];
  const { fields, nodes, read } = schemaForm(def.schema, values);
  const alert = alertBox();
  const submit = h("button", { type: "submit", class: "btn btn--primary btn--sm" }, submitLabel);
  const form = h(
    "form",
    { class: "fact-form", novalidate: true },
    alert,
    h("div", { class: "fact-form__grid" }, nodes),
    h(
      "div",
      { class: "fact-form__actions" },
      submit,
      onCancel ? h("button", { type: "button", class: "btn btn--ghost btn--sm", onclick: onCancel }, "Cancel") : null,
    ),
  );
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    alert.hide();
    Object.values(fields).forEach((f) => f.setError(""));
    const missing = Object.values(fields).filter((f) => f.spec.required && !f.input.value.trim());
    if (missing.length) {
      missing.forEach((f) => f.setError("This field is required."));
      missing[0].input.focus();
      return;
    }
    submit.disabled = true;
    try {
      await onSubmit(read());
    } catch (err) {
      showError(err, { fields, alert });
    } finally {
      submit.disabled = false;
    }
  });
  queueMicrotask(() => nodes[0]?.input?.focus());
  return form;
}

/** A full section: confirmed items + add button. `onChange` refreshes summaries. */
export function factSection(kind, { onChange, compact = false } = {}) {
  const def = KINDS[kind];
  const headingId = `h-${kind}`;
  const list = h("ul", { class: "facts", role: "list" });
  const alert = alertBox();
  const addBtn = h("button", { type: "button", class: "btn btn--secondary btn--sm" }, `Add ${def.noun}`);
  const formSlot = h("div");
  const section = h(
    "section",
    { class: "panel", "aria-labelledby": headingId },
    h("div", { class: "panel__head" }, h("h2", { id: headingId }, def.title), addBtn),
    alert,
    formSlot,
    list,
  );

  async function refresh() {
    try {
      const items = await api.get(`/profile/${kind}?state=confirmed`);
      render(items);
    } catch (err) {
      showError(err, { alert });
    }
  }

  function render(items) {
    if (!items.length) {
      list.replaceChildren(h("li", { class: "facts__empty" }, def.empty));
      return;
    }
    list.replaceChildren(...items.map(item));
  }

  function item(f) {
    const li = h("li", { class: "facts__item" });
    const view = () =>
      li.replaceChildren(
        h(
          "div",
          { class: "facts__body" },
          h("p", { class: "facts__title" }, def.title_of(f)),
          def.meta_of(f) ? h("p", { class: "facts__meta" }, def.meta_of(f)) : null,
          compact ? null : h("p", { class: "facts__prov" }, EVIDENCE[f.evidence_level] || f.evidence_level, f.decided_at ? ` · ${fmtDate(f.decided_at)}` : ""),
          compact ? null : historyToggle(kind, f.id),
        ),
        h(
          "div",
          { class: "facts__actions" },
          h("button", { type: "button", class: "btn btn--ghost btn--sm", "aria-label": `Edit ${def.title_of(f)}`, onclick: edit }, "Edit"),
          h("button", { type: "button", class: "btn btn--ghost btn--sm", "aria-label": `Remove ${def.title_of(f)}`, onclick: remove }, "Remove"),
        ),
      );
    const edit = () =>
      li.replaceChildren(
        factForm(kind, f, {
          submitLabel: "Save",
          onCancel: view,
          onSubmit: async (values) => {
            f = await api.patch(`/profile/${kind}/${f.id}`, values);
            announce("Saved.");
            view();
            onChange?.();
          },
        }),
      );
    const remove = async () => {
      if (!window.confirm(`Remove "${def.title_of(f)}" from your profile?`)) return;
      try {
        await api.del(`/profile/${kind}/${f.id}`);
        announce("Removed.");
        await refresh();
        onChange?.();
      } catch (err) {
        showError(err, { alert });
      }
    };
    view();
    return li;
  }

  addBtn.addEventListener("click", () => {
    addBtn.hidden = true;
    const close = () => {
      formSlot.replaceChildren();
      addBtn.hidden = false;
      addBtn.focus();
    };
    formSlot.replaceChildren(
      factForm(kind, {}, {
        submitLabel: `Add ${def.noun}`,
        onCancel: close,
        onSubmit: async (values) => {
          await api.post(`/profile/${kind}`, values);
          announce(`${def.title_of(values)} added.`);
          close();
          await refresh();
          onChange?.();
        },
      }),
    );
  });

  refresh();
  section.refresh = refresh;
  return section;
}

function historyToggle(kind, id) {
  const body = h("ol", { class: "history" });
  const d = disclosure("History", body);
  d.addEventListener("toggle", async () => {
    if (!d.open || body.childElementCount) return;
    try {
      const events = await api.get(`/profile/${kind}/${id}/history`);
      body.replaceChildren(
        ...events.map((e) => h("li", {}, `${ACTIONS[e.action] || e.action} · ${fmtDate(e.created_at)}`, changes(e))),
      );
    } catch {
      body.replaceChildren(h("li", {}, "History couldn't be loaded."));
    }
  });
  return d;
}

const ACTIONS = { create: "Added", update: "Edited", delete: "Removed", propose: "Suggested", confirm: "Accepted", reject: "Rejected", replace: "Replaced by accepted suggestion" };

function changes(e) {
  if (!e.before || !e.after) return null;
  const diffs = Object.keys(e.after).filter((k) => k !== "review_state" && JSON.stringify(e.before[k]) !== JSON.stringify(e.after[k]));
  if (!diffs.length) return null;
  return h("span", { class: "history__diff" }, ` (${diffs.map((k) => `${k.replace(/_/g, " ")}: ${fmt(e.before[k])} → ${fmt(e.after[k])}`).join("; ")})`);
}

const fmt = (v) => (v === null || v === undefined || v === "" ? "—" : Array.isArray(v) ? v.join(", ") || "—" : String(v));

/** Review queue for suggestions across all kinds. Renders nothing when empty. */
export function reviewQueue({ onChange } = {}) {
  const wrap = h("section", { class: "panel panel--review", "aria-labelledby": "h-review", hidden: true });
  const list = h("ul", { class: "facts", role: "list" });
  const alert = alertBox();
  wrap.append(
    h("div", { class: "panel__head" }, h("h2", { id: "h-review" }, "Review suggestions")),
    h("p", { class: "panel__meta" }, "Nothing here is in your profile until you accept it."),
    alert,
    list,
  );

  async function refresh() {
    try {
      const all = await Promise.all(Object.keys(KINDS).map(async (k) => (await api.get(`/profile/${k}?state=proposed`)).map((f) => ({ kind: k, f }))));
      const items = all.flat();
      wrap.hidden = items.length === 0;
      list.replaceChildren(...items.map(({ kind, f }) => proposal(kind, f)));
    } catch (err) {
      wrap.hidden = false;
      showError(err, { alert });
    }
  }

  function proposal(kind, f) {
    const def = KINDS[kind];
    const li = h("li", { class: "facts__item facts__item--proposal" });
    const decide = async (decision, edits) => {
      await api.post(`/profile/${kind}/${f.id}/decision`, { decision, edits });
      announce(decision === "confirm" ? "Accepted." : "Rejected.");
      await refresh();
      onChange?.();
    };
    const view = () =>
      li.replaceChildren(
        h(
          "div",
          { class: "facts__body" },
          h("p", { class: "facts__title" }, def.title_of(f), pill(def.title.replace(/s$/, ""))),
          def.meta_of(f) ? h("p", { class: "facts__meta" }, def.meta_of(f)) : null,
          h(
            "p",
            { class: "facts__prov" },
            EVIDENCE[f.evidence_level] || f.evidence_level,
            f.confidence !== null && f.confidence !== undefined ? ` · confidence ${Math.round(f.confidence * 100)}%` : "",
          ),
          f.conflicts_with ? h("p", { class: "facts__warn" }, "Differs from what's already in your profile. Accepting replaces it.") : null,
          f.uncertain_fields?.length ? h("p", { class: "facts__warn" }, `Please check: ${f.uncertain_fields.join(", ").replace(/_/g, " ")}`) : null,
          f.source_excerpt ? disclosure("Source text", h("blockquote", { class: "excerpt" }, f.source_excerpt)) : null,
        ),
        h(
          "div",
          { class: "facts__actions" },
          h("button", { type: "button", class: "btn btn--primary btn--sm", "aria-label": `Accept ${def.title_of(f)}`, onclick: () => decide("confirm").catch((err) => showError(err, { alert })) }, "Accept"),
          h("button", { type: "button", class: "btn btn--ghost btn--sm", "aria-label": `Edit ${def.title_of(f)} before accepting`, onclick: edit }, "Edit"),
          h("button", { type: "button", class: "btn btn--ghost btn--sm", "aria-label": `Reject ${def.title_of(f)}`, onclick: () => decide("reject").catch((err) => showError(err, { alert })) }, "Reject"),
        ),
      );
    const edit = () =>
      li.replaceChildren(
        factForm(kind, f, {
          submitLabel: "Accept",
          onCancel: view,
          onSubmit: (values) => {
            // Only changed fields count as edits, so unchanged suggestions keep their provenance.
            const edits = Object.fromEntries(Object.entries(values).filter(([k, v]) => JSON.stringify(v ?? null) !== JSON.stringify(f[k] ?? null)));
            return decide("confirm", Object.keys(edits).length ? edits : null);
          },
        }),
      );
    view();
    return li;
  }

  refresh();
  wrap.refresh = refresh;
  return wrap;
}
