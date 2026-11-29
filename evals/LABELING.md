# Labelling guide: RAG answers

The labels in `evals/judge_labels.jsonl` are the reference the LLM judge is calibrated
against. One label per answered question per prompt version (`item_id` = `v2:r01`).
Refusals ("I don't know") are not labelled: they are scored by rule (correct exactly when
the question is unanswerable).

Each item shows the question, whether the materials contain the answer, a reference answer,
the system's claims with the numbers of the sources they cite, and the full text of the
cited sources. Label two things.

## 1. `claims_supported`: one true/false per claim, in order

true when the cited sources state the claim. Paraphrase, translation (a Ukrainian claim
from an English source) and harmless rewording are fine. Also true when the claim names
the course run or document correctly in addition to the stated fact.

false when the claim:
- adds a fact, number, name or conclusion the cited sources do not state (even if true in
  the real world or stated by a source the claim does not cite);
- contradicts the cited sources;
- attributes the fact to another course, run or document than the cited source is from
  ("in Fall 2024" when the source is the Fall 2011 syllabus).

A claim that names only some of the items a source lists (e.g. two of five languages) is
not a contradiction and is true at claim level; the omission counts only in the verdict
(partial when some key items are named correctly, incorrect when none are). *(Added after
adjudicating L082, where the two labelling passes split on exactly this.)*

Judge each claim only against the sources it cites.

## 2. `verdict` for the whole answer: correct / partial / incorrect

- **correct**: gives the key facts of the reference answer, about the right course and run,
  and nothing wrong. Extra correct details from the sources are fine. Wording does not
  matter.
- **partial**: right, but misses a key fact of the reference answer (e.g. names one of
  three textbooks), or right on the key facts with a minor unsupported or imprecise detail.
- **incorrect**: the key fact is wrong or missing; the answer is about another course,
  run or look-alike document (the traps); or the answer gives content although the
  materials do not contain the answer.

The reference answer says which run is meant when the question names none (the latest
run). An answer from an older run to such a question is incorrect, unless it also gives
the latest run's answer and marks which is which.

## 3. `note` (optional)

One sentence when the decision was not obvious.

## Format

```json
{"item_id": "v2:r01", "verdict": "correct", "claims_supported": [true, true], "note": "",
 "labeller": "...", "human_reviewed": false}
```

`labeller` records who produced the label; `human_reviewed` is set to true when a person has
checked (and, if needed, corrected) it.
