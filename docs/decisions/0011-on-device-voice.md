# 0011: On-device voice for Interview Studio

- **Date:** 2026-12-16
- **Status:** Accepted for development. Manual checks on real devices are still outstanding.
- **Relates to:** CLAUDE.md §9 (voice, consent, recovery), §12 (STT/TTS selection), §16, §19,
  §25 items 6, 7 and 11; decision 0005 (providers).

## Question

Phase 2 needs voice answers and spoken questions. Every cloud speech service needs an account,
a privacy review, and the user's approval before their audio is sent. None of that is in place
(0005 lists Groq Whisper only as a candidate). Is there a ₹0 option that sends no audio
anywhere?

## Options evaluated

| Option | Cost | Where audio goes | Verdict |
|---|---|---|---|
| Browser Web Speech API, default mode | Free | Chrome sends audio to a Google server | Rejected: an unreviewed external provider |
| Browser Web Speech API with `processLocally = true` | Free | Stays on the device; the browser refuses rather than falling back to the cloud | **Chosen** |
| Groq Whisper (cloud) | Free tier | US servers | Candidate only (0005); needs the user's approval, ZDR, and a Hindi benchmark |
| faster-whisper on our server | Free, but heavy CPU/RAM | Our own server | Deferred: no published Hindi benchmark, and the 8 GB dev laptop and 2-OCPU target would struggle with real-time use |
| `speechSynthesis` with `localService` voices | Free | Nothing leaves the device | **Chosen** for reading questions aloud |

## Evidence (read 2026-12-16)

- MDN, `SpeechRecognition.processLocally`: when true, recognition must happen on the device
  and is not sent to a remote service.
  https://developer.mozilla.org/docs/Web/API/SpeechRecognition/processLocally
- MDN, `SpeechRecognition.available()`: reports whether recognition is available for given
  languages and mode.
  https://developer.mozilla.org/docs/Web/API/SpeechRecognition/available_static
- MDN, `SpeechRecognition.install()`: asks the browser to download a language pack for
  on-device use.
  https://developer.mozilla.org/docs/Web/API/SpeechRecognition/install_static
- MDN, Using the Web Speech API (synthesis and `SpeechSynthesisVoice.localService`).
  https://developer.mozilla.org/docs/Web/API/Web_Speech_API/Using_the_Web_Speech_API
- Browser support data (Chrome desktop 139+; not yet in Firefox, Safari or Android Chrome):
  https://caniuse.com/mdn-api_speechrecognition_processlocally,
  https://caniuse.com/mdn-api_speechrecognition_available_static,
  https://caniuse.com/mdn-api_speechrecognition_install_static_options_parameter_options_processlocally_parameter
- Chromium blink-dev discussion of on-device Web Speech recognition:
  https://groups.google.com/a/chromium.org/g/blink-dev/c/P8P-x7AnC6I,
  https://groups.google.com/a/chromium.org/g/blink-dev/c/VNOok2dbmHM,
  https://groups.google.com/a/chromium.org/g/blink-dev/c/kR1Q5pcrk1Y

## Decision

- **Recognition.** `frontend/js/features/interview/voice.js` uses voice only when the browser
  exposes `SpeechRecognition.available()` and `processLocally`, and reports on-device
  availability for the interview language: `hi-IN` for Hindi, and `en-IN` for English and
  Hinglish, with `en-US` tried if `en-IN` isn't available. Every recognition
  object is created with `processLocally = true`. There is **no** cloud fallback. If on-device
  recognition isn't available, the interview stays in text mode and says why. If a language
  pack is only downloadable, the user can click to install it.
- **Read-aloud.** Only voices with `localService = true` are offered. Playback stops as soon as
  the user starts answering by voice (interruptible). The question text is always shown.
- **Consent.** The browser's microphone prompt appears only after the user clicks
  "Check microphone" or "Speak". The panel states that audio is never sent or saved. The mic
  check uses `getUserMedia` plus a level meter and stops all tracks afterwards.
- **What the server receives.** Only the answer text the user reviewed and may have edited,
  plus `input_mode` (`text`/`voice`) and the average recognition confidence (0–1). No audio.
- **Assessment.** Confidence is recorded for transparency. It never lowers a score. Below 0.6,
  the report adds a note that recognition was unsure and that the submitted text was assessed.
- **Recovery and lifecycle.** The microphone stops on every server state change, on pause, on
  submit and when the tab is hidden. It never restarts by itself, including after a reload.
- **Registry.** Recorded as `browser-on-device-speech` (APPROVED, `runs_in_browser=True`). The
  server never routes a call to it: `why_not_usable` refuses browser-only entries.

## Limitations

- Works on recent desktop Chrome only. Edge, Firefox, Safari and Android Chrome currently fall
  back to text. Android users therefore get text-only interviews for now.
- Hindi and Hinglish recognition is not yet benchmarked. Language-pack availability for `hi-IN`
  depends on the browser.
- The accuracy of the browser engine is outside our control. Users can always edit the
  transcript before submitting.
- Automated tests use a scripted stand-in for the recogniser and Chromium's fake microphone.
  They prove our behaviour, not recognition quality. Manual checks on real devices are pending.

## Revisit when

- Edge, Android Chrome or Firefox ship on-device recognition.
- A cloud or self-hosted STT passes review with the user's approval. It would then be an
  explicit option with its own disclosure, never a silent fallback.
- A Hindi/Hinglish benchmark is run.
