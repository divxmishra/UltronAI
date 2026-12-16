// Career roadmap (CLAUDE.md §8). The server proposes; the user accepts or rejects. Profile
// changes never edit an accepted roadmap: they offer a new proposal with a before/after diff.
// Finishing tasks is learning progress, kept apart from confirmed profile skills.
import { announce } from "../../core/a11y.js";
import { api, ApiError } from "../../core/api.js";
import { h } from "../../core/dom.js";
import { alertBox, showError } from "../../core/form.js";
import { disclosure, emptyState, fmtDate, load, pageHeader, pill } from "../../core/ui.js";

const STATUS = [
  ["not_started", "Not started"],
  ["in_progress", "In progress"],
  ["done", "Done"],
  ["skipped", "Skipped"],
];
const MODE = { reading: "Reading", guided_exercises: "Guided exercises", project: "Project" };

export function roadmapView({ query }) {
  const goalId = query.get("goal");
  const slot = h("div");
  const root = h("div", { class: "page" }, pageHeader("Roadmap", "A plan built from your confirmed skills. You decide what becomes active."), slot);
  const alert = alertBox();

  async function fetchState() {
    const list = await api.get("/roadmaps");
    const item = list.find((x) => x.goal.id === goalId);
    if (!item) throw new ApiError(404, { error: { code: "not_found", message: "That goal wasn't found." } });
    const detail = item.roadmap ? await api.get(`/roadmaps/${item.roadmap.id}`) : null;
    return { item, detail };
  }
  const render = () => load(slot, fetchState, ({ item, detail }) => body(item, detail));
  const act = async (fn, msg) => {
    alert.hide();
    try {
      await fn();
      if (msg) announce(msg);
      render();
    } catch (err) {
      showError(err, { alert });
    }
  };

  function body(item, d) {
    const g = item.goal;
    const parts = [alert, h("h2", {}, g.target_role, g.is_primary ? pill("Primary", "accent") : null)];
    if (!d) {
      if (!g.has_catalogue_role) {
        parts.push(emptyState({ iconName: "target", title: "No roadmap for this goal yet", body: "We only build roadmaps for roles in our catalogue, so the plan is based on real requirements. Try a common title such as \"Data Analyst\".", action: h("a", { class: "btn btn--secondary btn--sm", href: "#/profile" }, "Edit goals") }));
        return h("div", { class: "stack" }, parts);
      }
      const hours = h("input", { id: "rm-hours", class: "input", type: "number", min: 1, max: 60, value: 5, inputmode: "numeric" });
      parts.push(
        h(
          "section",
          { class: "panel", "aria-labelledby": "rm-new" },
          h("h3", { id: "rm-new" }, "Create a roadmap"),
          h("p", { class: "panel__meta" }, "We compare the role's requirements with the skills confirmed in your profile and propose tasks for the gaps. Nothing is active until you accept it."),
          h("div", { class: "field" }, h("label", { for: "rm-hours" }, "Hours you can spend per week"), hours),
          h("button", { type: "button", class: "btn btn--primary btn--sm", onclick: () => act(() => api.post("/roadmaps", { goal_id: g.id, hours_per_week: Number(hours.value) || 5 }), "Roadmap proposed.") }, "Propose a roadmap"),
        ),
      );
      return h("div", { class: "stack" }, parts);
    }
    if (d.pending_proposal) parts.push(proposalPanel(d, act));
    else if (d.update_available) {
      parts.push(
        h(
          "section",
          { class: "next-step", "aria-labelledby": "rm-upd" },
          h("p", { class: "next-step__eyebrow" }, "Profile changed"),
          h("h3", { id: "rm-upd" }, "An updated roadmap is available"),
          h("p", {}, "Your confirmed profile changed since this roadmap was accepted. Review the changes before anything is applied."),
          h("button", { type: "button", class: "btn btn--primary btn--sm", onclick: () => act(() => api.post(`/roadmaps/${d.id}/proposals`), "Update proposed.") }, "Review the update"),
        ),
      );
    }
    if (d.accepted_version) {
      parts.push(progressPanel(d), skillsPanel(d), tasksPanel(d, act), settingsPanel(d, act));
    } else if (!d.pending_proposal) {
      parts.push(h("p", { class: "notice" }, "You rejected the last proposal. Ask for a new one when you're ready."), h("button", { type: "button", class: "btn btn--secondary btn--sm", onclick: () => act(() => api.post(`/roadmaps/${d.id}/proposals`)) }, "Propose again"));
    }
    parts.push(
      h("p", { class: "panel__meta" }, ...d.notes),
      h("button", { type: "button", class: "btn btn--ghost btn--sm", onclick: () => {
        if (!confirm("Delete this roadmap? Your task progress is kept for other roadmaps that share the same tasks.")) return;
        act(async () => {
          await api.del(`/roadmaps/${d.id}`);
          location.hash = "#/career";
        });
      } }, "Delete roadmap"),
    );
    return h("div", { class: "stack" }, parts);
  }

  if (!goalId) slot.replaceChildren(emptyState({ iconName: "target", title: "Choose a goal", body: "Open a roadmap from one of your goals in Career Intelligence.", action: h("a", { class: "btn btn--primary btn--sm", href: "#/career" }, "Career Intelligence") }));
  else render();
  return root;
}

