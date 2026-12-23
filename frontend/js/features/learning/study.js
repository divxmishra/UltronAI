// Learning Hub study tools: AI summaries and quizzes from the documents the user selects,
// quiz history and weak topics. Every point and question cites a passage; scoring is done by
// the server. Without an approved AI provider this shows a short "not available yet" note.
//
// The panel is created once and kept across library refreshes (setDocs only redraws the
// document choices), so polling never wipes a quiz in progress.
import { announce } from "../../core/a11y.js";
import { api } from "../../core/api.js";
import { h } from "../../core/dom.js";
import { alertBox, showError } from "../../core/form.js";
import { fmtDate, loading, pill } from "../../core/ui.js";

function select(id, label, options, value) {
  const el = h("select", { id, class: "input" }, options.map(([v, t]) => h("option", { value: v }, t)));
  el.value = value;
  return { el, field: h("div", { class: "field" }, h("label", { class: "field__label", for: id }, label), el) };
}

function cites(list, viewer) {
  return h("div", { class: "lh-cites" }, list.map((c) => viewer({ ...c })));
}

function summaryOut(r, viewer) {
  if (r.abstained) return h("div", { class: "notice", role: "status" }, h("strong", {}, "No summary. "), r.reason);
  return h(
    "div",
    { class: "stack" },
    h("p", { class: "panel__meta" }, r.note),
    h(
      "ul",
      { class: "lh-results", role: "list" },
      r.points.map((p) => h("li", { class: "lh-result" }, h("p", { class: "lh-result__text" }, p.text), cites(p.citations, viewer))),
    ),
  );
}

function scoreLine(a) {
  const skipped = a.skipped ? ` · ${a.skipped} skipped` : "";
  return `${a.correct} of ${a.total} correct${skipped}`;
}

function quizRunner(quiz, viewer, onDone) {
  const alert = alertBox();
  const groups = quiz.questions.map((q) => {
    const name = `q-${quiz.id}-${q.index}`;
    const radios = q.options.map((o, i) => {
      const r = h("input", { type: "radio", name, value: String(i), class: "check__box" });
      return { r, node: h("label", { class: "check__label" }, r, h("span", {}, o)) };
    });
    const fs = h("fieldset", { class: "lh-q" }, h("legend", { class: "field__label" }, `${q.index + 1}. ${q.question}`), radios.map((x) => x.node));
    return { q, radios, fs, slot: h("div", { "aria-live": "polite" }) };
  });
  const submit = h("button", { type: "submit", class: "btn btn--primary btn--sm" }, "Submit answers");
  const form = h(
    "form",
    { class: "stack", novalidate: true, "aria-label": "Quiz" },
    alert,
    h("p", { class: "panel__meta" }, `${quiz.documents.join(", ")} · ${quiz.difficulty} · you can leave a question blank.`),
    groups.map((g) => h("div", {}, g.fs, g.slot)),
    h("div", { class: "fact-form__actions" }, submit),
  );
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    alert.hide();
    const answers = groups.map((g) => {
      const hit = g.radios.find((x) => x.r.checked);
      return hit ? Number(hit.r.value) : null;
    });
    submit.disabled = true;
    try {
      const res = await api.post(`/learning/quizzes/${quiz.id}/attempts`, { answers });
      res.quiz.questions.forEach((q, i) => {
        const g = groups[i];
        const r = res.results[i];
        g.radios.forEach((x) => (x.r.disabled = true));
        const verdict = r.skipped ? pill("Skipped") : r.correct ? pill("Correct", "accent") : pill("Not quite", "danger");
        g.slot.replaceChildren(
          h(
            "div",
            { class: "lh-answer" },
            h("p", {}, verdict, " Answer: ", h("strong", {}, q.options[q.answer])),
            q.explanation ? h("p", { class: "panel__meta" }, q.explanation) : null,
            cites([q.citation], viewer),
          ),
        );
      });
      submit.remove();
      form.append(h("p", { class: "notice", role: "status" }, h("strong", {}, scoreLine(res.attempt)), ". ", res.note));
      announce(`Quiz scored: ${scoreLine(res.attempt)}.`);
      onDone();
    } catch (err) {
      submit.disabled = false;
      showError(err, { alert });
    }
  });
  return form;
}

