# 0010: Learning Hub passage mode

- **Date:** 2026-12-16
- **Status:** Accepted for development.
- **Relates to:** CLAUDE.md §10, §16, §21; decision 0005 (providers).

## Question

The Learning Hub must answer only from the documents the user selects, cite its sources, and
abstain when the evidence is missing. No LLM or embedding provider has been approved yet, and
sending a user's private documents to a new provider needs the user's approval. What can ship
honestly?

## Decision

- **Retrieval.** Postgres full-text search: a generated `tsvector` column (`english`
  configuration) with a GIN index on `document_chunks`. No new service and no cost. It runs in
  the same database, so backup and deletion are simpler.
- **Answer format.** The answer is the matching source passages themselves, with highlighted
  terms, the document title, page or section, and a link to open the passage in context. The
  system generates no text, so nothing can come from model knowledge.
- **Abstention.** The question is turned into lexemes, and candidate chunks are matched with an
  OR query. A chunk must contain at least half the question's terms, or all of them when the
  question has one or two terms. When no chunk qualifies, the answer is an explicit abstention
  with a reason.
- **Selected documents only.** Every query filters on the owner and on the selected document
  ids. Documents that aren't ready are refused (`409`), not silently skipped.
- **Conflicts.** When passages come from more than one document, they are shown side by side
  with a note that they may disagree. Detecting the disagreement automatically needs an LLM.
- **Prompt injection.** Document text is data. Chunks that look like instructions to an AI are
  flagged and shown with a warning. No tools are reachable from document content.
- **Deletion.** Deleting a document removes the stored file and its chunks (the search index
  entries live in the same rows), and removes the document from the search history.

## Limitations

- Lexical search misses paraphrases and synonyms. English stemming helps English text; Hindi
  text is matched by exact words only.
- Written answers, summaries, quizzes and weak-topic tracking are not available. The UI says why.
- Scanned PDFs (images) have no text layer, and no OCR is used.

## Revisit when

An embedding provider or local model passes review. Then add a pgvector column and hybrid
retrieval. When an LLM is approved, add generated answers that must cite the retrieved passages
and keep the abstention rules, plus summaries and quizzes.