function proposalPanel(d, act) {
  const p = d.pending_proposal;
  const isUpdate = Boolean(d.accepted_version);
  const list = (items, empty) => (items.length ? h("ul", {}, items.map((x) => h("li", {}, x.title))) : h("p", { class: "panel__meta" }, empty));
  return h(
    "section",
    { class: "panel rm-proposal", "aria-labelledby": "rm-prop" },
    h("h3", { id: "rm-prop" }, isUpdate ? `Proposed update (version ${p.number})` : `Proposed roadmap (version ${p.number})`),
    h("p", {}, `${p.task_count} tasks, about ${p.hours} hours in total, for ${p.basis.role_title}.`),
    isUpdate
      ? h("div", { class: "rm-diff" }, h("h4", { class: "iv-subhead" }, "Added"), list(p.diff.added, "Nothing added."), h("h4", { class: "iv-subhead" }, "Removed"), list(p.diff.removed, "Nothing removed."), h("p", { class: "panel__meta" }, `${p.diff.unchanged} tasks unchanged.`))
      : h("ol", { class: "rm-list" }, p.tasks.map((t) => h("li", {}, t.title, " ", pill(t.importance === "required" ? "Required" : "Preferred"), ` · ${t.hours} h`))),
    disclosure(
      "What this is based on",
      h("ul", {}, p.basis.assumptions.map((a) => h("li", {}, a))),
      h("p", { class: "panel__meta" }, `Generator ${p.generator_version} · match formula ${p.basis.formula_version}`),
    ),
    h(
      "div",
      { class: "fact-form__actions" },
      h("button", { type: "button", class: "btn btn--primary btn--sm", onclick: () => act(() => api.post(`/roadmaps/${d.id}/versions/${p.number}/decision`, { decision: "accept" }), "Roadmap accepted.") }, "Accept"),
      h("button", { type: "button", class: "btn btn--secondary btn--sm", onclick: () => act(() => api.post(`/roadmaps/${d.id}/versions/${p.number}/decision`, { decision: "reject" }), "Proposal rejected.") }, "Reject"),
    ),
  );
}

function progressPanel(d) {
  const pr = d.progress;
  const pct = pr.total ? Math.round((pr.done * 100) / pr.total) : 0;
  const fill = h("span", { class: "meter__fill" });
  fill.style.width = `${pct}%`;
  const overdue = d.tasks.filter((t) => t.overdue).length;
  return h(
    "section",
    { class: "panel", "aria-labelledby": "rm-prog" },
    h("h3", { id: "rm-prog" }, "Learning progress"),
    h("p", {}, `${pr.done} of ${pr.total} tasks done · ${pr.hours_done} of ${pr.hours_total} planned hours`),
    h("div", { class: "meter meter--mid" }, h("span", { class: "meter__bar", role: "progressbar", "aria-label": "Roadmap progress", "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": String(pct) }, fill)),
    overdue ? h("p", { class: "notice" }, `${overdue} task${overdue === 1 ? " is" : "s are"} past the planned date. You can reschedule from today below; nothing is lost.`) : null,
  );
}

function skillsPanel(d) {
  return h(
    "section",
    { class: "panel", "aria-labelledby": "rm-skills" },
    h("h3", { id: "rm-skills" }, "Skills in this roadmap"),
    h("p", { class: "panel__meta" }, "Learning tasks show practice, not proof of skill. Your profile only changes when you add a skill yourself."),
    h(
      "ul",
      { class: "skill-rows", role: "list" },
      d.skills.map((s) =>
        h(
          "li",
          { class: `skill-row skill-row--${s.in_confirmed_profile ? "matched" : "missing"}` },
          h("span", { class: "skill-row__status" }, s.in_confirmed_profile ? "In profile" : "Not in profile"),
          h("span", { class: "skill-row__name" }, `${s.skill}: ${s.learning_tasks_done}/${s.learning_tasks_total} learning tasks`),
        ),
      ),
    ),
    h("a", { class: "btn btn--secondary btn--sm", href: "#/profile" }, "Update my profile"),
  );
}

const VISIBLE = 6;

