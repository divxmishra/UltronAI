// Interview Studio: setup, the live text interview, and the report.
// The server owns the session state; this view only sends events (each with a unique id so
// retries are safe) and renders what the server returns. Drafts autosave. A reload or a lost
// connection pauses the clock; the user always resumes explicitly.
import { announce } from "../../core/a11y.js";
import { api, ApiError } from "../../core/api.js";
import { h } from "../../core/dom.js";
import { alertBox, showError } from "../../core/form.js";
import { navigate } from "../../core/router.js";
import { disclosure, emptyState, errorState, firstUseTip, fmtDate, load, loading, pageHeader, pill } from "../../core/ui.js";
import { dictation, installLanguage, micCheck, readAloudVoices, recognitionSupport, speak, stopSpeaking } from "./voice.js";

const TYPE_LABEL = { hr: "HR", technical: "Technical", project: "Project", behavioral: "Behavioural", mixed: "Mixed", custom: "Custom topics" };
const DIFFICULTY = [["1", "Easier"], ["2", "Standard"], ["3", "Harder"]];
const STATE_LABEL = { planned: "Not started", active: "In progress", paused: "Paused", interrupted: "Paused", completed: "Completed", abandoned: "Abandoned", expired: "Expired" };
const STATUS_LABEL = { answered: "Answered", skipped: "Skipped", unanswered: "Not answered" };

const eventId = () => (crypto.randomUUID ? crypto.randomUUID().replaceAll("-", "") : `${Date.now()}${Math.random().toString(16).slice(2)}`);

function fmtClock(sec) {
  const s = Math.max(0, Math.round(sec));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

function select(label, name, options, value, hint) {
  const id = `iv-${name}`;
  const control = h("select", { id, name, class: "input" }, options.map(([v, t]) => h("option", { value: v }, t)));
  control.value = value;
  return h("div", { class: "field" }, h("label", { class: "field__label", for: id }, label), hint ? h("p", { class: "field__hint" }, hint) : null, control);
}

// ── Studio (setup + history) ─────────────────────────────────────────────────────────────

function setupForm(o) {
  const alert = alertBox();
  const goalOpts = o.goals.map((g) => [g.id, g.is_primary ? `${g.title} (primary)` : g.title]);
  const roleSel = select("Target role", "goal", [...goalOpts, ["__other", "Another role…"]], goalOpts[0]?.[0] || "__other");
  const roleText = h("input", { id: "iv-role", name: "role_title", class: "input", maxlength: 160, autocomplete: "off", placeholder: "e.g. Data Analyst" });
  const roleTextWrap = h("div", { class: "field" }, h("label", { class: "field__label", for: "iv-role" }, "Role title"), roleText);
  const typeSel = select("Interview type", "kind", o.types.map((t) => [t, TYPE_LABEL[t]]), "mixed");
  const topics = h("input", { id: "iv-topics", class: "input", maxlength: 300, autocomplete: "off", placeholder: "e.g. sql, joins, teamwork" });
  const topicsWrap = h(
    "div",
    { class: "field" },
    h("label", { class: "field__label", for: "iv-topics" }, "Topics"),
    h("p", { class: "field__hint" }, "Comma-separated. We use topics from our question bank."),
    topics,
  );
  const diff = select("Difficulty", "difficulty", DIFFICULTY, "2");
  const dur = select("Duration", "duration", o.durations.map((d) => [String(d), `${d} minutes`]), "15");
  const lang = select("Language", "language", o.languages.map((l) => [l.code, l.label]), "en", "Questions are in English for now. You can answer in any of these.");
  const fu = select("Follow-up questions", "followups", [["0", "None"], ["1", "Up to 1 per question"], ["2", "Up to 2 per question"]], "1");
  const strict = h("input", { type: "checkbox", id: "iv-strict", class: "check__box" });
  strict.checked = true;
  const submit = h("button", { type: "submit", class: "btn btn--primary" }, "Plan interview");

  const sync = () => {
    roleTextWrap.hidden = roleSel.querySelector("select").value !== "__other";
    topicsWrap.hidden = typeSel.querySelector("select").value !== "custom";
  };
  roleSel.querySelector("select").addEventListener("change", sync);
  typeSel.querySelector("select").addEventListener("change", sync);
  sync();

  const form = h(
    "form",
    { class: "form iv-setup", novalidate: true },
    alert,
    h("div", { class: "fact-form__grid" }, roleSel, roleTextWrap, typeSel, topicsWrap, diff, dur, lang, fu),
    h(
      "fieldset",
      { class: "chips" },
      h("legend", { class: "field__label" }, "Mode"),
      h(
        "div",
        { class: "chips__row" },
        h("label", { class: "chips__chip" }, h("input", { type: "radio", name: "mode", value: "text", class: "chips__box", checked: true }), h("span", {}, "Text")),
        h("label", { class: "chips__chip" }, h("input", { type: "radio", name: "mode", value: "voice", class: "chips__box" }), h("span", {}, "Voice")),
      ),
      h("p", { class: "field__hint" }, o.voice_note),
    ),
    h(
      "div",
      { class: "field check" },
      h("label", { for: "iv-strict", class: "check__label" }, strict, "Strict interview (no hints until the report)"),
      h("p", { class: "field__hint" }, "Turn off for practice mode: short tips after each answer."),
    ),
    h("div", { class: "fact-form__actions" }, submit),
  );
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    alert.hide();
    const goal = roleSel.querySelector("select").value;
    const kind = typeSel.querySelector("select").value;
    const body = {
      kind,
      difficulty: Number(diff.querySelector("select").value),
      duration_minutes: Number(dur.querySelector("select").value),
      language: lang.querySelector("select").value,
      max_followups: Number(fu.querySelector("select").value),
      strict: strict.checked,
      mode: form.querySelector('input[name="mode"]:checked')?.value || "text",
      topics: kind === "custom" ? topics.value.split(",").map((t) => t.trim()).filter(Boolean) : [],
    };
    if (goal === "__other") {
      if (!roleText.value.trim()) {
        alert.show("Type the role you're preparing for.");
        roleText.focus();
        return;
      }
      body.role_title = roleText.value.trim();
    } else body.goal_id = goal;
    submit.disabled = true;
    try {
      const s = await api.post("/interviews", body);
      navigate(`/interview/session?id=${s.id}`);
    } catch (err) {
      showError(err, { alert });
    } finally {
      submit.disabled = false;
    }
  });
  return form;
}

