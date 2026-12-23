// Sign-in, sign-up, email verification and password reset screens.
import { api } from "../../core/api.js";
import { h, icon } from "../../core/dom.js";
import { alertBox, field, handleSubmit, passwordField, showError } from "../../core/form.js";
import { navigate } from "../../core/router.js";
import { setHint, signedIn } from "../../core/session.js";

function card(title, subtitle, ...body) {
  return h(
    "section",
    { class: "auth-card" },
    h("h1", { class: "auth-card__title" }, title),
    subtitle ? h("p", { class: "auth-card__subtitle" }, subtitle) : null,
    ...body,
  );
}

const GOOGLE_MESSAGES = {
  cancelled: "Google sign-in was cancelled. Nothing changed.",
  expired: "That Google sign-in took too long or was already used. Please try again.",
  unavailable: "Google sign-in isn't set up yet. Use email for now.",
  unverified_email: "Google hasn't verified that email address, so we can't use it to sign in.",
  google_account_mismatch: "This email's account is linked to a different Google account. Use that one, or log in with your password.",
  account_restricted: "This account is temporarily restricted.",
  unreachable: "We couldn't reach Google. Check your connection and try again.",
};

/** "Continue with Google", shown only when the server says it's configured (decision 0017). */
function googleButton(query) {
  const slot = h("div", { class: "auth-card__alt" });
  api
    .get("/auth/providers")
    .then((p) => {
      if (!p.google) return;
      const next = encodeURIComponent(safeNext(query));
      slot.append(
        h("a", { class: "btn btn--secondary btn--block", href: `/api/v1/auth/google/start?next=${next}` }, "Continue with Google"),
        h("p", { class: "auth-card__or" }, "or use your email"),
      );
    })
    .catch(() => {});
  return slot;
}

function googleNotice(query, alert) {
  const code = query.get("google");
  if (code) alert.show(GOOGLE_MESSAGES[code] || "Google sign-in didn't work. Please try again or use email.", "error");
}

function safeNext(query) {
  const next = query.get("next") || "";
  // Only in-app hash paths; never an external URL.
  return /^\/[a-z0-9/_-]*$/i.test(next) && !next.startsWith("//") ? next : "/dashboard";
}

export function loginView({ query }) {
  const fields = {
    email: field({ name: "email", label: "Email", type: "email", autocomplete: "email", required: true }),
    password: passwordField({
      name: "password",
      label: "Password",
      autocomplete: "current-password",
      required: true,
    }),
  };
  const alert = alertBox();
  const submit = h("button", { type: "submit", class: "btn btn--primary btn--block" }, "Log in");
  const form = h("form", { class: "form" }, alert, fields.email, fields.password, submit);
  if (query.get("deleted") === "1") alert.show("Your account was deleted. A confirmation email is being sent to you.", "success");
  googleNotice(query, alert);
  handleSubmit(form, {
    fields,
    alert,
    submit,
    busyLabel: "Logging in…",
    onSubmit: async (v) => {
      signedIn(await api.post("/auth/login", { email: v.email.trim(), password: v.password }));
      navigate(safeNext(query), { replace: true });
    },
  });
  return card(
    "Welcome back",
    "Log in to continue your preparation.",
    googleButton(query),
    form,
    h(
      "div",
      { class: "auth-card__links" },
      h("a", { href: "#/forgot" }, "Forgot password?"),
      h("p", {}, "New here? ", h("a", { href: "#/register" }, "Create an account")),
    ),
  );
}

export function registerView({ query }) {
  const start = query.get("start");
  if (start === "resume" || start === "manual") setHint("ultron.onboarding.start", start);

  const fields = {
    display_name: field({
      name: "display_name",
      label: "Your name",
      autocomplete: "name",
      maxlength: 120,
      hint: "Optional. How we greet you.",
    }),
    email: field({ name: "email", label: "Email", type: "email", autocomplete: "email", required: true }),
    password: passwordField({
      name: "password",
      label: "Password",
      autocomplete: "new-password",
      required: true,
      hint: "At least 10 characters. A short phrase of unrelated words works well.",
    }),
  };
  const alert = alertBox();
  const submit = h("button", { type: "submit", class: "btn btn--primary btn--block" }, "Create account");
  const form = h(
    "form",
    { class: "form" },
    alert,
    fields.display_name,
    fields.email,
    fields.password,
    submit,
  );
  handleSubmit(form, {
    fields,
    alert,
    submit,
    busyLabel: "Creating account…",
    onSubmit: async (v) => {
      const email = v.email.trim();
      await api.post("/auth/register", {
        email,
        password: v.password,
        display_name: v.display_name.trim() || null,
      });
      navigate(`/check-email?email=${encodeURIComponent(email)}`, { replace: true });
    },
  });
  return card(
    "Create your account",
    "Free to use. No resume needed to start.",
    googleButton(query),
    form,
    h("p", { class: "auth-card__fine" }, "By continuing you agree to how we handle data in ",
      h("a", { href: "/privacy.html" }, "Privacy & Data Controls"), "."),
    h("div", { class: "auth-card__links" }, h("p", {}, "Already have an account? ", h("a", { href: "#/login" }, "Log in"))),
  );
}

