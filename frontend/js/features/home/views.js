// Dashboard and the four destination landing views.
// Only genuine data is shown. Features not yet built say so plainly (no fake numbers).
import { h, icon } from "../../core/dom.js";
import { currentUser } from "../../core/session.js";

function pageHeader(title, subtitle) {
  return h(
    "header",
    { class: "page-head" },
    h("h1", {}, title),
    subtitle ? h("p", { class: "page-head__sub" }, subtitle) : null,
  );
}

function statusPill(text) {
  return h("span", { class: "pill" }, text);
}

function emptyState({ iconName, title, body, pill }) {
  return h(
    "section",
    { class: "empty" },
    h("span", { class: "empty__icon" }, icon(iconName)),
    h("h2", {}, title),
    h("p", {}, body),
    pill ? statusPill(pill) : null,
  );
}

export function dashboardView({ path }) {
  const user = currentUser();
  const first = (user.display_name || "").split(" ")[0];
  const welcome = path === "/welcome";
  return h(
    "div",
    { class: "page" },
    pageHeader(
      welcome ? `Welcome${first ? `, ${first}` : ""}!` : `Hi${first ? `, ${first}` : ""}`,
      welcome ? "Your email is confirmed. Here's where to start." : "Here's your next step.",
    ),
    h(
      "section",
      { class: "next-step", "aria-labelledby": "next-step-title" },
      h("p", { class: "next-step__eyebrow" }, "Next step"),
      h("h2", { id: "next-step-title" }, "Build your profile"),
      h("p", {}, "Add your resume or enter your skills. Everything else builds on it."),
      statusPill("Coming in the next build"),
    ),
    h(
      "section",
      { class: "dash-grid", "aria-label": "Overview" },
      emptyState({
        iconName: "target",
        title: "Career matches",
        body: "Matches appear after your profile and target roles are set.",
      }),
      emptyState({
        iconName: "mic",
        title: "Interview practice",
        body: "No sessions yet.",
      }),
      emptyState({
        iconName: "book",
        title: "Learning",
        body: "No documents yet.",
      }),
    ),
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
    body: "Text interviews arrive in this phase. Voice follows after.",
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
      emptyState({ iconName: s.iconName, title: "Not available yet", body: s.body, pill: "In development" }),
    );
  };
}