function historyList(items) {
  if (!items.length) return h("p", { class: "panel__meta" }, "No interviews yet. Your finished interviews and reports appear here.");
  return h(
    "ul",
    { class: "iv-history", role: "list" },
    items.map((s) => {
      const open = ["planned", "active", "paused", "interrupted"].includes(s.state);
      const done = ["completed", "expired"].includes(s.state);
      return h(
        "li",
        { class: "iv-history__item" },
        h(
          "div",
          {},
          h("p", { class: "iv-history__title" }, `${s.role_title} · ${TYPE_LABEL[s.kind]}`),
          h(
            "p",
            { class: "panel__meta" },
            `${fmtDate(s.created_at)} · ${s.duration_minutes} min · `,
            pill(STATE_LABEL[s.state]),
            done && s.answered !== null ? ` · ${s.answered}/${s.question_count} answered` : "",
            done && s.key_point_coverage !== null ? ` · key points ${s.key_point_coverage}%` : "",
          ),
        ),
        open
          ? h("a", { class: "btn btn--secondary btn--sm", href: `#/interview/session?id=${s.id}` }, "Continue")
          : done
            ? h("a", { class: "btn btn--secondary btn--sm", href: `#/interview/report?id=${s.id}` }, "Report")
            : null,
      );
    }),
  );
}

function studioBody([o, list, active]) {
  const parts = [];
  if (!list.length) {
    parts.push(
      firstUseTip("interview", "Your first interview", [
        "Pick a role and type. Answer in text, or by voice on Chrome; the microphone starts only when you press Speak.",
        "Strict mode gives no hints. Pause any time: the clock stops and your answer is saved.",
        "The report shows what we checked and what we couldn't. Skipped questions aren't counted as wrong.",
      ]),
    );
  }
  const a = active.session;
  if (a) {
    parts.push(
      h(
        "section",
        { class: "next-step", "aria-labelledby": "iv-unfinished" },
        h("p", { class: "next-step__eyebrow" }, "Unfinished interview"),
        h("h2", { id: "iv-unfinished" }, `${a.role_title} · ${TYPE_LABEL[a.kind]}`),
        h("p", {}, a.started_at ? `Question ${a.current ? a.current.number : a.answered_through + 1} of ${a.question_count}. Your answers so far are saved.` : "Planned but not started."),
        h("a", { class: "btn btn--primary btn--sm", href: `#/interview/session?id=${a.id}` }, a.started_at ? "Resume" : "Open"),
      ),
    );
  }
  parts.push(
    h(
      "p",
      { class: "notice" },
      pill("Draft"),
      " Our question bank is a first draft. Reports measure what we can honestly check; an AI judge of technical correctness isn't available yet.",
    ),
  );
  parts.push(h("section", { class: "panel", "aria-labelledby": "iv-new" }, h("h2", { id: "iv-new" }, "New interview"), setupForm(o)));
  parts.push(
    h(
      "section",
      { class: "panel", "aria-labelledby": "iv-practice" },
      h("h2", { id: "iv-practice" }, "Speaking practice"),
      h("p", { class: "panel__meta" }, "Short exercises outside an interview: read aloud, concise and structured answers, summaries, project and technical explanations."),
      h("a", { class: "btn btn--secondary btn--sm", href: "#/interview/practice" }, "Open speaking practice"),
    ),
  );
  parts.push(h("section", { class: "panel", "aria-labelledby": "iv-hist" }, h("h2", { id: "iv-hist" }, "History"), historyList(list)));
  return h("div", { class: "stack" }, parts);
}

