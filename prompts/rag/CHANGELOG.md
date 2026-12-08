# RAG answer prompt changelog

Every version is sent as the system prompt; the question and the numbered sources go in the
user message (`coursedeck.rag.answer.build_user_message`). The reply follows the JSON schema
`ANSWER_SCHEMA` in `src/coursedeck/rag/answer.py`: `answerable` plus a list of claims, each
with source numbers and a verbatim quote. The citations and the "I don't know" text are
rendered by code, not by the model, so they have one format for every version. The schema
is part of the reply-cache key.

## closed_book_v1 — the baseline without retrieval (not an answer prompt)
- Used only by `python -m coursedeck.rag.baseline`: the same test questions sent to a model
  with no sources, to measure what the retrieval adds (the course-project question "why not
  just ask a chat model?").
- It allows the model to refuse ("I don't know."), so the baseline is not set up to fail: a
  model that knows it does not know scores the unanswerable questions as right.
- Reply schema: one `answer` string. The code treats an answer that starts with "I don't
  know" or "Не знаю" as a refusal.

## v3 — partial answers via `not_covered`
- The reply schema gained `not_covered` (the part of the question the sources do not
  answer). v2 asked to "say what is not covered, without citing anything", but every claim
  needs sources and a quote, so the model refused the whole question instead (eval item
  n15: final exam weight is in the sources, its date is not; v1 and v2 both answered
  "I don't know"). v3 answers the stated part and lists the rest in `not_covered`, which
  the code renders as "Not in the materials: ...".
- Everything else as in v2.

## v2 — strict grounding, course runs, partial answers
- Quotes must be verbatim (no translation, no "..."), and every number, date or name in a
  claim must appear in its quote: this makes the quote check in code meaningful.
- Course and run rules: use only the named course and run; with no run named and the runs
  disagreeing, answer from the most recent run and name it. Targets the "outdated version"
  and "similar document" traps of the eval set.
- "Same topic is not an answer": sources about another course or only a similar topic mean
  `answerable = false`.
- Partial answers: answer the covered part and say what is missing.
- At most 6 claims; claims in the language of the question, quotes in the language of the
  source (cross-lingual questions).

## v1 — baseline
- Sources only, one claim per sentence with source numbers and a quote, `answerable = false`
  when the sources do not answer, language of the question.
