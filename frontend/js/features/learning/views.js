// Learning Hub: private document library, ingestion status, and grounded search that
// returns cited passages from the documents the user selects. AI summaries and quizzes live
// in study.js and are only offered when an approved AI provider exists.
import { announce } from "../../core/a11y.js";
import { api } from "../../core/api.js";
import { h } from "../../core/dom.js";
import { alertBox, showError } from "../../core/form.js";
import { studyPanel } from "./study.js";
import { emptyState, firstUseTip, fmtDate, load, loading, pageHeader, pill } from "../../core/ui.js";

const MAX_MB = 20;
const STATUS = {
  uploaded: ["Queued", ""],
  processing: ["Indexing…", ""],
  ready: ["Ready", "accent"],
  failed: ["Failed", "danger"],
};
const POLL_MS = 2000;
const POLL_LIMIT = 60;
const MARK_START = "⟦";
const MARK_END = "⟧";

/** Render a snippet with ⟦…⟧ markers as <mark> without using innerHTML. */
function highlighted(snippet) {
  const out = [];
  let rest = snippet;
  while (rest) {
    const a = rest.indexOf(MARK_START);
    if (a < 0) {
      out.push(rest);
      break;
    }
    const b = rest.indexOf(MARK_END, a);
    if (b < 0) {
      out.push(rest.replaceAll(MARK_START, ""));
      break;
    }
    out.push(rest.slice(0, a), h("mark", {}, rest.slice(a + 1, b)));
    rest = rest.slice(b + 1);
  }
  return out;
}

function uploadForm(onDone) {
  const alert = alertBox();
  const file = h("input", { type: "file", id: "doc-file", class: "input input--file", accept: ".pdf,.docx,.pptx,.txt,.md", "aria-describedby": "doc-hint" });
  const submit = h("button", { type: "submit", class: "btn btn--primary btn--sm" }, "Upload");
  const form = h(
    "form",
    { class: "fact-form", novalidate: true },
    alert,
    h(
      "div",
      { class: "field" },
      h("label", { for: "doc-file", class: "field__label" }, "Add a document"),
      h("p", { id: "doc-hint", class: "field__hint" }, `PDF, DOCX, PPTX, TXT or Markdown, up to ${MAX_MB} MB. Scanned images can't be read yet.`),
      file,
    ),
    h("div", { class: "fact-form__actions" }, submit),
  );
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    alert.hide();
    const f = file.files?.[0];
    if (!f) {
      alert.show("Choose a file first.");
      file.focus();
      return;
    }
    if (f.size > MAX_MB * 1024 * 1024) {
      alert.show(`That file is over ${MAX_MB} MB.`);
      return;
    }
    const data = new FormData();
    data.append("file", f);
    submit.disabled = true;
    submit.textContent = "Uploading…";
    try {
      await api.upload("/learning/documents", data);
      file.value = "";
      announce("Uploaded. Indexing your document…");
      onDone();
    } catch (err) {
      showError(err, { alert });
    } finally {
      submit.disabled = false;
      submit.textContent = "Upload";
    }
  });
  return form;
}

function passageViewer(p) {
  const slot = h("div", { class: "lh-context" });
  const d = h("details", { class: "disclosure" }, h("summary", {}, `Open in ${p.document_title} (${p.location})`), slot);
  d.addEventListener("toggle", () => {
    if (!d.open || slot.childElementCount) return;
    load(slot, () => api.get(`/learning/documents/${p.document_id}/passages/${p.ordinal}?context=1`), (ctx) =>
      h(
        "div",
        {},
        ctx.chunks.map((c) =>
          h(
            "blockquote",
            { class: `lh-chunk${c.cited ? " lh-chunk--cited" : ""}` },
            h("p", { class: "panel__meta" }, c.location, c.section ? ` · ${c.section}` : "", c.cited ? " · cited passage" : ""),
            h("p", { class: "lh-chunk__text" }, c.text),
          ),
        ),
      ),
    );
  });
  return d;
}

function results(r) {
  if (r.abstained) {
    return h("div", { class: "notice", role: "status" }, h("strong", {}, "No grounded answer. "), r.reason);
  }
  return h(
    "div",
    { class: "stack" },
    r.multiple_sources ? h("p", { class: "notice" }, r.sources_note) : null,
    h(
      "ol",
      { class: "lh-results" },
      r.passages.map((p) =>
        h(
          "li",
          { class: "lh-result" },
          h("p", { class: "lh-result__cite" }, h("strong", {}, p.document_title), ` · ${p.location}`, p.section ? ` · ${p.section}` : ""),
          p.suspicious ? h("p", { class: "facts__warn" }, "This passage contains text that looks like instructions to an AI. It is shown as document content only.") : null,
          h("p", { class: "lh-result__text" }, highlighted(p.snippet)),
          passageViewer(p),
        ),
      ),
    ),
  );
}