export function studioView() {
  const slot = h("div");
  load(slot, () => Promise.all([api.get("/interviews/options"), api.get("/interviews"), api.get("/interviews/active")]), studioBody);
  return h("div", { class: "page" }, pageHeader("Interview Studio", "Practise HR, technical, project and behavioural interviews."), slot);
}

// ── Live session ─────────────────────────────────────────────────────────────────────────

export function sessionView({ query }) {
  const id = query.get("id");
  const root = h("div", { class: "page iv-session" });
  if (!id) {
    root.append(errorState(new ApiError(404, { error: { message: "Interview not found." } })));
    return root;
  }
  const status = alertBox();
  const body = h("div", { class: "stack" });
  root.append(pageHeader("Interview", null), status, body);
  let view = null;
  let timers = [];
  let draftTimer = null;
  let localDraft = null; // text the server hasn't confirmed yet
  let clockStart = 0;
  let firstLoad = true;
  // Voice state lives for this page load only. The microphone is never on after a reload.
  const voice = {
    on: false, // user wants to answer by voice
    support: null, // { state, lang, reason } from recognitionSupport()
    micReady: false,
    micSilent: false, // last mic check measured almost no sound
    dict: null,
    listening: false,
    used: false, // the current answer contains dictated text
    voices: [],
    rate: 1,
    lastSpoken: null,
  };

  function stopVoice() {
    voice.dict?.stop();
    voice.listening = false;
    stopSpeaking();
  }
  function onVisibility() {
    if (document.visibilityState === "hidden" && (voice.listening || voice.dict)) {
      stopVoice();
      status.show("The microphone stopped because the app went to the background. Press Speak to continue.", "error");
    }
  }
  document.addEventListener("visibilitychange", onVisibility);

  const stopTimers = () => {
    timers.forEach(clearInterval);
    timers = [];
  };
  const alive = () => {
    if (!root.isConnected) {
      stopTimers();
      stopVoice();
      document.removeEventListener("visibilitychange", onVisibility);
      window.removeEventListener("online", onOnline);
      window.removeEventListener("offline", onOffline);
      return false;
    }
    return true;
  };
  function onOffline() {
    if (!alive()) return;
    status.show("You're offline. Your typed answer is kept here. The clock pauses once the server notices; resume when you're back.", "error");
  }
  async function onOnline() {
    if (!alive()) return;
    status.hide();
    await refresh();
  }
  window.addEventListener("online", onOnline);
  window.addEventListener("offline", onOffline);

  async function sendEvent(type, extra = {}) {
    const payload = { client_event_id: eventId(), type, ...extra };
    // Same id on retry: the server applies it at most once.
    for (let attempt = 0; attempt < 3; attempt++) {
      try {
        return await api.post(`/interviews/${id}/events`, payload);
      } catch (err) {
        if (!(err instanceof ApiError) || err.status !== 0 || attempt === 2) throw err;
        await new Promise((r) => setTimeout(r, 1000 * (attempt + 1)));
      }
    }
    return null;
  }

  async function act(type, extra) {
    status.hide();
    try {
      const v = await sendEvent(type, extra);
      show(v);
      return v;
    } catch (err) {
      if (err instanceof ApiError && err.code === "stale") await refresh();
      showError(err, { alert: status });
      return null;
    }
  }

  async function refresh() {
    try {
      show(await api.get(`/interviews/${id}`));
    } catch (err) {
      body.replaceChildren(errorState(err, refresh));
    }
  }

  function saveDraft(index, text) {
    localDraft = { index, text };
    clearTimeout(draftTimer);
    draftTimer = setTimeout(async () => {
      try {
        await api.put(`/interviews/${id}/draft`, { question_index: index, text });
        if (localDraft && localDraft.text === text) localDraft = null;
      } catch {
        /* kept locally; retried on next keystroke or submit */
      }
    }, 1200);
  }

  function startClock(v) {
    stopTimers();
    clockStart = performance.now();
    if (v.state !== "active") return;
    timers.push(
      setInterval(() => {
        if (!alive()) return;
        const el = root.querySelector("[data-clock]");
        if (!el) return;
        const left = v.time.remaining_seconds - (performance.now() - clockStart) / 1000;
        el.textContent = left > 0 ? fmtClock(left) : "Time's up";
        if (left <= 0 && !root.querySelector("[data-timeup]")) {
          const note = h("p", { class: "notice", "data-timeup": "", role: "status" }, `Time's up. You have about ${Math.round(v.time.finishing_window_seconds / 60)} minute(s) to finish this answer.`);
          root.querySelector(".iv-question")?.after(note);
        }
      }, 1000),
    );
    timers.push(
      setInterval(async () => {
        if (!alive()) return;
        try {
          const hb = await api.post(`/interviews/${id}/heartbeat`);
          if (hb.state !== "active") refresh();
        } catch {
          /* offline handler explains; server stops the clock on its own */
        }
      }, v.time.heartbeat_seconds * 1000),
    );
  }

  function show(v) {
    if (!v) return;
    // Any server update (answer, pause, next question) ends listening; it never restarts by itself.
    if (voice.listening) stopVoice();
    if (view === null) voice.on = v.mode === "voice";
    view = v;
    if (["completed", "expired"].includes(v.state)) {
      stopTimers();
      navigate(`/interview/report?id=${id}`, { replace: true });
      return;
    }
    if (v.state === "abandoned") {
      stopTimers();
      body.replaceChildren(emptyState({ iconName: "mic", title: "Interview abandoned", body: "It won't be scored.", action: h("a", { class: "btn btn--primary btn--sm", href: "#/interview" }, "Back to Interview Studio") }));
      return;
    }
    root.querySelector(".page-head h1").textContent = `${v.role_title} · ${TYPE_LABEL[v.kind]}`;
    if (v.state === "planned") body.replaceChildren(planned(v));
    else body.replaceChildren(live(v));
    startClock(v);
    const o = v.outcome || {};
    if (o.reminder) announce(o.reminder);
    else if (o.followup) announce(`Follow-up: ${o.followup}`);
    else if (v.current && o && !o.duplicate) announce(`Question ${v.current.number}`);
  }

  function planned(v) {
    const counts = {};
    v.plan.forEach((p) => (counts[p.type] = (counts[p.type] || 0) + 1));
    return h(
      "section",
      { class: "panel", "aria-labelledby": "iv-plan" },
      h("h2", { id: "iv-plan" }, "Your plan"),
      h("p", {}, `${v.question_count} questions · about ${v.duration_minutes} minutes · ${v.strict ? "strict interview" : "practice mode"}`),
      h("ul", { class: "iv-plan", role: "list" }, Object.entries(counts).map(([t, n]) => h("li", {}, `${TYPE_LABEL[t]}: ${n}`))),
      v.limitations.length ? h("ul", { class: "iv-limits" }, v.limitations.map((l) => h("li", {}, l))) : null,
      h("p", { class: "panel__meta" }, "You can pause at any time. Pauses and connection problems don't use up your time."),
      h(
        "div",
        { class: "fact-form__actions" },
        h("button", { type: "button", class: "btn btn--primary", onclick: () => act("start") }, "Start interview"),
        h("button", { type: "button", class: "btn btn--ghost", onclick: () => window.confirm("Discard this planned interview?") && act("abandon") }, "Discard"),
      ),
    );
  }

  function live(v) {
    const q = v.current;
    const paused = v.state !== "active";
    if (!q) return loading();
    const area = h("textarea", { id: "iv-answer", class: "input input--area iv-answer", rows: 8, maxlength: 20000, "aria-describedby": "iv-answer-hint" });
    const restored = localDraft && localDraft.index === q.index ? localDraft.text : q.draft || "";
    area.value = v.outcome?.followup ? "" : restored;
    area.addEventListener("input", () => saveDraft(q.index, area.value));
    const submit = h("button", { type: "submit", class: "btn btn--primary", disabled: paused }, q.followup ? "Submit follow-up" : "Submit answer");
    const form = h(
      "form",
      { class: "form", novalidate: true },
      h("label", { class: "field__label", for: "iv-answer" }, "Your answer"),
      h("p", { id: "iv-answer-hint", class: "field__hint" }, "Saved as you type. Take your time; pausing never submits."),
      area,
      h(
        "div",
        { class: "fact-form__actions" },
        submit,
        h("button", { type: "button", class: "btn btn--secondary", disabled: paused, onclick: () => window.confirm("Skip this question? It's recorded as not answered, not as wrong.") && act("skip", { question_index: q.index }) }, "Skip"),
      ),
    );
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      if (!area.value.trim()) {
        status.show("Type an answer, or skip the question.");
        area.focus();
        return;
      }
      clearTimeout(draftTimer);
      submit.disabled = true;
      stopVoice();
      const extra = { question_index: q.index, text: area.value, input_mode: voice.used ? "voice" : "text" };
      const conf = voice.used ? voice.dict?.averageConfidence() : null;
      if (conf !== null && conf !== undefined) extra.stt_confidence = conf;
      const r = await act("answer", extra);
      if (r) {
        localDraft = null;
        voice.used = false;
        voice.dict?.reset();
      } else submit.disabled = false;
    });
    const o = v.outcome || {};
    const remaining = v.time.remaining_seconds;
    return h(
      "div",
      { class: "stack" },
      h(
        "div",
        { class: "iv-bar" },
        h("span", {}, `Question ${q.number} of ${v.question_count}`),
        h("span", { class: "iv-bar__clock" }, paused ? "Paused · " : "", h("span", { "data-clock": "", "aria-label": "Time left" }, remaining > 0 ? fmtClock(remaining) : "Time's up")),
        paused
          ? h("button", { type: "button", class: "btn btn--primary btn--sm", onclick: () => act("resume") }, "Resume")
          : h("button", { type: "button", class: "btn btn--secondary btn--sm", onclick: () => act("pause") }, "Pause"),
        h(
          "button",
          {
            type: "button",
            class: "btn btn--ghost btn--sm",
            onclick: () => {
              const left = v.question_count - q.number;
              const msg = left > 0 ? `End now? ${left} question(s) won't be asked, so those topics won't be covered in your report.` : "End the interview now?";
              if (window.confirm(msg)) act("end", { confirm: true });
            },
          },
          "End",
        ),
      ),
      paused
        ? h(
            "p",
            { class: "notice", role: "status" },
            v.state === "interrupted" ? "The interview was paused because the page reloaded or the connection dropped. " : "Paused. ",
            "Your answer is saved and the clock is stopped. Resume when you're ready.",
          )
        : null,
      h(
        "section",
        { class: "panel iv-question", "aria-labelledby": "iv-q" },
        h("p", { class: "panel__meta" }, `${TYPE_LABEL[q.type] || q.type} · ${q.topic}`),
        h("h2", { id: "iv-q", class: "iv-question__text" }, q.text),
        q.followup ? h("p", { class: "iv-followup" }, h("strong", {}, "Follow-up: "), q.followup) : null,
      ),
      voicePanel(v, q, area, paused),
      o.reminder ? h("p", { class: "notice", role: "status" }, o.reminder) : null,
      v.coaching?.length ? h("div", { class: "notice" }, h("strong", {}, "Tips on your last answer"), h("ul", {}, v.coaching.map((c) => h("li", {}, c)))) : null,
      form,
    );
  }

  // ── voice panel ──────────────────────────────────────────────────────────────────────
  function voicePanel(v, q, area, paused) {
    const slot = h("section", { class: "panel iv-voice", "aria-label": "Voice" });
    const caption = h("p", { class: "iv-voice__interim", "aria-live": "polite" });
    const render = () => {
      if (!slot.isConnected && slot.childElementCount) return;
      const parts = [];
      const toggle = h(
        "button",
        { type: "button", class: "btn btn--secondary btn--sm", "aria-pressed": String(voice.on), onclick: () => {
          voice.on = !voice.on;
          if (!voice.on) stopVoice();
          render();
        } },
        voice.on ? "Type instead" : "Answer by voice",
      );
      parts.push(h("div", { class: "iv-voice__head" }, h("h2", { class: "iv-subhead" }, "Voice"), toggle));
      if (!voice.on) {
        parts.push(h("p", { class: "panel__meta" }, "Optional. Speech is turned into text on this device; you can edit it before submitting."));
        return slot.replaceChildren(...parts.filter(Boolean));
      }
      if (!voice.support) {
        parts.push(loading("Checking voice support…"));
        recognitionSupport(v.language).then((s) => {
          voice.support = s;
          readAloudVoices(v.language).then((vs) => {
            voice.voices = vs;
            voice.rerender?.();
          });
        });
        return slot.replaceChildren(...parts.filter(Boolean));
      }
      const s = voice.support;
      if (s.state === "unavailable") {
        parts.push(h("p", { class: "notice" }, `Voice isn't available here: ${s.reason} Your interview continues in text; nothing changes.`));
        return slot.replaceChildren(...parts.filter(Boolean));
      }
      if (s.state === "downloadable" || s.state === "downloading") {
        parts.push(
          h("p", { class: "panel__meta" }, "Your browser needs its on-device speech pack for this language (about 60 MB, downloaded by the browser once)."),
          h("button", { type: "button", class: "btn btn--secondary btn--sm", onclick: async (e) => {
            e.currentTarget.disabled = true;
            e.currentTarget.textContent = "Downloading…";
            const ok = await installLanguage(s.lang);
            voice.support = ok ? { ...s, state: "available" } : await recognitionSupport(v.language);
            if (!ok && voice.support.state !== "available") status.show("The speech pack couldn't be installed. You can keep answering in text.");
            render();
          } }, s.state === "downloading" ? "Check again" : "Download speech pack"),
        );
        return slot.replaceChildren(...parts.filter(Boolean));
      }
      if (!voice.micReady) {
        const meter = h("span", { class: "iv-meter__fill" });
        parts.push(
          h("p", {}, "We use the microphone only while you press Speak, to turn your speech into text on this device. Audio is never sent or saved."),
          h("div", { class: "iv-meter", role: "img", "aria-label": "Microphone level" }, meter),
          h("button", { type: "button", class: "btn btn--primary btn--sm", onclick: async (e) => {
            e.currentTarget.disabled = true;
            e.currentTarget.textContent = "Listening… say a few words";
            const r = await micCheck((lvl) => (meter.style.width = `${Math.round(lvl * 100)}%`));
            voice.micSilent = r.silent;
            if (r.ok) {
              voice.micReady = true;
              announce(r.device ? `Microphone ready: ${r.device}.` : "Microphone ready.");
            } else status.show(r.reason);
            render();
          } }, voice.micSilent ? "Check again" : "Check microphone"),
          // A quiet microphone can fail the level check yet work for speech: never lock the user out.
          voice.micSilent
            ? h("button", { type: "button", class: "btn btn--secondary btn--sm", onclick: () => {
                voice.micReady = true;
                status.hide();
                render();
              } }, "Continue anyway")
            : null,
        );
        return slot.replaceChildren(...parts.filter(Boolean));
      }
      // Ready: dictation and read-aloud
      if (!voice.dict) {
        voice.dict = dictation(s.lang, {
          onFinal: (text) => {
            if (!text) return;
            const target = root.querySelector("#iv-answer");
            if (!target) return;
            target.value = (target.value.trim() ? `${target.value.trimEnd()} ` : "") + text;
            voice.used = true;
            target.dispatchEvent(new Event("input"));
          },
          onInterim: (text) => {
            const c = root.querySelector(".iv-voice__interim");
            if (c) c.textContent = text ? `Hearing: ${text}` : "";
          },
          onState: (st, msg) => {
            voice.listening = st === "listening";
            if (st === "error") status.show(`${msg} You can keep typing.`);
            voice.rerender?.();
          },
        });
      }
      const speakBtn = voice.listening
        ? h("button", { type: "button", class: "btn btn--primary btn--sm", onclick: () => voice.dict.stop() }, "Stop")
        : h("button", { type: "button", class: "btn btn--primary btn--sm", disabled: paused, onclick: () => {
            stopSpeaking(); // the user talking interrupts the read-aloud
            status.hide();
            voice.dict.start();
          } }, "Speak");
      const controls = [speakBtn];
      if (voice.voices.length) {
        controls.push(h("button", { type: "button", class: "btn btn--secondary btn--sm", onclick: () => speak(q.followup || q.text, voice.voices[0], voice.rate) }, "Read question"));
        const rate = h("select", { id: "iv-rate", class: "input input--sm" }, [["0.8", "Slower"], ["1", "Normal"], ["1.2", "Faster"]].map(([val, t]) => h("option", { value: val }, t)));
        rate.value = String(voice.rate);
        rate.addEventListener("change", () => (voice.rate = Number(rate.value)));
        controls.push(h("label", { class: "iv-voice__rate", for: "iv-rate" }, "Speed ", rate));
      }
      parts.push(
        h("div", { class: "fact-form__actions" }, controls),
        voice.listening ? h("p", { class: "iv-voice__status", role: "status" }, "Listening. Pausing to think is fine; nothing is submitted until you press Submit.") : null,
        caption,
        h("p", { class: "panel__meta" }, voice.voices.length ? "The question is always shown as text. Read-aloud uses a voice on this device." : "Read-aloud isn't available: no on-device voice for this language. The question is shown as text."),
      );
      return slot.replaceChildren(...parts.filter(Boolean));
    };
    voice.rerender = render; // callbacks always update the panel on screen
    render();
    // Read a new question aloud once, if voice is on and ready (never for a re-render).
    const key = `${q.index}:${q.followup || ""}`;
    if (voice.on && voice.micReady && voice.voices.length && !paused && voice.lastSpoken !== key) {
      voice.lastSpoken = key;
      speak(q.followup || q.text, voice.voices[0], voice.rate);
    }
    return slot;
  }

  (async () => {
    body.replaceChildren(loading());
    try {
      let v = await api.get(`/interviews/${id}`);
      // A fresh load of an active session means a reload or a new tab: stop the clock and
      // let the user resume explicitly.
      if (firstLoad && v.state === "active") v = await sendEvent("interrupt");
      firstLoad = false;
      show(v);
    } catch (err) {
      body.replaceChildren(errorState(err, refresh));
    }
  })();
  return root;
}

