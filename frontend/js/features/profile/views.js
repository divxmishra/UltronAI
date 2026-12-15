// Profile workspace (/profile) and guided onboarding (/onboarding).
import { api } from "../../core/api.js";
import { announce, focusHeading } from "../../core/a11y.js";
import { h, icon } from "../../core/dom.js";
import { alertBox, showError } from "../../core/form.js";
import { navigate } from "../../core/router.js";
import { chipGroup, load, pageHeader, pill, schemaForm } from "../../core/ui.js";
import { factSection, reviewQueue } from "./facts.js";

export const WORK_MODES = [
  ["remote", "Remote"],
  ["hybrid", "Hybrid"],
  ["onsite", "On-site"],
];
export const JOB_TYPES = [
  ["full_time", "Full-time"],
  ["internship", "Internship"],
  ["apprenticeship", "Apprenticeship"],
  ["graduate_trainee", "Graduate / trainee"],
];

// ---------- goals ----------

export function goalsPanel({ onChange } = {}) {
  const list = h("ul", { class: "facts", role: "list" });
  const alert = alertBox();
  const { fields, nodes, read } = schemaForm([
    { name: "target_role", label: "Target role", required: true, max: 160, placeholder: "e.g. Data Analyst, Accounts Executive" },
  ]);
  const submit = h("button", { type: "submit", class: "btn btn--secondary btn--sm" }, "Add goal");
  const form = h("form", { class: "goal-form", novalidate: true }, nodes, submit);
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    fields.target_role.setError("");
    alert.hide();
    const v = read();
    if (!v.target_role) {
      fields.target_role.setError("Type a role.");
      fields.target_role.input.focus();
      return;
    }
    try {
      await api.post("/goals", v);
      fields.target_role.input.value = "";
      announce("Goal added.");
      await refresh();
      onChange?.();
    } catch (err) {
      showError(err, { fields, alert });
    }
  });

  async function refresh() {
    try {
      const goals = await api.get("/goals");
      list.replaceChildren(
        ...(goals.length
          ? goals.map((g) =>
              h(
                "li",
                { class: "facts__item" },
                h(
                  "div",
                  { class: "facts__body" },
                  h("p", { class: "facts__title" }, g.target_role, g.is_primary ? pill("Primary", "accent") : null, g.status !== "active" ? pill(g.status) : null),
                  h("p", { class: "facts__meta" }, g.role_slug ? "Matched to our role catalogue" : "Not in our role catalogue yet — kept as you typed it"),
                ),
                h(
                  "div",
                  { class: "facts__actions" },
                  g.is_primary || g.status !== "active"
                    ? null
                    : h("button", { type: "button", class: "btn btn--ghost btn--sm", "aria-label": `Make ${g.target_role} primary`, onclick: () => act(() => api.post(`/goals/${g.id}/primary`), "Primary goal changed.") }, "Make primary"),
                  h("button", { type: "button", class: "btn btn--ghost btn--sm", "aria-label": `Remove goal ${g.target_role}`, onclick: () => window.confirm(`Remove the goal "${g.target_role}"?`) && act(() => api.del(`/goals/${g.id}`), "Goal removed.") }, "Remove"),
                ),
              ),
            )
          : [h("li", { class: "facts__empty" }, "No goals yet. Add the role you're aiming for.")]),
      );
    } catch (err) {
      showError(err, { alert });
    }
  }

  async function act(fn, msg) {
    try {
      await fn();
      announce(msg);
      await refresh();
      onChange?.();
    } catch (err) {
      showError(err, { alert });
    }
  }

  refresh();
  return h(
    "section",
    { class: "panel", "aria-labelledby": "h-goals" },
    h("div", { class: "panel__head" }, h("h2", { id: "h-goals" }, "Career goals")),
    h("p", { class: "panel__meta" }, "One primary goal; others stay visible. The primary only changes when you change it."),
    alert,
    list,
    form,
  );
}

// ---------- preferences ----------