export function studyPanel(viewer) {
  const state = { selected: new Set(), docs: [] };
  const alert = alertBox();
  const choices = h("div", { class: "chips__row" });
  const out = h("div", { "aria-live": "polite" });
  const historySlot = h("div");
  const body = h("div", { class: "stack" }, loading("Checking AI availability…"));
  const root = h("section", { class: "panel", "aria-labelledby": "lh-study" }, h("h2", { id: "lh-study" }, "Summaries and quizzes"), body);

  const mode = select("lh-mode", "Make", [["summary", "Summary"], ["quiz", "Quiz"]], "summary");
  const length = select("lh-len", "Length", [["concise", "Concise"], ["detailed", "Detailed"]], "concise");
  const count = select("lh-count", "Questions", [3, 5, 7, 10].map((n) => [String(n), String(n)]), "5");
  const diff = select("lh-diff", "Difficulty", [["easy", "Easy"], ["medium", "Medium"], ["hard", "Hard"]], "medium");
  const type = select("lh-type", "Question type", [["multiple_choice", "Multiple choice"], ["true_false", "True or false"]], "multiple_choice");
  const quizFields = h("div", { class: "lh-opts" }, count.field, diff.field, type.field);
  const go = h("button", { type: "submit", class: "btn btn--primary btn--sm" }, "Summarise");
  const sync = () => {
    const quiz = mode.el.value === "quiz";
    quizFields.hidden = !quiz;
    length.field.hidden = quiz;
    go.textContent = quiz ? "Create quiz" : "Summarise";
  };
  mode.el.addEventListener("change", sync);
  sync();

  const form = h(
    "form",
    { class: "form", novalidate: true },
    alert,
    h("fieldset", { class: "chips" }, h("legend", { class: "field__label" }, "From"), choices),
    h("div", { class: "lh-opts" }, mode.field, length.field),
    quizFields,
    h("div", { class: "fact-form__actions" }, go),
  );
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    alert.hide();
    const ids = [...state.selected];
    if (!ids.length) return alert.show("Select at least one document.");
    go.disabled = true;
    const quiz = mode.el.value === "quiz";
    out.replaceChildren(loading(quiz ? "Writing questions…" : "Summarising…"));
    try {
      if (quiz) {
        const q = await api.post("/learning/quizzes", {
          document_ids: ids,
          count: Number(count.el.value),
          difficulty: diff.el.value,
          question_type: type.el.value,
        });
        out.replaceChildren(quizRunner(q, viewer, refreshHistory));
        announce(`Quiz ready: ${q.questions.length} question(s).`);
        refreshHistory();
      } else {
        const r = await api.post("/learning/summaries", { document_ids: ids, length: length.el.value });
        out.replaceChildren(summaryOut(r, viewer));
        announce(r.abstained ? "No summary could be grounded in your documents." : "Summary ready.");
      }
    } catch (err) {
      out.replaceChildren();
      showError(err, { alert });
    } finally {
      go.disabled = false;
    }
  });

  function drawChoices() {
    const ids = new Set(state.docs.map((d) => d.id));
    for (const id of [...state.selected]) if (!ids.has(id)) state.selected.delete(id);
    if (state.docs.length === 1) state.selected.add(state.docs[0].id);
    choices.replaceChildren(
      ...state.docs.map((d) => {
        const box = h("input", { type: "checkbox", class: "chips__box", value: d.id });
        box.checked = state.selected.has(d.id);
        box.addEventListener("change", () => (box.checked ? state.selected.add(d.id) : state.selected.delete(d.id)));
        return h("label", { class: "chips__chip" }, box, h("span", {}, d.title));
      }),
    );
  }

  async function refreshHistory() {
    try {
      const [quizzes, weak] = await Promise.all([api.get("/learning/quizzes"), api.get("/learning/weak-topics")]);
      historySlot.replaceChildren(history(quizzes, weak));
    } catch {
      historySlot.replaceChildren(h("p", { class: "panel__meta" }, "Quiz history couldn't load. Reload to try again."));
    }
  }

  function history(quizzes, weak) {
    const parts = [];
    if (weak.topics.length) {
      parts.push(
        h("h3", {}, "Topics to review"),
        h("ul", { class: "iv-history", role: "list" }, weak.topics.map((t) => h("li", { class: "iv-history__item" }, h("p", { class: "iv-history__title" }, t.topic), h("p", { class: "panel__meta" }, `${Math.round(t.accuracy * 100)}% correct over ${t.answered} answered question(s)`)))),
        h("p", { class: "panel__meta" }, weak.rule),
      );
    }
    parts.push(h("h3", {}, "Your quizzes"));
    if (!quizzes.length) {
      parts.push(h("p", { class: "panel__meta" }, "Quizzes you create appear here."));
      return h("div", { class: "stack" }, parts);
    }
    parts.push(
      h(
        "ul",
        { class: "iv-history", role: "list" },
        quizzes.map((q) => {
          const last = q.attempts[0];
          const rowAlert = alertBox();
          return h(
            "li",
            { class: "iv-history__item" },
            h(
              "div",
              {},
              h("p", { class: "iv-history__title" }, `${q.documents.join(", ")} · ${q.question_count} question(s)`),
              h("p", { class: "panel__meta" }, `${fmtDate(q.created_at)} · ${q.difficulty} · ${last ? `last: ${scoreLine(last)}` : "not taken yet"}`),
              rowAlert,
            ),
            h(
              "div",
              { class: "facts__actions" },
              h(
                "button",
                {
                  type: "button",
                  class: "btn btn--secondary btn--sm",
                  "aria-label": `Take quiz from ${fmtDate(q.created_at)}`,
                  onclick: async () => {
                    try {
                      const full = await api.get(`/learning/quizzes/${q.id}`);
                      out.replaceChildren(quizRunner(full, viewer, refreshHistory));
                      out.querySelector("legend")?.scrollIntoView({ block: "center" });
                    } catch (err) {
                      showError(err, { alert: rowAlert });
                    }
                  },
                },
                last ? "Retake" : "Take",
              ),
              h(
                "button",
                {
                  type: "button",
                  class: "btn btn--ghost btn--sm",
                  "aria-label": `Delete quiz from ${fmtDate(q.created_at)}`,
                  onclick: async () => {
                    if (!window.confirm("Delete this quiz and its scores?")) return;
                    try {
                      await api.del(`/learning/quizzes/${q.id}`);
                      announce("Quiz deleted.");
                      refreshHistory();
                    } catch (err) {
                      showError(err, { alert: rowAlert });
                    }
                  },
                },
                "Delete",
              ),
            ),
          );
        }),
      ),
    );
    return h("div", { class: "stack" }, parts);
  }

  let ai = null;
  function draw() {
    if (!ai) return;
    if (!ai.available) {
      body.replaceChildren(h("p", { class: "panel__meta" }, pill("Not available yet"), " ", ai.note), historySlot);
    } else if (!state.docs.length) {
      body.replaceChildren(h("p", { class: "panel__meta" }, "Upload a document first. Summaries and quizzes use the documents you select."), historySlot);
    } else {
      body.replaceChildren(
        h("p", { class: "panel__meta" }, "Written by AI only from passages in the documents you select. Each point and question links to its source."),
        h("p", { class: "notice" }, pill("AI provider"), " ", ai.disclosure),
        form,
        out,
        historySlot,
      );
    }
  }

  api
    .get("/learning/ai")
    .then((r) => {
      ai = r;
      draw();
      refreshHistory();
    })
    .catch(() => body.replaceChildren(h("p", { class: "panel__meta" }, "Couldn't check whether AI study tools are available. Reload to try again.")));

  return {
    root,
    setDocs(ready) {
      const before = state.docs.map((d) => d.id).join();
      state.docs = ready;
      drawChoices();
      if (before === "" || before !== ready.map((d) => d.id).join() || !body.contains(form)) draw();
    },
  };
}