// ── Report ───────────────────────────────────────────────────────────────────────────────

function tile(label, value, note) {
  return h("div", { class: "iv-tile" }, h("p", { class: "iv-tile__label" }, label), h("p", { class: "iv-tile__value" }, value), note ? h("p", { class: "panel__meta" }, note) : null);
}

function turnDetail(t, sessionId, rerender) {
  const parts = [];
  parts.push(h("p", {}, h("strong", {}, "Question: "), t.question));
  parts.push(t.answer ? h("p", { class: "iv-answer-text" }, h("strong", {}, "Your answer: "), t.answer) : h("p", { class: "panel__meta" }, "No answer recorded. This isn't counted as wrong."));
  for (const f of t.followups || []) {
    parts.push(h("p", {}, h("strong", {}, "Follow-up: "), f.prompt, f.answer ? h("span", { class: "iv-answer-text" }, ` — ${f.answer}`) : " (not answered)"));
  }
  if (t.key_points?.length) {
    parts.push(
      h("h3", { class: "iv-subhead" }, "Key points we looked for"),
      h(
        "ul",
        { class: "skill-rows", role: "list" },
        t.key_points.map((k) => h("li", { class: `skill-row skill-row--${k.mentioned ? "matched" : "missing"}` }, h("span", { class: "skill-row__status" }, k.mentioned ? "Mentioned" : "Not found"), h("span", { class: "skill-row__name" }, k.point))),
      ),
      h("p", { class: "panel__meta" }, "This checks whether the words appear, not whether your explanation is correct."),
    );
  }
  if (t.coverage_note) parts.push(h("p", { class: "panel__meta" }, t.coverage_note));
  if (t.communication) {
    const c = t.communication;
    parts.push(h("p", { class: "panel__meta" }, `Delivery (separate from correctness): ${c.words} words, ${c.sentences} sentence(s), ${c.filler_words} filler word(s).`));
  }
  if (t.structure) {
    const s = t.structure;
    parts.push(h("p", { class: "panel__meta" }, `Structure cues: situation ${s.situation ? "yes" : "no"}, action ${s.action ? "yes" : "no"}, result ${s.result ? "yes" : "no"}.`));
  }
  if (t.actions?.length) parts.push(h("h3", { class: "iv-subhead" }, "What to try next"), h("ul", {}, t.actions.map((a) => h("li", {}, a))));
  // Dispute
  const note = h("textarea", { class: "input input--area", rows: 2, maxlength: 2000, "aria-label": `Why you disagree with question ${t.index + 1}` });
  const alert = alertBox();
  const dispute = h(
    "form",
    { class: "form iv-dispute", novalidate: true },
    alert,
    note,
    h("button", { type: "submit", class: "btn btn--secondary btn--sm" }, "Send dispute"),
  );
  dispute.addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      rerender(await api.post(`/interviews/${sessionId}/report/disputes`, { turn_index: t.index, note: note.value }));
      announce("Dispute recorded.");
    } catch (err) {
      showError(err, { alert });
    }
  });
  parts.push(disclosure("Disagree with this assessment?", dispute));
  return h("li", { class: "iv-turn" }, disclosure(`${t.index + 1}. ${t.topic} — ${STATUS_LABEL[t.status] || t.status}${t.coverage !== null && t.coverage !== undefined ? ` · ${Math.round(t.coverage * 100)}% key points` : ""}`, ...parts));
}