export function preferencesPanel(profile, { onSaved, submitLabel = "Save preferences" } = {}) {
  const alert = alertBox();
  const modes = chipGroup({ name: "work_modes", label: "Work mode", options: WORK_MODES, value: profile.work_modes });
  const types = chipGroup({ name: "job_types", label: "Opportunity types", options: JOB_TYPES, value: profile.job_types });
  const { fields, nodes, read } = schemaForm(
    [
      { name: "current_city", label: "Current city", max: 80 },
      { name: "target_cities", label: "Preferred cities", type: "tags", hint: "Comma-separated, e.g. Pune, Bengaluru" },
      { name: "open_to_relocation", label: "Open to relocating", type: "checkbox" },
      { name: "weekly_learning_hours", label: "Hours per week for learning", type: "number", min: 0, maxValue: 80 },
    ],
    profile,
  );
  const submit = h("button", { type: "submit", class: "btn btn--primary btn--sm" }, submitLabel);
  const form = h("form", { class: "fact-form", novalidate: true }, alert, h("div", { class: "fact-form__grid" }, nodes), modes, types, h("div", { class: "fact-form__actions" }, submit));
  const allFields = { ...fields, work_modes: modes, job_types: types };
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    alert.hide();
    Object.values(allFields).forEach((f) => f.setError(""));
    submit.disabled = true;
    try {
      const body = { ...read(), work_modes: modes.read(), job_types: types.read() };
      const saved = await api.patch("/profile", body);
      alert.show("Preferences saved.", "success");
      onSaved?.(saved);
    } catch (err) {
      showError(err, { fields: allFields, alert });
    } finally {
      submit.disabled = false;
    }
  });
  return h(
    "section",
    { class: "panel", "aria-labelledby": "h-prefs" },
    h("div", { class: "panel__head" }, h("h2", { id: "h-prefs" }, "Location & preferences")),
    h("p", { class: "panel__meta" }, "India only for now. Relocation is only considered if you tick it."),
    form,
  );
}

// ---------- profile page ----------

function summaryCard(p) {
  const confirmed = p.confirmed_at;
  return h(
    "section",
    { class: "summary", "aria-label": "Profile summary" },
    h(
      "ul",
      { class: "summary__counts", role: "list" },
      [
        ["Education", p.counts.education],
        ["Skills", p.counts.skills],
        ["Experience", p.counts.experience],
        ["Projects", p.counts.projects],
        ["Goals", p.counts.goals],
      ].map(([k, n]) => h("li", {}, h("strong", {}, String(n)), h("span", {}, k))),
    ),
    p.pending_review ? h("p", { class: "facts__warn" }, `${p.pending_review} suggestion${p.pending_review === 1 ? "" : "s"} waiting for your review.`) : null,
    p.missing.length
      ? h("p", { class: "panel__meta" }, `Recommendations are less precise until you add: ${p.missing.join(", ")}.`)
      : null,
    confirmed ? null : h("p", { class: "panel__meta" }, "Not yet confirmed."),
  );
}

export function profileView() {
  const summarySlot = h("div");
  const refreshSummary = () => load(summarySlot, () => api.get("/profile"), summaryCard);
  const review = reviewQueue({ onChange: () => { refreshSummary(); sections.forEach((s) => s.refresh()); } });
  const sections = ["education", "skills", "experience", "projects", "certifications"].map((k) => factSection(k, { onChange: refreshSummary }));
  const prefsSlot = h("div");
  load(prefsSlot, () => api.get("/profile"), (p) => preferencesPanel(p, { onSaved: refreshSummary }));
  refreshSummary();
  return h(
    "div",
    { class: "page" },
    pageHeader(
      "Your profile",
      "Everything here is yours to edit. Matches use confirmed details only.",
      h("a", { class: "btn btn--secondary btn--sm", href: "#/profile/resume" }, "Resumes"),
    ),
    summarySlot,
    review,
    goalsPanel({ onChange: refreshSummary }),
    ...sections,
    prefsSlot,
  );
}

// ---------- onboarding ----------

const STEPS = [
  { id: "start", title: "How do you want to start?" },
  { id: "education", title: "Education" },
  { id: "skills", title: "Skills" },
  { id: "experience", title: "Experience & projects" },
  { id: "goals", title: "Target roles" },
  { id: "preferences", title: "Location & preferences" },
  { id: "review", title: "Confirm your profile" },
];

