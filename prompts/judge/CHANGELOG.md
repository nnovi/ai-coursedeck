# Judge prompt changelog

The judge grades one RAG answer (`coursedeck.rag.eval_answers`): a verdict for the answer
(correct / partial / incorrect) and `supported` for every claim. The reply follows
`JUDGE_SCHEMA` in `src/coursedeck/rag/eval_answers.py`. Its agreement with the labelled
answers in `evals/judge_labels.jsonl` is reported as the judge's calibration.

## v3 — omitted context never lowers the verdict
v2 calibration: verdict accuracy 0.942, kappa 0.84, all 20 planted errors right. The 6
remaining disagreements were all `correct -> partial` on real answers where the judge's own
rationale called the omitted reference details "secondary" and still chose partial (the
number of problem sets, the 50 points). v3 states that omitting context never lowers the
verdict. Last iteration on this label set, to avoid fitting the judge to it.

## v2 — key facts vs details, one wrong key fact = incorrect
Calibration of v1 against the 104 labels: verdict accuracy 0.913, kappa 0.77, claim support
1.00. All 9 verdict disagreements were two rule gaps, both already in the labelling guide:
- 7× too strict (labels `correct`, judge `partial`): v1 treated every detail of the
  reference answer as required (the number of problem sets, "no final exam", the 2nd
  edition note). v2 first names the key facts (what the question asks for); other
  reference details are context.
- 2× too lenient (planted errors, labels `incorrect`, judge `partial`): one of two key
  facts wrong. v2: any wrong key fact makes the answer incorrect; partial is for missing key
  facts or a wrong secondary detail.
- Claims that name only some listed items are supported (the guide rule added after
  adjudicating L082).

## v1 — baseline
- Claim support against the cited sources only; verdict against the reference answer;
  refusals are correct exactly when the materials do not contain the answer.
