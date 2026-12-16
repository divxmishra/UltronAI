// Dashboard and the four destination landing views.
// Only genuine data is shown. Features not yet built say so plainly (no fake numbers).
import { api } from "../../core/api.js";
import { h, icon } from "../../core/dom.js";
import { currentUser } from "../../core/session.js";
import { emptyState, load, pageHeader, scoreMeter } from "../../core/ui.js";

function nextAction(p, ov, pg) {
  const total = Object.values(p.counts).reduce((a, b) => a + b, 0);
  if (!p.confirmed_at && total === 0) {
    return { title: "Build your profile", body: "Add your education, skills and target role. Everything else builds on it.", href: "#/onboarding", cta: "Start" };
  }
  if (p.pending_review) {
    return { title: `Review ${p.pending_review} suggestion${p.pending_review === 1 ? "" : "s"}`, body: "Nothing is added to your profile until you accept it.", href: "#/profile", cta: "Review" };
  }
  if (!p.counts.goals) {
    return { title: "Add a target role", body: "See your fit and skill gaps for the role you want.", href: "#/profile", cta: "Add goal" };
  }
  if (!p.confirmed_at) {
    return { title: "Confirm your profile", body: "Check your details and confirm them.", href: "#/onboarding?step=review", cta: "Review" };
  }
  // Pending approvals come before anything new (CLAUDE.md §5 returning users).
  const waiting = pg?.roadmaps.find((r) => r.roadmap && (r.roadmap.pending_proposal || r.roadmap.update_available));
  if (waiting) {
    return {
      title: waiting.roadmap.pending_proposal ? `Review the roadmap for ${waiting.goal.target_role}` : `Your roadmap for ${waiting.goal.target_role} can be updated`,
      body: "Nothing changes until you accept it.",
      href: `#/career/roadmap?goal=${waiting.goal.id}`,
      cta: "Review",
    };
  }
  const noPlan = pg?.roadmaps.find((r) => r.goal.is_primary && !r.roadmap && r.goal.has_catalogue_role);
  if (noPlan) {
    return { title: `Plan your path to ${noPlan.goal.target_role}`, body: "Get tasks for your skill gaps, scheduled around your time.", href: `#/career/roadmap?goal=${noPlan.goal.id}`, cta: "Create a roadmap" };
  }
  const primary = ov?.goals.find((g) => g.is_primary);
  return {
    title: primary ? `See your fit for ${primary.target_role}` : "Explore your career fit",
    body: "Scores are explained part by part, with your skill gaps.",
    href: "#/career",
    cta: "Open Career Intelligence",
  };
}

function interviewCard(list) {
  if (!list) return emptyState({ iconName: "mic", title: "Interview practice", body: "Couldn't load your interviews right now." });
  const open = list.find((s) => ["planned", "active", "paused", "interrupted"].includes(s.state));
  if (open) {
    return emptyState({ iconName: "mic", title: "Unfinished interview", body: `${open.role_title}. Your answers so far are saved.`, action: h("a", { href: `#/interview/session?id=${open.id}` }, "Resume") });
  }
  const last = list.find((s) => ["completed", "expired"].includes(s.state));
  if (last) {
    const bits = [`${last.answered ?? 0}/${last.question_count} answered`];
    if (last.key_point_coverage !== null) bits.push(`key points ${last.key_point_coverage}%`);
    return emptyState({ iconName: "mic", title: "Last interview", body: `${last.role_title}: ${bits.join(", ")}.`, action: h("a", { href: `#/interview/report?id=${last.id}` }, "See report") });
  }
  return emptyState({ iconName: "mic", title: "Interview practice", body: "No interviews yet.", action: h("a", { href: "#/interview" }, "Practise an interview") });
}

function learningCard(pg) {
  if (!pg) return emptyState({ iconName: "book", title: "Learning", body: "Couldn't load your learning activity right now." });
  const l = pg.learning;
  if (!l.documents_ready) return emptyState({ iconName: "book", title: "Learning", body: "No documents ready yet.", action: h("a", { href: "#/learning" }, "Add a document") });
  return emptyState({ iconName: "book", title: "Learning", body: `${l.documents_ready} document${l.documents_ready === 1 ? "" : "s"} ready · ${l.searches_last_30_days} search${l.searches_last_30_days === 1 ? "" : "es"} in 30 days.`, action: h("a", { href: "#/learning" }, "Open Learning Hub") });
}

function dashboardBody([p, ov, iv, pg], first, welcome) {
  const next = nextAction(p, ov, pg);
  const primary = ov?.goals.find((g) => g.is_primary);
  return h(
    "div",
    { class: "stack" },
    h(
      "section",
      { class: "next-step", "aria-labelledby": "next-step-title" },
      h("p", { class: "next-step__eyebrow" }, "Next step"),
      h("h2", { id: "next-step-title" }, next.title),
      h("p", {}, next.body),
      h("a", { class: "btn btn--primary btn--sm", href: next.href }, next.cta),
    ),
    h(
      "section",
      { class: "dash-grid", "aria-label": "Overview" },
      primary && primary.score !== null && !primary.insufficient_evidence
        ? h(
            "section",
            { class: "empty" },
            h("span", { class: "empty__icon" }, icon("target")),
            h("h2", {}, primary.target_role),
            scoreMeter(primary.score, `Fit for ${primary.target_role}`),
            h("p", {}, primary.missing_required?.length ? `${primary.missing_required.length} required skill gap(s)` : "No required-skill gaps"),
            h("a", { href: "#/career" }, "See why"),
          )
        : emptyState({ iconName: "target", title: "Career fit", body: !primary ? "Appears once you add a target role." : primary.insufficient_evidence ? "Add skills or experience to see your fit." : "Your primary role isn't in our catalogue yet." }),
      interviewCard(iv),
      learningCard(pg),
    ),
  );
}

export function dashboardView({ path }) {
  const user = currentUser();
  const first = (user.display_name || "").split(" ")[0];
  const welcome = path === "/welcome";
  const slot = h("div");
  load(slot, () => Promise.all([api.get("/profile"), api.get("/career/overview").catch(() => null), api.get("/interviews").catch(() => null), api.get("/progress").catch(() => null)]), (d) => dashboardBody(d, first, welcome));
  return h(
    "div",
    { class: "page" },
    pageHeader(
      welcome ? `Welcome${first ? `, ${first}` : ""}!` : `Hi${first ? `, ${first}` : ""}`,
      welcome ? "Your email is confirmed. Here's where to start." : "Here's your next step.",
    ),
    slot,
  );
}