export function onboardingView({ query }) {
  const root = h("div", { class: "page page--narrow onboarding" });
  let index = Math.max(0, STEPS.findIndex((s) => s.id === query.get("step")));

  async function go(i) {
    index = Math.max(0, Math.min(STEPS.length - 1, i));
    history.replaceState(null, "", `#/onboarding?step=${STEPS[index].id}`);
    // Saving the step lets a returning user resume where they left off.
    api.patch("/profile", { onboarding_step: STEPS[index].id === "review" ? "review" : STEPS[index].id }).catch(() => {});
    render();
    focusHeading(root);
  }

  function nav({ next = "Continue", skip = true } = {}) {
    return h(
      "div",
      { class: "onboarding__nav" },
      index > 0 ? h("button", { type: "button", class: "btn btn--ghost", onclick: () => go(index - 1) }, "Back") : h("span"),
      h(
        "div",
        { class: "onboarding__nav-right" },
        skip ? h("button", { type: "button", class: "btn btn--ghost", onclick: () => go(index + 1) }, "Skip for now") : null,
        h("button", { type: "button", class: "btn btn--primary", onclick: () => go(index + 1) }, next),
      ),
    );
  }

  function progress() {
    return h(
      "div",
      { class: "progress" },
      h("p", { class: "progress__label" }, `Step ${index + 1} of ${STEPS.length}`),
      h("progress", { max: String(STEPS.length), value: String(index + 1), "aria-label": `Step ${index + 1} of ${STEPS.length}` }),
    );
  }

  function render() {
    const step = STEPS[index];
    const body = [];
    if (step.id === "start") {
      body.push(
        h(
          "div",
          { class: "choice-grid" },
          h(
            "button",
            {
              type: "button",
              class: "choice",
              onclick: () => {
                api.patch("/profile", { setup_path: "manual" }).catch(() => {});
                go(1);
              },
            },
            icon("user"),
            h("span", { class: "choice__title" }, "Enter details myself"),
            h("span", { class: "choice__body" }, "About 5 minutes. No resume needed."),
          ),
          h(
            "button",
            { type: "button", class: "choice", onclick: () => navigate("/profile/resume") },
            icon("book"),
            h("span", { class: "choice__title" }, "Upload a resume"),
            h("span", { class: "choice__body" }, "PDF, DOCX, TXT, PPTX or Markdown. You review everything before it's saved."),
          ),
        ),
        h("p", { class: "panel__meta" }, "You can switch any time. Nothing is shared without your say."),
      );
    } else if (["education", "skills"].includes(step.id)) {
      body.push(factSection(step.id, { compact: true }), nav());
    } else if (step.id === "experience") {
      body.push(factSection("experience", { compact: true }), factSection("projects", { compact: true }), nav());
    } else if (step.id === "goals") {
      body.push(goalsPanel(), nav());
    } else if (step.id === "preferences") {
      const slot = h("div");
      load(slot, () => api.get("/profile"), (p) => preferencesPanel(p, { submitLabel: "Save", onSaved: () => announce("Saved.") }));
      body.push(slot, nav());
    } else {
      const slot = h("div");
      const alert = alertBox();
      load(slot, () => api.get("/profile"), (p) =>
        h(
          "div",
          { class: "panel" },
          summaryCard(p),
          h("p", {}, "Confirm to finish. You can change anything later from your profile."),
          alert,
          h(
            "div",
            { class: "onboarding__nav" },
            h("button", { type: "button", class: "btn btn--ghost", onclick: () => go(index - 1) }, "Back"),
            h(
              "button",
              {
                type: "button",
                class: "btn btn--primary",
                onclick: async () => {
                  try {
                    await api.post("/profile/confirm");
                    announce("Profile confirmed.");
                    navigate("/dashboard");
                  } catch (err) {
                    showError(err, { alert });
                  }
                },
              },
              "Confirm profile",
            ),
          ),
        ),
      );
      body.push(slot);
    }
    root.replaceChildren(progress(), h("header", { class: "page-head" }, h("h1", {}, step.title)), ...body);
  }

  render();
  return root;
}
