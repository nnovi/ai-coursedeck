# RAG answer prompt changelog

Every version is sent as the system prompt; the question and the numbered sources go in the
user message (`coursedeck.rag.answer.build_user_message`). The reply follows the JSON schema
`ANSWER_SCHEMA` in `src/coursedeck/rag/answer.py`: `answerable` plus a list of claims, each
with source numbers and a verbatim quote. The citations and the "I don't know" text are
rendered by code, not by the model, so they have one format for every version.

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
