// Resume workspace: upload → processing status → review suggestions; versions; delete.
import { api } from "../../core/api.js";
import { announce } from "../../core/a11y.js";
import { h } from "../../core/dom.js";
import { alertBox, showError } from "../../core/form.js";
import { fmtDate, load, pageHeader, pill } from "../../core/ui.js";

const STATUS = {
  uploaded: ["Queued", ""],
  processing: ["Reading…", ""],
  review: ["Ready to review", "accent"],
  done: ["Reviewed", ""],
  failed: ["Couldn't read", "danger"],
};
const POLL_MS = 2000;
const POLL_LIMIT = 45; // ~90 s, then stop and say so (no endless polling)

function uploadPanel(onUploaded, resumeId = null) {
  const alert = alertBox();
  const fileInput = h("input", { type: "file", id: "resume-file", name: "file", class: "input input--file", accept: ".pdf,.docx,.pptx,.txt,.md,application/pdf", required: true, "aria-describedby": "resume-hint" });
  const titleInput = resumeId ? null : h("input", { type: "text", id: "resume-title", name: "title", class: "input", maxlength: "120", placeholder: "e.g. Data analyst resume" });
  const submit = h("button", { type: "submit", class: "btn btn--primary btn--sm" }, resumeId ? "Upload new version" : "Upload");
  const form = h(
    "form",
    { class: "fact-form", novalidate: true },
    alert,
    h(
      "div",
      { class: "field" },
      h("label", { for: "resume-file", class: "field__label" }, "Resume file"),
      h("p", { id: "resume-hint", class: "field__hint" }, "PDF, DOCX, PPTX, TXT or Markdown, up to 5 MB. Scanned images can't be read yet."),
      fileInput,
    ),
    titleInput
      ? h("div", { class: "field" }, h("label", { for: "resume-title", class: "field__label" }, "Name ", h("span", { class: "field__opt" }, "(optional)")), titleInput)
      : null,
    h("div", { class: "fact-form__actions" }, submit),
  );
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    alert.hide();
    const file = fileInput.files?.[0];
    if (!file) {
      alert.show("Choose a file first.");
      fileInput.focus();
      return;
    }
    if (file.size > 5 * 1024 * 1024) {
      alert.show("That file is over 5 MB.");
      return;
    }
    const data = new FormData();
    data.append("file", file);
    if (titleInput?.value.trim()) data.append("title", titleInput.value.trim());
    if (resumeId) data.append("resume_id", resumeId);
    submit.disabled = true;
    submit.textContent = "Uploading…";
    try {
      const v = await api.upload("/resumes", data);
      fileInput.value = "";
      announce("Uploaded. Reading your resume…");
      onUploaded(v);
    } catch (err) {
      showError(err, { alert });
    } finally {
      submit.disabled = false;
      submit.textContent = resumeId ? "Upload new version" : "Upload";
    }
  });
  return form;
}

function versionRow(v, refresh) {
  const [label, kind] = STATUS[v.status] || [v.status, ""];
  const alert = alertBox();
  return h(
    "li",
    { class: "facts__item" },
    h(
      "div",
      { class: "facts__body" },
      h("p", { class: "facts__title" }, `Version ${v.version}`, pill(label, kind)),
      h("p", { class: "facts__meta" }, `${v.filename} · ${Math.max(1, Math.round(v.size_bytes / 1024))} KB · ${fmtDate(v.created_at)}`),
      v.status === "failed" ? h("p", { class: "facts__warn" }, v.error_message || "We couldn't read this file.") : null,
      v.status === "review" ? h("p", { class: "facts__meta" }, `${v.proposals_created} suggestion(s) from basic text matching — check each one.`) : null,
      v.status === "done" && !v.proposals_created ? h("p", { class: "facts__meta" }, "Nothing new found. Add details manually on your profile.") : null,
      alert,
    ),
    h(
      "div",
      { class: "facts__actions" },
      v.status === "review" ? h("a", { class: "btn btn--primary btn--sm", href: "#/profile" }, "Review") : null,
      v.status === "failed"
        ? h("button", { type: "button", class: "btn btn--secondary btn--sm", onclick: () => api.post(`/resumes/versions/${v.id}/retry`).then(refresh).catch((e) => showError(e, { alert })) }, "Retry")
        : null,
      h("a", { class: "btn btn--ghost btn--sm", href: `/api/v1/resumes/versions/${v.id}/file`, download: v.filename, "aria-label": `Download version ${v.version}` }, "Download"),
    ),
  );
}

function resumeCard(item, refresh) {
  const alert = alertBox();
  const addVersion = h("div");
  return h(
    "section",
    { class: "panel", "aria-label": item.title },
    h(
      "div",
      { class: "panel__head" },
      h("h2", {}, item.title),
      h(
        "div",
        { class: "facts__actions" },
        h("button", { type: "button", class: "btn btn--ghost btn--sm", onclick: () => addVersion.replaceChildren(uploadPanel(refresh, item.id)) }, "New version"),
        h(
          "button",
          {
            type: "button",
            class: "btn btn--ghost btn--sm",
            "aria-label": `Delete ${item.title}`,
            onclick: async () => {
              const ok = window.confirm(
                "Delete this resume and all its versions?\n\nThis removes the files, their text, pending suggestions, and details that came only from this resume. Details you added or edited yourself stay.",
              );
              if (!ok) return;
              try {
                const r = await api.del(`/resumes/${item.id}`);
                announce(`Resume deleted. ${r.facts_removed} detail(s) removed, ${r.facts_kept} kept.`);
                refresh();
              } catch (err) {
                showError(err, { alert });
              }
            },
          },
          "Delete",
        ),
      ),
    ),
    alert,
    addVersion,
    h("ul", { class: "facts", role: "list" }, item.versions.map((v) => versionRow(v, refresh))),
  );
}

export function resumeView() {
  const listSlot = h("div", { class: "stack" });
  let polls = 0;
  let timer = null;

  function render(items) {
    clearTimeout(timer);
    const busy = items.some((r) => r.versions.some((v) => v.status === "uploaded" || v.status === "processing"));
    if (busy && polls < POLL_LIMIT && document.body.contains(listSlot)) {
      polls += 1;
      timer = setTimeout(refresh, POLL_MS);
    }
    const note = busy && polls >= POLL_LIMIT ? h("p", { class: "facts__warn" }, "Still processing. This page will show the result when you come back.") : null;
    if (!items.length) return h("div", { class: "stack" }, note, h("p", { class: "panel__meta" }, "No resumes yet."));
    return h("div", { class: "stack" }, note, items.map((r) => resumeCard(r, refresh)));
  }

  function refresh() {
    return load(listSlot, async () => (await api.get("/resumes")).map((r) => r), render);
  }

  const onUploaded = () => {
    polls = 0;
    refresh();
  };
  refresh();
  return h(
    "div",
    { class: "page page--narrow" },
    pageHeader("Resumes", "Upload a resume and review what we find. Nothing is saved to your profile until you accept it."),
    h("section", { class: "panel", "aria-labelledby": "h-upload" }, h("h2", { id: "h-upload" }, "Upload a resume"), uploadPanel(onUploaded)),
    h(
      "p",
      { class: "notice" },
      "Reading uses basic text matching, not AI, until an AI provider passes our privacy review. Expect to fix some details.",
    ),
    listSlot,
  );
}