function searchPanel(ready, state) {
  const alert = alertBox();
  const out = h("div", { "aria-live": "polite" });
  if (state.result) out.append(results(state.result));
  const boxes = ready.map((d) => {
    const box = h("input", { type: "checkbox", class: "chips__box", value: d.id, name: "doc" });
    box.checked = state.selected.has(d.id);
    box.addEventListener("change", () => (box.checked ? state.selected.add(d.id) : state.selected.delete(d.id)));
    return { box, node: h("label", { class: "chips__chip" }, box, h("span", {}, d.title)) };
  });
  if (boxes.length === 1 && !state.selected.size) {
    boxes[0].box.checked = true;
    state.selected.add(boxes[0].box.value);
  }
  const q = h("input", { id: "lh-q", class: "input", maxlength: 500, autocomplete: "off", placeholder: "e.g. What is a subnet mask?" });
  q.value = state.q;
  q.addEventListener("input", () => (state.q = q.value));
  const submit = h("button", { type: "submit", class: "btn btn--primary btn--sm" }, "Search");
  const form = h(
    "form",
    { class: "form", novalidate: true },
    alert,
    h("fieldset", { class: "chips" }, h("legend", { class: "field__label" }, "Search in"), h("div", { class: "chips__row" }, boxes.map((b) => b.node))),
    h("div", { class: "field" }, h("label", { class: "field__label", for: "lh-q" }, "Your question"), q),
    h("div", { class: "fact-form__actions" }, submit),
  );
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    alert.hide();
    const ids = boxes.filter((b) => b.box.checked).map((b) => b.box.value);
    if (!ids.length) return alert.show("Select at least one document.");
    if (!q.value.trim()) {
      q.focus();
      return alert.show("Type a question.");
    }
    submit.disabled = true;
    out.replaceChildren(loading("Searching…"));
    try {
      const r = await api.post("/learning/search", { question: q.value.trim(), document_ids: ids });
      state.result = r;
      out.replaceChildren(results(r));
      announce(r.abstained ? "No grounded answer found." : `${r.passages.length} passage(s) found.`);
    } catch (err) {
      out.replaceChildren();
      showError(err, { alert });
    } finally {
      submit.disabled = false;
    }
  });
  return h("div", { class: "stack" }, form, out);
}

function docRow(d, refresh) {
  const [label, kind] = STATUS[d.status] || [d.status, ""];
  const alert = alertBox();
  return h(
    "li",
    { class: "facts__item" },
    h(
      "div",
      { class: "facts__body" },
      h("p", { class: "facts__title" }, d.title, " ", pill(label, kind)),
      h("p", { class: "facts__meta" }, `${d.filename} · ${Math.max(1, Math.round(d.size_bytes / 1024))} KB · ${fmtDate(d.created_at)}${d.status === "ready" ? ` · ${d.chunk_count} passages` : ""}`),
      d.status === "failed" ? h("p", { class: "facts__warn" }, d.error_message || "We couldn't read this file.") : null,
      d.flagged_chunks ? h("p", { class: "facts__warn" }, `${d.flagged_chunks} passage(s) look like instructions to an AI. They're treated as plain text.`) : null,
      alert,
    ),
    h(
      "div",
      { class: "facts__actions" },
      d.status === "failed"
        ? h("button", { type: "button", class: "btn btn--secondary btn--sm", onclick: () => api.post(`/learning/documents/${d.id}/retry`).then(refresh).catch((e) => showError(e, { alert })) }, "Retry")
        : null,
      h("a", { class: "btn btn--ghost btn--sm", href: `/api/v1/learning/documents/${d.id}/file`, download: d.filename, "aria-label": `Download ${d.title}` }, "Download"),
      h(
        "button",
        {
          type: "button",
          class: "btn btn--ghost btn--sm",
          "aria-label": `Delete ${d.title}`,
          onclick: async () => {
            if (!window.confirm(`Delete "${d.title}"? The file, its indexed passages and its links in your search history are removed.`)) return;
            try {
              await api.del(`/learning/documents/${d.id}`);
              announce("Document deleted.");
              refresh();
            } catch (err) {
              showError(err, { alert });
            }
          },
        },
        "Delete",
      ),
    ),
  );
}

