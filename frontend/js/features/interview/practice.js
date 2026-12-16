// Speaking practice (CLAUDE.md §9 communication coaching): separate from interviews, with
// deterministic feedback on observable behaviour only. Voice uses the same on-device
// recognition as interviews (decision 0011): audio never leaves the browser; only the text and,
// for voice, the speaking time are sent.
import { announce } from "../../core/a11y.js";
import { api } from "../../core/api.js";
import { h } from "../../core/dom.js";
import { alertBox, showError } from "../../core/form.js";
import { fmtDate, load, loading, pageHeader, pill } from "../../core/ui.js";
import { dictation, installLanguage, micCheck, recognitionSupport } from "./voice.js";

const BAND = { steady: "steady", fast: "fast", slow: "slow", not_measured: "not measured" };

export function practiceView() {
  const slot = h("div");
  const root = h(
    "div",
    { class: "page" },
    pageHeader("Speaking practice", "Short exercises for clear, structured answers. Feedback covers what we can measure honestly."),
    slot,
  );
  load(slot, () => Promise.all([api.get("/coaching/modes"), api.get("/coaching/attempts")]), ([modes, attempts]) => practiceBody(root, modes, attempts));
  return root;
}

function practiceBody(root, modes, attempts) {
  const state = { mode: modes.modes[0], idx: 0, history: attempts, result: null };
  const voice = { support: null, micReady: false, micSilent: false, dict: null, listening: false, used: false, ms: 0, since: 0, lang: null };
  const alert = alertBox();
  const answer = h("textarea", { id: "pr-answer", class: "input", rows: 6, maxlength: 5000 });
  const voiceSlot = h("div", { class: "iv-voice" });
  const promptSlot = h("div");
  const resultSlot = h("div", { "aria-live": "polite" });
  const histSlot = h("div");

  const prompt = () => state.mode.prompts[state.idx];

  function stopListening() {
    if (voice.dict && voice.listening) voice.dict.stop();
  }

  function resetAttempt() {
    stopListening();
    voice.dict = null;
    voice.used = false;
    voice.ms = 0;
    answer.value = "";
    state.result = null;
    resultSlot.replaceChildren();
  }

  // Leaving the page or hiding the tab stops the microphone; it never restarts by itself.
  const onHide = () => {
    if (document.hidden) stopListening();
  };
  document.addEventListener("visibilitychange", onHide);
  window.addEventListener("hashchange", () => {
    stopListening();
    document.removeEventListener("visibilitychange", onHide);
  }, { once: true });

  const modeSel = h("select", { id: "pr-mode", class: "input" }, modes.modes.map((m) => h("option", { value: m.id }, m.label)));
  modeSel.addEventListener("change", () => {
    state.mode = modes.modes.find((m) => m.id === modeSel.value);
    state.idx = 0;
    voice.support = null;
    resetAttempt();
    renderPrompt();
    renderVoice();
    renderHistory();
  });
  const nextBtn = h("button", { type: "button", class: "btn btn--secondary btn--sm", onclick: () => {
    state.idx = (state.idx + 1) % state.mode.prompts.length;
    voice.support = null;
    resetAttempt();
    renderPrompt();
    renderVoice();
  } }, "Another prompt");

  function renderPrompt() {
    const p = prompt();
    const isPassage = ["read_aloud", "summarize"].includes(state.mode.id);
    promptSlot.replaceChildren(
      h("p", { class: "panel__meta" }, state.mode.goal),
      h("h2", { class: "iv-subhead" }, isPassage ? "Passage" : "Prompt"),
      h("p", { class: "pr-prompt", lang: p.language === "hi" ? "hi" : "en" }, p.text),
    );
  }

  function renderVoice() {
    const parts = [h("h2", { class: "iv-subhead" }, "Voice (optional)")];
    const p = prompt();
    if (!voice.support) {
      parts.push(
        h("p", { class: "panel__meta" }, "Speech is turned into text on this device. Audio is never sent or saved."),
        h("button", { type: "button", class: "btn btn--secondary btn--sm", onclick: async () => {
          voiceSlot.replaceChildren(loading("Checking voice support…"));
          voice.support = await recognitionSupport(p.language);
          voice.lang = voice.support.lang;
          renderVoice();
        } }, "Use voice"),
      );
      return voiceSlot.replaceChildren(...parts);
    }
    const s = voice.support;
    if (s.state === "unavailable") {
      parts.push(h("p", { class: "notice" }, `Voice isn't available here: ${s.reason} You can type instead.`));
      return voiceSlot.replaceChildren(...parts);
    }
    if (s.state === "downloadable" || s.state === "downloading") {
      parts.push(h("button", { type: "button", class: "btn btn--secondary btn--sm", onclick: async (e) => {
        e.currentTarget.disabled = true;
        e.currentTarget.textContent = "Downloading…";
        const ok = await installLanguage(s.lang);
        voice.support = ok ? { ...s, state: "available" } : await recognitionSupport(p.language);
        if (!ok && voice.support.state !== "available") alert.show("The speech pack couldn't be installed. You can type instead.");
        renderVoice();
      } }, "Download speech pack"));
      return voiceSlot.replaceChildren(...parts);
    }
    if (!voice.micReady) {
      const meter = h("span", { class: "iv-meter__fill" });
      parts.push(
        h("p", {}, "We use the microphone only while you press Speak. Audio is never sent or saved."),
        h("div", { class: "iv-meter", role: "img", "aria-label": "Microphone level" }, meter),
        h("div", { class: "fact-form__actions" },
          h("button", { type: "button", class: "btn btn--primary btn--sm", onclick: async (e) => {
            e.currentTarget.disabled = true;
            e.currentTarget.textContent = "Listening… say a few words";
            const r = await micCheck((lvl) => (meter.style.width = `${Math.round(lvl * 100)}%`));
            voice.micSilent = r.silent;
            if (r.ok) {
              voice.micReady = true;
              alert.hide();
              announce("Microphone ready.");
            } else alert.show(r.reason);
            renderVoice();
          } }, voice.micSilent ? "Check again" : "Check microphone"),
          voice.micSilent ? h("button", { type: "button", class: "btn btn--secondary btn--sm", onclick: () => {
            voice.micReady = true;
            alert.hide();
            renderVoice();
          } }, "Continue anyway") : null,
        ),
      );
      return voiceSlot.replaceChildren(...parts);
    }
    if (!voice.dict) {
      voice.dict = dictation(s.lang, {
        onFinal: (text) => {
          if (!text) return;
          answer.value = (answer.value.trim() ? `${answer.value.trimEnd()} ` : "") + text;
          voice.used = true;
        },
        onInterim: (text) => {
          const c = voiceSlot.querySelector(".iv-voice__interim");
          if (c) c.textContent = text ? `Hearing: ${text}` : "";
        },
        onState: (st, msg) => {
          const was = voice.listening;
          voice.listening = st === "listening";
          if (voice.listening && !was) voice.since = performance.now();
          if (!voice.listening && was) voice.ms += performance.now() - voice.since; // speaking time only
          if (st === "error") alert.show(`${msg} You can keep typing.`);
          renderVoice();
        },
      });
    }
    parts.push(
      h("div", { class: "fact-form__actions" },
        voice.listening
          ? h("button", { type: "button", class: "btn btn--primary btn--sm", onclick: () => voice.dict.stop() }, "Stop")
          : h("button", { type: "button", class: "btn btn--primary btn--sm", onclick: () => {
              alert.hide();
              voice.dict.start();
            } }, "Speak"),
      ),
      voice.listening ? h("p", { class: "iv-voice__status", role: "status" }, "Listening. Press Stop when you finish.") : null,
      h("p", { class: "iv-voice__interim", "aria-live": "polite" }),
    );
    return voiceSlot.replaceChildren(...parts.filter(Boolean));
  }

  const submit = h("button", { type: "submit", class: "btn btn--primary" }, "Get feedback");
  const form = h(
    "form",
    { class: "stack", novalidate: true },
    h("div", { class: "field" }, h("label", { for: "pr-answer" }, "Your answer"), answer, h("p", { class: "field__hint" }, "Type, or use voice and correct the text before submitting.")),
    h("div", { class: "fact-form__actions" }, submit),
  );
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    stopListening();
    alert.hide();
    if (!answer.value.trim()) {
      alert.show("Say or type something first.");
      answer.focus();
      return;
    }
    const useVoice = voice.used;
    const body = {
      mode: state.mode.id,
      prompt_id: prompt().id,
      text: answer.value.trim(),
      input_mode: useVoice ? "voice" : "text",
    };
    if (useVoice) {
      const conf = voice.dict?.averageConfidence();
      if (typeof conf === "number") body.stt_confidence = Math.max(0, Math.min(1, conf));
      if (voice.ms > 0) body.duration_seconds = Math.min(900, Math.round(voice.ms / 100) / 10);
    }
    submit.disabled = true;
    try {
      const a = await api.post("/coaching/attempts", body);
      state.result = a;
      state.history = [a, ...state.history];
      resultSlot.replaceChildren(resultCard(a));
      announce("Feedback ready.");
      renderHistory();
      voice.dict?.reset?.();
      voice.used = false;
      voice.ms = 0;
    } catch (err) {
      showError(err, { alert });
    } finally {
      submit.disabled = false;
    }
  });

  function renderHistory() {
    const items = state.history.filter((a) => a.mode === state.mode.id);
    if (!items.length) {
      histSlot.replaceChildren(h("p", { class: "panel__meta" }, "No attempts in this mode yet."));
      return;
    }
    histSlot.replaceChildren(
      h("p", { class: "panel__meta" }, "Compare attempts within the same mode only."),
      h(
        "ul",
        { class: "iv-history", role: "list" },
        items.slice(0, 10).map((a) =>
          h(
            "li",
            { class: "iv-history__item" },
            h(
              "div",
              {},
              h("p", { class: "iv-history__title" }, `${fmtDate(a.created_at)} · ${a.input_mode === "voice" ? "Voice" : "Text"}`),
              h("p", { class: "panel__meta" }, summaryLine(a.metrics)),
            ),
            h("button", { type: "button", class: "btn btn--ghost btn--sm", "aria-label": `Delete attempt from ${fmtDate(a.created_at)}`, onclick: async (e) => {
              e.currentTarget.disabled = true;
              try {
                await api.del(`/coaching/attempts/${a.id}`);
                state.history = state.history.filter((x) => x.id !== a.id);
                announce("Attempt deleted.");
                renderHistory();
              } catch (err) {
                showError(err, { alert });
              }
            } }, "Delete"),
          ),
        ),
      ),
    );
  }

  renderPrompt();
  renderVoice();
  renderHistory();
  return h(
    "div",
    { class: "stack" },
    h("p", { class: "notice" }, pill("Draft"), ` Practice prompts are a first draft. We measure length, fillers, structure cues and, for voice, pace. Grammar, vocabulary and relevance are not assessed yet.`),
    alert,
    h(
      "section",
      { class: "panel", "aria-labelledby": "pr-ex" },
      h("h2", { id: "pr-ex" }, "Exercise"),
      h("div", { class: "field" }, h("label", { for: "pr-mode" }, "Practice mode"), modeSel),
      h("div", { class: "fact-form__actions" }, nextBtn),
      promptSlot,
    ),
    h("section", { class: "panel", "aria-label": "Answer" }, voiceSlot, form),
    resultSlot,
    h("section", { class: "panel", "aria-labelledby": "pr-hist" }, h("h2", { id: "pr-hist" }, "Your attempts"), histSlot),
    h("p", {}, h("a", { href: "#/interview" }, "Back to Interview Studio")),
  );
}

