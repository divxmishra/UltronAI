// Progress (CLAUDE.md §3, §8): the user's own activity, computed from stored records only.
// Learning progress is never presented as proven skill, and interview results are compared
// only within the same role, type, language and rubric.
import { api } from "../../core/api.js";
import { h } from "../../core/dom.js";
import { emptyState, fmtDate, load, pageHeader, pill } from "../../core/ui.js";

const KIND = { hr: "HR", technical: "Technical", project: "Project", behavioral: "Behavioural", mixed: "Mixed", custom: "Custom" };
const LANG = { en: "English", hi: "Hindi", hinglish: "Hinglish" };

export function progressView() {
  const slot = h("div");
  load(slot, () => api.get("/progress"), body);
  return h("div", { class: "page" }, pageHeader("Progress", "Your roadmaps, interviews and practice over time."), slot);
}

function bar(pct, label) {
  const fill = h("span", { class: "meter__fill" });
  fill.style.width = `${pct}%`;
  return h("div", { class: "meter meter--mid" }, h("span", { class: "meter__bar", role: "progressbar", "aria-label": label, "aria-valuemin": "0", "aria-valuemax": "100", "aria-valuenow": String(pct) }, fill));
}

function roadmapsSection(items) {
  const content = items.length
    ? h(
        "ul",
        { class: "iv-history", role: "list" },
        items.map(({ goal, roadmap }) => {
          const href = `#/career/roadmap?goal=${goal.id}`;
          if (!roadmap) {
            return h("li", { class: "iv-history__item" }, h("div", {}, h("p", { class: "iv-history__title" }, goal.target_role, goal.is_primary ? pill("Primary", "accent") : null), h("p", { class: "panel__meta" }, goal.has_catalogue_role ? "No roadmap yet." : "No roadmap: this role isn't in our catalogue.")), goal.has_catalogue_role ? h("a", { class: "btn btn--secondary btn--sm", href }, "Create") : null);
          }
          const p = roadmap.progress;
          const pct = p.total ? Math.round((p.done * 100) / p.total) : 0;
          const status = [
            roadmap.accepted ? `${p.done} of ${p.total} tasks done` : "No active roadmap",
            roadmap.pending_proposal ? "proposal waiting for you" : roadmap.update_available ? "update available" : null,
          ]
            .filter(Boolean)
            .join(" · ");
          return h(
            "li",
            { class: "iv-history__item" },
            h("div", { class: "grow" }, h("p", { class: "iv-history__title" }, goal.target_role, goal.is_primary ? pill("Primary", "accent") : null), h("p", { class: "panel__meta" }, status, roadmap.overdue ? ` · ${roadmap.overdue} past planned date` : ""), roadmap.accepted ? bar(pct, `${goal.target_role} roadmap progress`) : null),
            h("a", { class: "btn btn--secondary btn--sm", href, "aria-label": `Open roadmap for ${goal.target_role}` }, "Open"),
          );
        }),
      )
    : h("p", { class: "panel__meta" }, "No career goals yet. ", h("a", { href: "#/profile" }, "Add a goal"), " to get a roadmap.");
  return h("section", { class: "panel", "aria-labelledby": "pg-rm" }, h("h2", { id: "pg-rm" }, "Roadmaps"), content);
}

function interviewsSection(groups) {
  const content = groups.length
    ? groups.map((g) =>
        h(
          "div",
          { class: "pg-group" },
          h("h3", { class: "iv-subhead" }, `${g.role_title} · ${KIND[g.kind] || g.kind} · ${LANG[g.language] || g.language}`),
          h(
            "table",
            { class: "pg-table" },
            h("caption", { class: "visually-hidden" }, `Completed ${g.role_title} interviews`),
            h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Date"), h("th", { scope: "col" }, "Difficulty"), h("th", { scope: "col" }, "Answered"), h("th", { scope: "col" }, "Key points"))),
            h(
              "tbody",
              {},
              g.sessions.map((s) => h("tr", {}, h("td", {}, h("a", { href: `#/interview/report?id=${s.id}` }, s.ended_at ? fmtDate(s.ended_at) : "—")), h("td", {}, String(s.difficulty)), h("td", {}, `${s.answered}/${s.total}`), h("td", {}, s.key_point_coverage === null || s.key_point_coverage === undefined ? "—" : `${s.key_point_coverage}%`))),
            ),
          ),
        ),
      )
    : h("p", { class: "panel__meta" }, "No finished interviews yet. ", h("a", { href: "#/interview" }, "Practise an interview"), ".");
  return h("section", { class: "panel", "aria-labelledby": "pg-iv" }, h("h2", { id: "pg-iv" }, "Interviews"), h("p", { class: "panel__meta" }, "Grouped by role, type and language. Key-point coverage checks words, not correctness."), content);
}

function practiceSection(items) {
  const content = items.length
    ? h(
        "table",
        { class: "pg-table" },
        h("caption", { class: "visually-hidden" }, "Speaking practice by mode"),
        h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Mode"), h("th", { scope: "col" }, "Attempts"), h("th", { scope: "col" }, "Fillers per 100 words: first → latest"), h("th", { scope: "col" }, "Last practised"))),
        h("tbody", {}, items.map((m) => h("tr", {}, h("td", {}, m.label), h("td", {}, String(m.attempts)), h("td", {}, `${m.first.filler_rate_per_100} → ${m.latest.filler_rate_per_100}`), h("td", {}, fmtDate(m.last_at))))),
      )
    : h("p", { class: "panel__meta" }, "No speaking practice yet. ", h("a", { href: "#/interview/practice" }, "Try a short exercise"), ".");
  return h("section", { class: "panel", "aria-labelledby": "pg-pr" }, h("h2", { id: "pg-pr" }, "Speaking practice"), content);
}

function learningSection(l) {
  return h(
    "section",
    { class: "panel", "aria-labelledby": "pg-lh" },
    h("h2", { id: "pg-lh" }, "Learning Hub"),
    h("p", {}, `${l.documents_ready} document${l.documents_ready === 1 ? "" : "s"} ready · ${l.searches_last_30_days} search${l.searches_last_30_days === 1 ? "" : "es"} in the last 30 days`),
    l.documents_ready ? null : h("a", { class: "btn btn--secondary btn--sm", href: "#/learning" }, "Add a document"),
  );
}

function body(p) {
  const empty = !p.roadmaps.length && !p.interviews.length && !p.practice.length && !p.learning.documents_ready;
  if (empty) {
    return emptyState({ iconName: "chart", title: "Nothing to show yet", body: "Progress appears here as you set goals, practise interviews and use the Learning Hub. We never show sample numbers.", action: h("a", { class: "btn btn--primary btn--sm", href: "#/profile" }, "Set a career goal") });
  }
  return h("div", { class: "stack" }, h("p", { class: "notice" }, p.notes.join(" ")), roadmapsSection(p.roadmaps), interviewsSection(p.interviews), practiceSection(p.practice), learningSection(p.learning));
}