export function checkEmailView({ query }) {
  const email = query.get("email") || "";
  const alert = alertBox();
  const resend = h("button", { type: "button", class: "btn btn--secondary btn--block" }, "Send a new link");
  resend.addEventListener("click", async () => {
    if (!email) return navigate("/register");
    resend.disabled = true;
    try {
      const r = await api.post("/auth/resend-verification", { email });
      alert.show(r.message, "success");
    } catch (err) {
      showError(err, { alert });
    } finally {
      resend.disabled = false;
    }
  });
  return card(
    "Check your email",
    null,
    h("div", { class: "auth-card__icon" }, icon("mail")),
    h(
      "p",
      { class: "auth-card__body" },
      "If that email can be used, we've sent a link",
      email ? [" to ", h("strong", {}, email)] : null,
      ". Open it to finish creating your account.",
    ),
    h("p", { class: "auth-card__fine" }, "The link works once and expires in 24 hours. Check spam too."),
    alert,
    resend,
    h("div", { class: "auth-card__links" }, h("a", { href: "#/login" }, "Back to log in")),
  );
}

export function verifyView({ query }) {
  const token = query.get("token") || "";
  const status = h("p", { class: "auth-card__body" }, "Confirming your email…");
  const alert = alertBox();
  const actions = h("div", { class: "auth-card__links", hidden: true }, h("a", { href: "#/login" }, "Go to log in"));
  const view = card("Confirming your email", null, status, alert, actions);
  // Remove the token from the address bar and history straight away.
  history.replaceState(null, "", "#/verify");
  (async () => {
    if (!token) {
      status.textContent = "This link is incomplete.";
      actions.hidden = false;
      return;
    }
    try {
      signedIn(await api.post("/auth/verify-email", { token }));
      navigate("/welcome", { replace: true });
    } catch (err) {
      status.textContent = "We couldn't confirm your email.";
      showError(err, { alert });
      actions.hidden = false;
    }
  })();
  return view;
}

export function forgotView() {
  const fields = {
    email: field({ name: "email", label: "Email", type: "email", autocomplete: "email", required: true }),
  };
  const alert = alertBox();
  const submit = h("button", { type: "submit", class: "btn btn--primary btn--block" }, "Send reset link");
  const form = h("form", { class: "form" }, alert, fields.email, submit);
  handleSubmit(form, {
    fields,
    alert,
    submit,
    busyLabel: "Sending…",
    onSubmit: async (v) => {
      const r = await api.post("/auth/password/forgot", { email: v.email.trim() });
      alert.show(r.message, "success");
    },
  });
  return card(
    "Reset your password",
    "We'll email you a link to choose a new one.",
    form,
    h("div", { class: "auth-card__links" }, h("a", { href: "#/login" }, "Back to log in")),
  );
}

export function resetView({ query }) {
  // Keep the token in memory and remove it from the address bar.
  const token = query.get("token") || "";
  history.replaceState(null, "", "#/reset");
  const fields = {
    password: passwordField({
      name: "password",
      label: "New password",
      autocomplete: "new-password",
      required: true,
      hint: "At least 10 characters.",
    }),
  };
  const alert = alertBox();
  const submit = h("button", { type: "submit", class: "btn btn--primary btn--block" }, "Save new password");
  const form = h("form", { class: "form" }, alert, fields.password, submit);
  handleSubmit(form, {
    fields,
    alert,
    submit,
    busyLabel: "Saving…",
    onSubmit: async (v) => {
      signedIn(await api.post("/auth/password/reset", { token, password: v.password }));
      navigate("/dashboard", { replace: true });
    },
  });
  if (!token) {
    queueMicrotask(() => alert.show("This link is incomplete. Request a new reset link."));
  }
  return card(
    "Choose a new password",
    "You'll be signed out of other devices.",
    form,
    h("div", { class: "auth-card__links" }, h("a", { href: "#/forgot" }, "Request a new link")),
  );
}