function reportBody(data, sessionId, rerender) {
  const r = data.report;
  const s = data.session;
  const sc = r.scores;
  const parts = [];
  parts.push(h("section", { class: "next-step", "aria-labelledby": "rep-sum" }, h("p", { class: "next-step__eyebrow" }, "Summary"), h("h2", { id: "rep-sum" }, r.summary)));
  parts.push(
    h(
      "section",
      { class: "iv-tiles", "aria-label": "Scores" },
      tile("Answered", `${sc.answered} of ${sc.total}`),
      tile("Key points mentioned", sc.key_point_coverage === null ? "Not measured" : `${sc.key_point_coverage}%`, sc.key_point_coverage === null ? "Measured for English technical answers." : null),
      tile("Technical correctness", "Not assessed", "Needs an approved AI evaluator."),
      tile("Filler words", `${r.communication.filler_rate_per_100} per 100 words`, "Delivery only."),
    ),
  );
  parts.push(h("section", { class: "panel", "aria-labelledby": "rep-q" }, h("h2", { id: "rep-q" }, "Question by question"), h("ul", { class: "iv-turns", role: "list" }, r.turns.map((t) => turnDetail(t, sessionId, rerender)))));
  if (r.not_reached?.length) {
    parts.push(h("p", { class: "notice" }, `Not reached: ${r.not_reached.map((n) => n.topic).join(", ")}.`));
  }
  parts.push(
    h(
      "section",
      { class: "panel", "aria-labelledby": "rep-lim" },
      h("h2", { id: "rep-lim" }, "Limits of this report"),
      h("ul", { class: "iv-limits" }, r.limitations.map((l) => h("li", {}, l))),
      h("p", { class: "panel__meta" }, `Evaluator ${r.evaluator} · rubric ${r.rubric_version} · questions ${s.bank_version} · ${s.language} · difficulty ${s.difficulty} · ${s.duration_minutes} min`),
    ),
  );
  if (r.disputes.length || data.reassessments.length) {
    parts.push(
      h(
        "section",
        { class: "panel", "aria-labelledby": "rep-disp" },
        h("h2", { id: "rep-disp" }, "Disputes and reassessments"),
        h("ul", {}, r.disputes.map((d) => h("li", {}, `Question ${d.turn_index + 1}: "${d.note}" — ${d.status}${d.resolution ? `. ${d.resolution}` : ""}`))),
        data.reassessments.map((x) => h("p", { class: "panel__meta" }, `Reassessed ${fmtDate(x.created_at)}: ${x.reassessment_note}`)),
        h("p", { class: "panel__meta" }, "The original report above never changes."),
      ),
    );
  }
  const open = r.disputes.some((d) => d.status === "open");
  if (open) {
    parts.push(
      h(
        "button",
        {
          type: "button",
          class: "btn btn--secondary",
          onclick: async () => rerender(await api.post(`/interviews/${sessionId}/report/reassess`)),
        },
        "Request reassessment",
      ),
    );
  }
  if (data.comparable.length) {
    parts.push(
      h(
        "section",
        { class: "panel", "aria-labelledby": "rep-cmp" },
        h("h2", { id: "rep-cmp" }, "Earlier, comparable interviews"),
        h("p", { class: "panel__meta" }, "Same role, type and language, difficulty within one step, same rubric."),
        h("ul", {}, data.comparable.map((c) => h("li", {}, `${fmtDate(c.ended_at)}: ${c.answered}/${c.total} answered, key points ${c.key_point_coverage === null ? "not measured" : `${c.key_point_coverage}%`} (difficulty ${c.difficulty}, ${c.duration_minutes} min)`))),
      ),
    );
  }
  parts.push(
    h(
      "div",
      { class: "fact-form__actions" },
      h("a", { class: "btn btn--primary", href: "#/interview" }, "Practise again"),
      h(
        "button",
        {
          type: "button",
          class: "btn btn--ghost",
          onclick: async () => {
            if (!window.confirm("Delete this interview, its answers and its report? This can't be undone.")) return;
            await api.del(`/interviews/${sessionId}`);
            navigate("/interview");
          },
        },
        "Delete interview",
      ),
    ),
  );
  return h("div", { class: "stack" }, parts);
}

export function reportView({ query }) {
  const id = query.get("id");
  const slot = h("div");
  const rerender = (data) => slot.replaceChildren(reportBody(data, id, rerender));
  load(slot, () => api.get(`/interviews/${id}/report`), (data) => reportBody(data, id, rerender));
  return h("div", { class: "page" }, pageHeader("Interview report", "Evidence first. Nothing here is a hiring verdict."), slot);
}