function tasksPanel(d, act) {
  // Keep the list short: the next unfinished tasks first, everything else on request.
  const open = d.tasks.filter((t) => !["done", "skipped"].includes(t.status));
  const rest = d.tasks.length - Math.min(open.length, VISIBLE);
  const list = h("ol", { class: "rm-tasks", role: "list" });
  const showing = (all) => list.replaceChildren(...(all ? d.tasks : open.slice(0, VISIBLE)).map((t) => taskItem(t, act)));
  showing(false);
  const toggle = rest > 0
    ? h("button", { type: "button", class: "btn btn--secondary btn--sm", "aria-expanded": "false", onclick: (e) => {
        const all = e.currentTarget.getAttribute("aria-expanded") !== "true";
        e.currentTarget.setAttribute("aria-expanded", String(all));
        e.currentTarget.textContent = all ? "Show next tasks only" : `Show all ${d.tasks.length} tasks`;
        showing(all);
      } }, `Show all ${d.tasks.length} tasks`)
    : null;
  return h(
    "section",
    { class: "panel", "aria-labelledby": "rm-tasks" },
    h("h3", { id: "rm-tasks" }, open.length ? "Next tasks" : "Tasks"),
    open.length ? list : h("p", {}, "Every task is done or skipped. Well done. ", h("a", { href: "#/profile" }, "Update your profile"), " if you're ready."),
    toggle,
  );
}

function taskItem(t, act) {
  const id = `rm-st-${t.key.replace(/[^a-z0-9]/gi, "-")}`;
  const sel = h("select", { id, class: "input input--sm" }, STATUS.map(([v, l]) => h("option", { value: v }, l)));
  sel.value = t.status;
  const note = h("input", { id: `${id}-n`, class: "input input--sm", maxlength: 1000, value: t.evidence_note || "", placeholder: "Link or note (optional)" });
  const save = h("button", { type: "button", class: "btn btn--secondary btn--sm", onclick: () => act(() => api.put(`/roadmaps/tasks/${encodeURIComponent(t.key)}/progress`, { status: sel.value, evidence_note: note.value || null }), "Task updated.") }, "Save");
  const due = t.due ? (t.overdue ? `Planned for ${fmtDate(t.due)} (past)` : `Planned for ${fmtDate(t.due)}`) : "";
  return h(
    "li",
    { class: `rm-task rm-task--${t.status}` },
    h("div", { class: "rm-task__head" }, h("p", { class: "rm-task__title" }, t.title), pill(t.importance === "required" ? "Required" : "Preferred"), pill(STATUS.find(([v]) => v === t.status)[1])),
    h("p", { class: "panel__meta" }, [MODE[t.mode] || t.mode, `${t.hours} h estimate`, t.difficulty, due].filter(Boolean).join(" · ")),
    disclosure(
      "Details and status",
      h("dl", { class: "pr-metrics" },
        h("dt", {}, "Objective"), h("dd", {}, t.objective),
        h("dt", {}, "How"), h("dd", {}, t.instructions),
        h("dt", {}, "Deliverable"), h("dd", {}, t.deliverable),
        h("dt", {}, "Check yourself"), h("dd", {}, t.assessment),
        t.alternatives.length ? [h("dt", {}, "Or instead"), h("dd", {}, t.alternatives.join(", "))] : null,
        t.prerequisites.length ? [h("dt", {}, "After"), h("dd", {}, t.prerequisites.join(", "))] : null,
      ),
      t.resources.length ? h("p", {}, "Use: ", ...t.resources.flatMap((r, i) => [i ? ", " : "", h("a", { href: r.href }, r.label)])) : null,
      h("p", { class: "panel__meta" }, "Curated external resources aren't added yet; we don't list links we haven't checked."),
      h("div", { class: "rm-task__edit" }, h("label", { for: id }, "Status"), sel, h("label", { for: `${id}-n` }, "Evidence"), note, save),
    ),
  );
}

function settingsPanel(d, act) {
  const hours = h("input", { id: "rm-h2", class: "input input--sm", type: "number", min: 1, max: 60, value: d.hours_per_week, inputmode: "numeric" });
  return h(
    "section",
    { class: "panel", "aria-labelledby": "rm-set" },
    h("h3", { id: "rm-set" }, "Schedule"),
    h("p", { class: "panel__meta" }, `Planned from ${fmtDate(d.schedule_start)} at ${d.hours_per_week} hours a week.`),
    h("div", { class: "field" }, h("label", { for: "rm-h2" }, "Hours per week"), hours),
    h(
      "div",
      { class: "fact-form__actions" },
      h("button", { type: "button", class: "btn btn--secondary btn--sm", onclick: () => act(() => api.patch(`/roadmaps/${d.id}`, { hours_per_week: Number(hours.value) || d.hours_per_week }), "Schedule updated.") }, "Save hours"),
      h("button", { type: "button", class: "btn btn--secondary btn--sm", onclick: () => act(() => api.patch(`/roadmaps/${d.id}`, { reschedule_from_today: true }), "Rescheduled from today.") }, "Reschedule from today"),
    ),
  );
}