function summaryLine(m) {
  const c = m.communication;
  const bits = [`${c.words} words`, `fillers ${c.filler_rate_per_100}/100 words`];
  if (m.pace.wpm) bits.push(`${m.pace.wpm} wpm`);
  if (m.checks.read_aloud) bits.push(`${m.checks.read_aloud.match_percent}% of passage`);
  return bits.join(" · ");
}

function yesNo(v) {
  return v === null || v === undefined ? "not measured" : v ? "yes" : "not found";
}

function resultCard(a) {
  const m = a.metrics;
  const c = m.communication;
  const rows = [
    ["Words", String(c.words)],
    ["Sentences", `${c.sentences} (average ${c.avg_sentence_words} words)`],
    ["Filler words", `${c.filler_words} (${c.filler_rate_per_100} per 100 words)`],
    ["Pace", m.pace.wpm ? `${m.pace.wpm} words per minute: ${BAND[m.pace.band]}` : "not measured (voice only)"],
  ];
  const ch = m.checks;
  if (ch.read_aloud) rows.push(["Passage read", `${ch.read_aloud.match_percent}%`]);
  if (ch.word_limit) rows.push(["Within the word limit", ch.within_limit ? "yes" : `no (limit ${ch.word_limit})`]);
  if (ch.structure) for (const [k, v] of Object.entries(ch.structure)) rows.push([`Structure: ${k}`, yesNo(v)]);
  if (ch.project_parts) for (const [k, v] of Object.entries(ch.project_parts)) rows.push([`Project: ${k}`, yesNo(v)]);
  if ("has_example" in ch) rows.push(["Example given", yesNo(ch.has_example)], ["Reasons given", yesNo(ch.gives_reasons)]);
  if ("reached_target" in ch) rows.push(["Spoke for the target time", yesNo(ch.reached_target)]);
  if (ch.length_percent_of_original !== undefined) rows.push(["Length vs original", `${ch.length_percent_of_original}%`]);
  for (const k of ch.key_points || []) rows.push([`Point: ${k.point}`, k.mentioned ? "mentioned" : "not found"]);
  return h(
    "section",
    { class: "panel", "aria-labelledby": "pr-result" },
    h("h2", { id: "pr-result" }, "Feedback"),
    h("ul", { class: "pr-tips", role: "list" }, m.tips.map((t) => h("li", {}, t))),
    h("dl", { class: "pr-metrics" }, rows.flatMap(([k, v]) => [h("dt", {}, k), h("dd", {}, v)])),
    ch.read_aloud?.missed_words?.length ? h("p", { class: "panel__meta" }, `Words we didn't catch: ${ch.read_aloud.missed_words.join(", ")}`) : null,
    ...(m.notes || []).map((n) => h("p", { class: "notice" }, n)),
    h("p", { class: "panel__meta" }, `Not assessed: ${m.not_assessed.join(", ")} (needs an approved AI model). We never judge accent or personality. Method ${m.version}.`),
  );
}
