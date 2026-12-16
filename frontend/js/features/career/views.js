// Career Intelligence: role fit for goals (deterministic, explainable), suggestions with
// evidence, and job listings from verified sources only.
import { api } from "../../core/api.js";
import { h } from "../../core/dom.js";
import { alertBox, showError } from "../../core/form.js";
import { disclosure, emptyState, firstUseTip, fmtDate, load, pageHeader, pill, scoreMeter } from "../../core/ui.js";

const COMPONENT_LABEL = {
  required_skills: "Required skills",
  preferred_skills: "Preferred skills",
  experience: "Experience",
  education: "Education",
  location: "Location & work mode",
};

const STATUS_TEXT = { matched: "Have", transferable: "Related", missing: "Missing" };

function skillList(items, title) {
  if (!items.length) return null;
  return h(
    "div",
    { class: "skills-block" },
    h("h4", {}, title),
    h(
      "ul",
      { class: "skill-rows", role: "list" },
      items.map((m) =>
        h(
          "li",
          { class: `skill-row skill-row--${m.status}` },
          h("span", { class: "skill-row__status" }, STATUS_TEXT[m.status]),
          h("span", { class: "skill-row__name" }, m.requirement.join(" or ")),
          m.via ? h("span", { class: "skill-row__via" }, m.via) : null,
        ),
      ),
    ),
  );
}

export function fitDetails(data) {
  const r = data.result;
  return h(
    "div",
    { class: "fit" },
    h(
      "table",
      { class: "fit__table" },
      h("caption", { class: "visually-hidden" }, "How the score is calculated"),
      h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Part"), h("th", { scope: "col" }, "Weight"), h("th", { scope: "col" }, "Credit"), h("th", { scope: "col" }, "Why"))),
      h(
        "tbody",
        {},
        r.components.map((c) =>
          h(
            "tr",
            { class: c.applicable ? "" : "fit__na" },
            h("th", { scope: "row" }, COMPONENT_LABEL[c.key] || c.key),
            h("td", {}, c.applicable ? String(c.weight) : "—"),
            h("td", {}, c.applicable ? `${Math.round(c.credit * 100)}%` : "n/a"),
            h("td", {}, c.explanation),
          ),
        ),
      ),
    ),
    skillList(r.required, "Required skills"),
    skillList(r.preferred, "Preferred skills"),
    h(
      "p",
      { class: "fit__meta" },
      `Formula ${r.formula_version} · catalogue ${r.catalogue_version}. Only confirmed profile details are used.`,
    ),
    data.history?.length > 1
      ? h("p", { class: "fit__meta" }, "Earlier scores: ", data.history.slice(1).map((x) => `${x.score} (${fmtDate(x.at)})`).join(", "))
      : null,
  );
}

function goalCard(g) {
  if (!g.role) {
    return h(
      "li",
      { class: "goal-card" },
      h("div", { class: "goal-card__head" }, h("h3", {}, g.target_role, g.is_primary ? pill("Primary", "accent") : null)),
      h("p", { class: "panel__meta" }, "This role isn't in our catalogue yet, so we can't score it reliably. Try a common title, e.g. \"Data Analyst\"."),
    );
  }
  const slot = h("div");
  const d = disclosure("Why this score", slot);
  d.addEventListener("toggle", () => {
    if (d.open && !slot.childElementCount) load(slot, () => api.get(`/career/roles/${g.role.slug}/fit`), fitDetails);
  });
  const missing = g.missing_required || [];
  if (g.insufficient_evidence) {
    return h(
      "li",
      { class: "goal-card" },
      h("div", { class: "goal-card__head" }, h("h3", {}, g.target_role, g.is_primary ? pill("Primary", "accent") : null)),
      h("p", { class: "panel__meta" }, "Not enough detail to score yet. Add skills, experience or projects to see your fit."),
      h("div", { class: "fact-form__actions" }, h("a", { class: "btn btn--secondary btn--sm", href: "#/profile" }, "Add details"), roadmapLink(g)),
    );
  }
  return h(
    "li",
    { class: "goal-card" },
    h(
      "div",
      { class: "goal-card__head" },
      h("div", {}, h("h3", {}, g.target_role, g.is_primary ? pill("Primary", "accent") : null), g.role.title !== g.target_role ? h("p", { class: "panel__meta" }, `Scored as: ${g.role.title}`) : null),
      scoreMeter(g.score, `Fit for ${g.target_role}`),
    ),
    missing.length
      ? h("p", { class: "goal-card__gap" }, h("strong", {}, "Skill gaps: "), missing.map((m) => m.join(" or ")).join(", "))
      : h("p", { class: "goal-card__gap" }, "No required-skill gaps found in your confirmed profile."),
    d,
    h("div", { class: "fact-form__actions" }, roadmapLink(g)),
  );
}

