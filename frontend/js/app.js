// App entry: restore session, register routes, render guest or authenticated layout.
import { announce, focusHeading } from "./core/a11y.js";
import { h } from "./core/dom.js";
import { setUnauthenticatedHandler } from "./core/api.js";
import { resetNotifications } from "./core/notifications.js";
import { initPwa } from "./core/pwa.js";
import { parseLocation, resolve, route, setNotFound, startRouter } from "./core/router.js";
import { restore, sessionEnded } from "./core/session.js";
import { renderShell } from "./core/shell.js";
import { initThemePicker } from "./core/theme.js";
import { settingsView } from "./features/account/settings.js";
import {
  checkEmailView,
  forgotView,
  loginView,
  registerView,
  resetView,
  verifyView,
} from "./features/auth/views.js";
import { adminView } from "./features/admin/views.js";
import { roadmapView } from "./features/career/roadmap.js";
import { careerView } from "./features/career/views.js";
import { dashboardView } from "./features/home/views.js";
import { practiceView } from "./features/interview/practice.js";
import { progressView } from "./features/progress/views.js";
import { reportView, sessionView, studioView } from "./features/interview/views.js";
import { learningView } from "./features/learning/views.js";
import { resumeView } from "./features/profile/resume.js";
import { onboardingView, profileView } from "./features/profile/views.js";

const root = document.getElementById("app");

// Guest-only screens
route("/login", { guest: true, title: "Log in", view: loginView });
route("/register", { guest: true, title: "Create account", view: registerView });
route("/check-email", { guest: true, title: "Check your email", view: checkEmailView });
route("/forgot", { guest: true, title: "Reset password", view: forgotView });
// Token links work whether or not someone is already signed in on this browser.
route("/verify", { title: "Confirm email", view: verifyView });
route("/reset", { title: "Choose a new password", view: resetView });

// Authenticated: five primary destinations + account area
route("/dashboard", { auth: true, nav: "dashboard", title: "Dashboard", view: dashboardView });
route("/welcome", { auth: true, nav: "dashboard", title: "Welcome", view: dashboardView });
route("/career", { auth: true, nav: "career", title: "Career Intelligence", view: careerView });
route("/career/roadmap", { auth: true, nav: "career", title: "Roadmap", view: roadmapView });
route("/interview", { auth: true, nav: "interview", title: "Interview Studio", view: studioView });
route("/interview/session", { auth: true, nav: "interview", title: "Interview", view: sessionView });
route("/interview/report", { auth: true, nav: "interview", title: "Interview report", view: reportView });
route("/interview/practice", { auth: true, nav: "interview", title: "Speaking practice", view: practiceView });
route("/learning", { auth: true, nav: "learning", title: "Learning Hub", view: learningView });
route("/progress", { auth: true, nav: "progress", title: "Progress", view: progressView });
route("/settings", { auth: true, nav: null, title: "Settings", view: settingsView });
route("/profile", { auth: true, nav: null, title: "Your profile", view: profileView });
// Separate, permission-protected area; not in the primary navigation (CLAUDE.md §3, §17).
route("/admin", { auth: true, nav: null, title: "Admin console", view: adminView });
route("/profile/resume", { auth: true, nav: null, title: "Resumes", view: resumeView });
route("/onboarding", { auth: true, nav: null, title: "Set up your profile", view: onboardingView });
route("/", { auth: true, nav: "dashboard", title: "Dashboard", view: dashboardView });
setNotFound({ title: "Page not found", view: notFoundView });

let firstRender = true;

function render(match, ctx) {
  const content = match.view(ctx);
  let container;
  if (match.auth) {
    container = renderShell(root, match.nav);
    container.append(content);
  } else {
    root.replaceChildren(
      h(
        "div",
        { class: "auth-layout" },
        h("a", { class: "skip-link", href: "#main" }, "Skip to content"),
        h(
          "header",
          { class: "auth-layout__top" },
          h(
            "a",
            { class: "brand", href: "/", "aria-label": "ULTRON AI home" },
            h("img", { class: "brand__mark", src: "/icons/icon.svg", alt: "", width: "28", height: "28" }),
            h("span", { class: "brand__name" }, "ULTRON ", h("span", { class: "brand__ai" }, "AI")),
          ),
        ),
        (container = h("main", { id: "main", class: "auth-layout__main", tabindex: "-1" }, content)),
      ),
    );
  }
  document.title = `${match.title} — ULTRON AI`;
  if (!firstRender) {
    focusHeading(container);
    announce(match.title);
  }
  firstRender = false;
  window.scrollTo(0, 0);
}

function notFoundView() {
  return h(
    "section",
    { class: "auth-card" },
    h("h1", { class: "auth-card__title" }, "Page not found"),
    h("p", { class: "auth-card__body" }, "That page doesn't exist."),
    h("a", { class: "btn btn--primary btn--block", href: "#/dashboard" }, "Go to dashboard"),
  );
}

// A 401 on any request means the session is gone: clear it and go to sign-in (keeps the
// requested page as ?next=). Drafts already saved on the server are unaffected.
setUnauthenticatedHandler(() => {
  resetNotifications();
  sessionEnded();
  resolve();
});

async function boot() {
  initPwa();
  try {
    await restore();
  } catch {
    root.replaceChildren(
      h(
        "main",
        { id: "main", class: "auth-layout__main" },
        h(
          "section",
          { class: "auth-card", role: "alert" },
          h("h1", { class: "auth-card__title" }, "Can't reach ULTRON"),
          h("p", { class: "auth-card__body" }, "Check your connection, then try again."),
          h("button", { type: "button", class: "btn btn--primary btn--block", onclick: () => location.reload() }, "Try again"),
        ),
      ),
    );
    return;
  }
  if (parseLocation().path === "/" && !location.hash) history.replaceState(null, "", "#/dashboard");
  startRouter(render);
  initThemePicker();
}

boot();
