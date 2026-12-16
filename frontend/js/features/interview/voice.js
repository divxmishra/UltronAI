// Voice for Interview Studio, entirely on the user's device (decision 0011).
//
// * Speech recognition runs only with `processLocally = true`. If the browser can't recognise
//   speech on-device, voice is unavailable and the interview stays in text mode. We never fall
//   back to a cloud recogniser, so audio never leaves the device.
// * We never record audio. The browser turns speech into text; the text lands in the answer
//   box, where the user can correct it before submitting. Only that text is sent.
// * Question read-aloud uses on-device voices only (`localService`). Captions are always shown.
// * The microphone starts only when the user presses a button, stops when the page is hidden,
//   and is never restarted automatically (also not after a reload).

const LANG = { en: "en-IN", hi: "hi-IN", hinglish: "en-IN" };
const FALLBACK_LANG = { "en-IN": "en-US" };

const Recognition = globalThis.SpeechRecognition || globalThis.webkitSpeechRecognition || null;

export function speechLang(code) {
  return LANG[code] || "en-IN";
}

/**
 * On-device recognition support for a language.
 * Returns { state: "available" | "downloadable" | "downloading" | "unavailable", lang, reason }.
 */
export async function recognitionSupport(code) {
  if (!Recognition || typeof Recognition.available !== "function" || !("processLocally" in Recognition.prototype)) {
    return { state: "unavailable", lang: null, reason: "This browser can't recognise speech on your device. Recent Chrome on a computer can." };
  }
  const first = speechLang(code);
  for (const lang of [first, FALLBACK_LANG[first]].filter(Boolean)) {
    try {
      const state = await Recognition.available({ langs: [lang], processLocally: true });
      if (state !== "unavailable") return { state, lang, reason: null };
    } catch {
      /* try the next language tag */
    }
  }
  return { state: "unavailable", lang: null, reason: "On-device speech recognition isn't available for this language in your browser." };
}

/** Download the on-device language pack. Must be called from a user gesture. */
export async function installLanguage(lang) {
  if (!Recognition || typeof Recognition.install !== "function") return false;
  try {
    return Boolean(await Recognition.install({ langs: [lang], processLocally: true }));
  } catch {
    return false;
  }
}

// ── microphone readiness ─────────────────────────────────────────────────────────────────

/**
 * Ask for the microphone (only after the user pressed the button) and show a live level for a
 * few seconds. Nothing is recorded. Resolves { ok, reason }.
 */
export async function micCheck(onLevel, seconds = 4) {
  if (!navigator.mediaDevices?.getUserMedia) return { ok: false, reason: "This browser can't use a microphone here." };
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true } });
  } catch (err) {
    const denied = err && (err.name === "NotAllowedError" || err.name === "SecurityError");
    return {
      ok: false,
      reason: denied
        ? "Microphone access was blocked. Allow it from the lock icon next to the address bar, then try again."
        : "No working microphone was found.",
    };
  }
  const Ctx = globalThis.AudioContext || globalThis.webkitAudioContext;
  let peak = 0;
  if (Ctx) {
    const ctx = new Ctx();
    const analyser = ctx.createAnalyser();
    analyser.fftSize = 512;
    ctx.createMediaStreamSource(stream).connect(analyser);
    const buf = new Uint8Array(analyser.fftSize);
    const end = performance.now() + seconds * 1000;
    await new Promise((resolve) => {
      const tick = () => {
        analyser.getByteTimeDomainData(buf);
        let sum = 0;
        for (const v of buf) sum += ((v - 128) / 128) ** 2;
        const level = Math.min(1, Math.sqrt(sum / buf.length) * 4);
        peak = Math.max(peak, level);
        onLevel(level);
        if (performance.now() < end) requestAnimationFrame(tick);
        else resolve();
      };
      tick();
    });
    ctx.close();
  }
  stream.getTracks().forEach((t) => t.stop());
  onLevel(0);
  if (Ctx && peak < 0.05) return { ok: false, reason: "We couldn't hear anything. Check the microphone isn't muted and speak while testing." };
  return { ok: true, reason: null };
}