function historyPanel(items, refresh) {
  if (!items.length) return h("p", { class: "panel__meta" }, "Your searches appear here.");
  return h(
    "div",
    { class: "stack" },
    h(
      "ul",
      { class: "iv-history", role: "list" },
      items.slice(0, 20).map((x) =>
        h(
          "li",
          { class: "iv-history__item" },
          h("div", {}, h("p", { class: "iv-history__title" }, x.question), h("p", { class: "panel__meta" }, `${fmtDate(x.created_at)} · ${x.documents.join(", ") || "deleted documents"} · ${x.abstained ? "no grounded answer" : `${x.results} passage(s)`}`)),
        ),
      ),
    ),
    h(
      "button",
      {
        type: "button",
        class: "btn btn--ghost btn--sm",
        onclick: async () => {
          if (!window.confirm("Clear your search history?")) return;
          await api.del("/learning/history");
          refresh();
        },
      },
      "Clear history",
    ),
  );
}

export function learningView() {
  const slot = h("div");
  // Survives re-renders so polling never wipes what the user typed or selected.
  const state = { q: "", selected: new Set(), result: null };
  const study = studyPanel(passageViewer);
  let polls = 0;
  let timer = null;
  const fetchAll = () => Promise.all([api.get("/learning/documents"), api.get("/learning/history")]);
  const schedule = (docs) => {
    const busy = docs.some((d) => d.status === "uploaded" || d.status === "processing");
    if (busy && polls < POLL_LIMIT) {
      polls++;
      timer = setTimeout(quiet, POLL_MS);
    } else if (!busy) polls = 0;
  };
  async function quiet() {
    if (!slot.isConnected) return;
    try {
      const data = await fetchAll();
      // Keep focus and caret if the user is typing in the question box.
      const active = document.activeElement?.id;
      slot.replaceChildren(render(data));
      if (active) document.getElementById(active)?.focus();
    } catch {
      polls = POLL_LIMIT; // stop polling quietly; the list stays as it was
    }
  }
  const refresh = () => {
    clearTimeout(timer);
    polls = 0;
    load(slot, fetchAll, render);
  };
  function render([docs, hist]) {
      schedule(docs);
      const busy = docs.some((d) => d.status === "uploaded" || d.status === "processing");
      const ids = new Set(docs.map((d) => d.id));
      for (const id of [...state.selected]) if (!ids.has(id)) state.selected.delete(id);
      const ready = docs.filter((d) => d.status === "ready");
      study.setDocs(ready);
      return h(
        "div",
        { class: "stack" },
        h("p", { class: "notice" }, pill("Grounded"), " Answers come only from the documents you select, shown as the exact passages with their location."),
        h(
          "section",
          { class: "panel", "aria-labelledby": "lh-ask" },
          h("h2", { id: "lh-ask" }, "Ask your documents"),
          ready.length ? searchPanel(ready, state) : h("p", { class: "panel__meta" }, "Upload a document to start. Search works once it shows Ready."),
        ),
        study.root,
        h(
          "section",
          { class: "panel", "aria-labelledby": "lh-lib" },
          h("h2", { id: "lh-lib" }, "Your library"),
          uploadForm(refresh),
          docs.length
            ? h("ul", { class: "facts", role: "list" }, docs.map((d) => docRow(d, refresh)))
            : emptyState({ iconName: "book", title: "No documents yet", body: "Your documents are private to you." }),
          busy && polls >= POLL_LIMIT ? h("p", { class: "panel__meta" }, "Still indexing. Reload the page to check again.") : null,
        ),
        h("section", { class: "panel", "aria-labelledby": "lh-hist" }, h("h2", { id: "lh-hist" }, "Search history"), historyPanel(hist, refresh)),
      );
  }
  refresh();
  const tip = firstUseTip("learning", "How the Learning Hub works", [
    "Upload PDF, DOCX, TXT, PPTX or Markdown (up to 20 MB). Files stay private to you.",
    "Tick the documents to search for each question.",
    "Answers are passages from those documents, with a link to the exact place. If they don't cover it, we say so.",
  ]);
  return h("div", { class: "page" }, pageHeader("Learning Hub", "Search your own notes and documents, with citations."), tip, slot);
}