function roadmapLink(g) {
  return h("a", { class: "btn btn--secondary btn--sm", href: `#/career/roadmap?goal=${g.goal_id}`, "aria-label": `Roadmap for ${g.target_role}` }, "Roadmap");
}

function overviewBody(ov) {
  const parts = [
    firstUseTip("career", "How fit scores work", [
      "Scores use only facts you've confirmed in your profile.",
      "Open the score details to see each part and your skill gaps.",
      "A roadmap turns the gaps into tasks; nothing changes without your OK.",
    ]),
  ];
  parts.push(
    h(
      "p",
      { class: "notice" },
      pill("Draft"),
      " Role profiles are a first draft and haven't been reviewed against live vacancies yet. Treat scores as a guide, not a verdict.",
    ),
  );
  if (!ov.goals.length) {
    parts.push(
      emptyState({
        iconName: "target",
        title: "Add a target role",
        body: "Tell us what you're aiming for to see your fit and skill gaps.",
        action: h("a", { class: "btn btn--primary btn--sm", href: "#/profile" }, "Add a goal"),
      }),
    );
  } else {
    parts.push(
      h(
        "section",
        { class: "panel", "aria-labelledby": "h-fit" },
        h("h2", { id: "h-fit" }, "Your goals"),
        h("ul", { class: "goal-list", role: "list" }, ov.goals.map(goalCard)),
      ),
    );
  }
  if (ov.suggestions.length) {
    parts.push(
      h(
        "section",
        { class: "panel", "aria-labelledby": "h-sugg" },
        h("h2", { id: "h-sugg" }, "Roles your evidence points to"),
        h("p", { class: "panel__meta" }, "Suggestions only. Your goals don't change unless you add one."),
        h(
          "ul",
          { class: "goal-list", role: "list" },
          ov.suggestions.map((s) =>
            h(
              "li",
              { class: "goal-card" },
              h("div", { class: "goal-card__head" }, h("h3", {}, s.role.title), scoreMeter(s.score, `Fit for ${s.role.title}`)),
              h("p", { class: "panel__meta" }, "Based on: ", s.why.join("; ")),
            ),
          ),
        ),
      ),
    );
  }
  return h("div", { class: "stack" }, parts);
}

function jobsBody(data) {
  if (!data.jobs.length) {
    return emptyState({
      iconName: "target",
      title: data.sources_available ? "No matching listings right now" : "Job listings aren't available yet",
      body: data.message || "Try lowering your minimum score or widening your preferences.",
    });
  }
  const alert = alertBox();
  return h(
    "div",
    { class: "stack" },
    alert,
    h(
      "ul",
      { class: "goal-list", role: "list" },
      data.jobs.map((j) =>
        h(
          "li",
          { class: "goal-card" },
          h(
            "div",
            { class: "goal-card__head" },
            h(
              "div",
              {},
              h("h3", {}, j.title),
              h("p", { class: "panel__meta" }, [j.company, j.city, j.work_mode, j.salary_text || (j.compensation === "unpaid" ? "Unpaid" : "Salary not disclosed")].filter(Boolean).join(" · ")),
              h("p", { class: "fit__meta" }, `Status: ${j.status} · checked ${fmtDate(j.last_verified_at)} · `, h("a", { href: j.source.url, rel: "noopener noreferrer", target: "_blank" }, `View on ${j.source.name}`)),
            ),
            scoreMeter(j.score, `Match for ${j.title}`),
          ),
          j.eligibility === "unknown" ? h("p", { class: "facts__warn" }, "Some requirements can't be checked against your profile yet.") : null,
          disclosure("Why this score", fitDetails({ result: j.match })),
          h(
            "div",
            { class: "facts__actions" },
            h(
              "button",
              {
                type: "button",
                class: "btn btn--secondary btn--sm",
                onclick: (e) =>
                  api
                    .put(`/career/saved/${j.id}`, { status: "interested" })
                    .then(() => {
                      e.target.textContent = "Saved";
                      e.target.disabled = true;
                    })
                    .catch((err) => showError(err, { alert })),
              },
              "Save",
            ),
            h("button", { type: "button", class: "btn btn--ghost btn--sm", onclick: () => feedback(j.id, "not_relevant").catch((e) => showError(e, { alert })) }, "Not relevant"),
          ),
        ),
      ),
    ),
  );
}

async function feedback(id, kind) {
  await api.post(`/career/jobs/${id}/feedback`, { kind });
}

export function careerView() {
  const overviewSlot = h("div");
  const jobsSlot = h("div");
  load(overviewSlot, () => api.get("/career/overview"), overviewBody);
  load(jobsSlot, () => api.get("/career/jobs"), jobsBody);
  return h(
    "div",
    { class: "page" },
    pageHeader("Career Intelligence", "Role fit, skill gaps and verified listings for the Indian job market."),
    overviewSlot,
    h("section", { class: "stack", "aria-labelledby": "h-jobs" }, h("h2", { id: "h-jobs", class: "section-title" }, "Job listings"), jobsSlot),
  );
}