// ── speech recognition (dictation into the answer box) ───────────────────────────────────

/**
 * Create a dictation controller. Callbacks:
 *   onText(finalText, interimText)  — text to show; final text is appended by the caller
 *   onState("listening" | "stopped" | "error", message?)
 * Returns { start(), stop(), averageConfidence(), listening }.
 */
export function dictation(lang, { onFinal, onInterim, onState }) {
  let rec = null;
  let listening = false;
  let wanted = false;
  const confidences = [];

  function make() {
    const r = new Recognition();
    r.processLocally = true; // on-device only; never sent to a server
    r.lang = lang;
    r.continuous = true;
    r.interimResults = true;
    r.maxAlternatives = 1;
    r.onresult = (e) => {
      let interim = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const res = e.results[i];
        const alt = res[0];
        if (res.isFinal) {
          if (typeof alt.confidence === "number" && alt.confidence > 0) confidences.push(alt.confidence);
          onFinal(alt.transcript.trim());
        } else interim += alt.transcript;
      }
      onInterim(interim.trim());
    };
    r.onerror = (e) => {
      const map = {
        "not-allowed": "Microphone access was blocked.",
        "service-not-allowed": "On-device recognition isn't allowed in this browser.",
        "language-not-supported": "This language isn't available on your device.",
        "audio-capture": "No working microphone was found.",
        network: "Recognition needed the network, so we stopped it. Your audio was not sent.",
      };
      if (e.error === "no-speech" || e.error === "aborted") return;
      wanted = false;
      onState("error", map[e.error] || "Speech recognition stopped.");
    };
    r.onend = () => {
      listening = false;
      // Long pauses end a recognition run; keep listening only while the user wants it.
      // Silence never submits the answer.
      if (wanted && document.visibilityState === "visible") {
        try {
          r.start();
          listening = true;
          return;
        } catch {
          /* fall through to stopped */
        }
      }
      onInterim("");
      onState("stopped");
    };
    return r;
  }

  return {
    get listening() {
      return listening;
    },
    start() {
      if (listening) return;
      wanted = true;
      rec = rec || make();
      try {
        rec.start();
        listening = true;
        onState("listening");
      } catch {
        onState("error", "Couldn't start listening. Try again.");
      }
    },
    stop() {
      wanted = false;
      if (rec && listening) rec.stop();
    },
    averageConfidence() {
      if (!confidences.length) return null;
      return Math.round((confidences.reduce((a, b) => a + b, 0) / confidences.length) * 100) / 100;
    },
    reset() {
      confidences.length = 0;
    },
  };
}

// ── question read-aloud (on-device voices only) ──────────────────────────────────────────

function localVoices(lang) {
  if (!globalThis.speechSynthesis) return [];
  const base = lang.split("-")[0];
  return speechSynthesis
    .getVoices()
    .filter((v) => v.localService && (v.lang === lang || v.lang.replace("_", "-").startsWith(`${base}-`)));
}

/** Resolves the on-device voices for a language (voices load asynchronously in Chrome). */
export function readAloudVoices(code) {
  const lang = speechLang(code);
  return new Promise((resolve) => {
    if (!globalThis.speechSynthesis) return resolve([]);
    const now = localVoices(lang);
    if (now.length) return resolve(now);
    const done = () => resolve(localVoices(lang));
    speechSynthesis.addEventListener("voiceschanged", done, { once: true });
    setTimeout(done, 1500);
  });
}

export function speak(text, voice, rate = 1, onEnd = () => {}) {
  if (!globalThis.speechSynthesis || !voice) return;
  speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text);
  u.voice = voice;
  u.lang = voice.lang;
  u.rate = rate;
  u.onend = onEnd;
  u.onerror = onEnd;
  speechSynthesis.speak(u);
}

export function stopSpeaking() {
  globalThis.speechSynthesis?.cancel();
}

export function speaking() {
  return Boolean(globalThis.speechSynthesis?.speaking);
}
