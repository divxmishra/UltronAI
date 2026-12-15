// Dashboard and the four destination landing views.
// Only genuine data is shown. Features not yet built say so plainly (no fake numbers).
import { api } from "../../core/api.js";
import { h, icon } from "../../core/dom.js";
import { currentUser } from "../../core/session.js";
import { emptyState, load, pageHeader, scoreMeter } from "../../core/ui.js";

function nextAction(p, ov) {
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

function dashboardBody([p, ov, iv], first, welcome) {
  const next = nextAction(p, ov);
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
      emptyState({ iconName: "book", title: "Learning", body: "No documents yet." }),
    ),
  );
}

export function dashboardView({ path }) {
  const user = currentUser();
  const first = (user.display_name || "").split(" ")[0];
  const welcome = path === "/welcome";
  const slot = h("div");
  load(slot, () => Promise.all([api.get("/profile"), api.get("/career/overview").catch(() => null), api.get("/interviews").catch(() => null)]), (d) => dashboardBody(d, first, welcome));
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

const SECTIONS = {
  career: {
    title: "Career Intelligence",
    sub: "Role fit, eligibility and skill gaps for the Indian job market.",
    iconName: "target",
    body: "Set up your profile first. Matches only use sources we're permitted to access.",
  },
  interview: {
    title: "Interview Studio",
    sub: "HR, technical, project and behavioural practice in text or voice.",
    iconName: "mic",
    body: "Practise in text now. Voice follows after.",
  },
  learning: {
    title: "Learning Hub",
    sub: "Answers and quizzes grounded only in documents you choose.",
    iconName: "book",
    body: "Document upload and grounded answers are planned for a later build.",
  },
  progress: {
    title: "Progress",
    sub: "Roadmap, practice history and confirmed skills.",
    iconName: "chart",
    body: "Your progress appears here once you start practising.",
  },
};

export function sectionView(id) {
  return () => {
    const s = SECTIONS[id];
    return h(
      "div",
      { class: "page" },
      pageHeader(s.title, s.sub),
      emptyState({ iconName: s.iconName, title: "Not available yet", body: s.body, action: h("span", { class: "pill" }, "In development") }),
    );
  };
}
