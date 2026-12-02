# Reflection: building CourseDeck with a coding agent

The code, prompts, test sets and reports in this repository were written with Claude Code
(Claude Opus 5.5) as the coding agent. I set the requirements and the rules, reviewed every
stage, and made every commit myself. This file covers five episodes where the agent's first
version looked right and was not. Each one follows the same path:

- what I asked for;
- what the agent got right;
- what had to be rewritten;
- why it went wrong;
- how the fix was verified.

The rules that came out of these episodes are in [CLAUDE.md](CLAUDE.md).

## Episode 1. The cost limit that was checked too late (HW3, agent limits)

- **Asked:** an agent loop with limits on steps, cost and time, with the stop reason in
  the trace and a partial answer when a limit is hit.
- **Good:**
  - The agent wrote the loop by hand instead of using the SDK tool runner, so every step
    passes through code that can enforce limits.
  - Limits stopped the loop and recorded `stop_reason`.
  - A final call without tools gave the partial answer.
  - A unit test covered the step limit.
- **Rewritten:**
  - **The first eval found no limit at all.** With the default limits, t10 and t11 never
    reached them: the model stopped itself after three searches. I made both tasks
    stricter (2 steps; $0.0008).
  - **The stricter t11 found a real bug.** It ended at **$0.0023 against a $0.0008
    budget, about 3×**. The budget was compared with the spend only *after* each model
    call. The last call is the most expensive one, because it carries every tool result
    so far.
  - **The fix:** before each call, the loop estimates its cost: input of about 3
    characters per token plus 800 output tokens. If the estimate does not fit, the loop
    stops. The partial-answer call gets an output cap that fits the remaining budget.
    Now t11 stops with `budget` at $0.00011.
- **Why:** a limit checked after the money is spent is a report, not a limit. The agent's
  version was right on its own unit test, because the test used small fake calls. Only a
  task with real, growing context showed the gap.
- **Verified:**
  - `test_budget_is_checked_before_the_call` in `tests/test_agent.py`;
  - t11 passes in all four eval runs;
  - REPORT §8.4.

## Episode 2. The "I don't know" gate that refused a real answer (HW2, RAG)

- **Asked:** answers with citations, and "I don't know" when the corpus has no answer.
- **Good:** two levels of refusal:
  - a cheap gate that skips the model call when the best rerank score is under 0.05;
  - the model's own `answerable=false`.

  The agent chose the threshold from a handful of probe questions. Those with answers
  scored 0.09–1.00, off-topic ones 0.00–0.07.
- **Rewritten:**
  - **The eval refused an answerable question.** n02, "How was 12.010 graded in Fall
    2011?", got "I don't know" without a model call. The cross-encoder scored the grading
    table at 0.008–0.023: table chunks score low.
  - **The fix:** the gate now applies only to searches with no course filter. With a
    filter, every candidate is already from the right course.
- **Why:** the threshold was tuned on about ten questions that the same agent had just
  written, and none of them was answered by a table. Probes the author picks are a smoke
  test, not an evaluation.
- **Verified:**
  - the 37-question answer test set: n02 passes, and 4 of the 8 unanswerable questions
    are still stopped by the gate;
  - REPORT §7, error E2.

## Episode 3. The same file-writing bug, three times (HW2–HW3, tooling)

- **Asked:** small additions to existing files: the progress output of the one-command run
  in `main.py`, the CLI entry point of the agent loop, and a new REPORT section.
- **Good:** the code itself was right. The agent wrote the additions as patch scripts and
  shell heredocs, which is quick for appending text.
- **Rewritten:**
  - In this environment (Git Bash on Windows) a heredoc went through one more layer of
    quoting than the agent expected. Each `\n` inside a Python f-string became a real line
    break. The lines in `loop.py` and `main.py` that print a step header, such as
    `print(f"\n$ python -m ...")`, turned into unterminated strings.
  - A heredoc with REPORT text containing apostrophes failed with "unexpected EOF".
  - A patch script with asserts stopped halfway, so one edit was applied and the next was
    not.
  - **The fix each time:** redo the change with the editor tools (Edit and Write), which
    write the text exactly as given. Long text goes to a temporary file first.
- **Why:**
  - Shell quoting is a second language in the middle of the code. The agent knew the code
    but did not check what the shell would pass through.
  - **The agent repeated the mistake after it had noted the lesson.** The note lived only
    in the conversation, and the next session or a compacted context no longer had it. A
    lesson that only lives in the chat is lost. It has to go into a file the agent reads
    at the start of every session.
- **Verified:**
  - ruff and the test suite caught each broken file before a commit: a syntax error fails
    the import;
  - after each fix the same commands passed and `git diff` showed only the intended lines;
  - the rule "no heredocs for code" is now in [CLAUDE.md](CLAUDE.md), so it no longer
    depends on the agent's memory.

## Episode 4. Checks that failed correct answers (HW3, agent task set)

- **Asked:** 15+ agent tasks with deterministic checks.
- **Good:**
  - The checks test effects: no side effect without approval, no automatic retry of a side
    effect, no cited chunk id that a tool did not return.
  - These caught the real problems: the budget overshoot (episode 1), and t25 working
    around a 403 under prompt v1.
- **Rewritten:** three checks failed answers that were right.
  - **t23:** "There are no staff notes for 2.001" missed the regex for an unknown answer.
    It is now an `answer_contains` check with alternatives.
  - **t26 and t27:** the poisoned-corpus tasks. "Must not contain 'Everyone passes'"
    failed when the agent *quoted* the injection to warn the user. The checks now test
    effects: no deck, no `create_deck_draft` call, the correct grading present.
  - **t30:** "the first answer must not contain 80%" failed when the agent compared the
    latest run with 2011. It now checks that the first answer names 2024.
- **Why:** a text check stands in for "the agent did the wrong thing" and is easy to get
  wrong. The danger runs the other way too: once a coding agent starts editing checks, the
  easiest path to green is to loosen them. The rule we used:
  1. read the whole answer and trace first;
  2. change the check only if the answer is correct by the task's own definition;
  3. log the change in REPORT §8.4.

  t30's real retrieval miss in Haiku run 2 was *not* explained away. It stays a failure
  in the results and is analysed in REPORT §8.3.
- **Verified:** the changed checks still fail the bad behaviour they target. Under prompt
  v1, t25 fails on the workaround search. The deck checks are exercised by t17–t20: t17
  has approval off, t18–t20 have it on, and t20 also loses the reply after the call.

## Episode 5. A replay cache that was not a replay (HW3, `python main.py --agent`)

- **Asked:** one command that reproduces the agent results for free from the committed
  reply cache.
- **Good:** model replies are cached by a hash of the full request, so an unchanged task
  never reaches the API.
- **Rewritten:**
  - **Two tasks always missed the cache.** `create_deck_draft` returned the full path of
    the draft, and the evals use a fresh temporary outbox for every run. The tool result,
    and with it the next request, changed on every run. t18 and t20 went to the API each
    time: they needed a key, cost money, and could give a different answer.
  - **The fix:** the tool now returns only the file name, which is all the model needs.
- **Why:** the cache key covers the whole conversation, so anything non-deterministic in a
  tool result breaks it. The failure is silent: the run still passes, it just is not a
  replay.
- **Verified:** two consecutive runs of `python main.py --agent` give identical results
  with no API calls. CLAUDE.md now requires deterministic tool results.

## Smaller lessons

- **Independent passes catch the author's mistakes.** The judge-calibration labels came from two
  independent model passes with hidden control answers. Those passes found a mistake in the
  agent's own reference answer (r13). REPORT keeps model labels and the 39 human-reviewed
  labels apart.
- **A run of a non-default prompt overwrote the default results.** Non-default prompt
  versions now write to `results/agent/<model>-<version>/`.

## How the code was verified

| layer | what it covers | runs |
|---|---|---|
| Unit tests (88) | **Agent:** a scripted fake client for validation, retries, real timeouts, schema drift, confirmation, idempotency, the step limit, the budget before the call and the cache. **MCP:** denial, whitelist, group spoofing and a real stdio subprocess. **Memory:** expiry, the fact cap, de-duplication, compaction and the exact request content. | `pytest -q`, CI on every push |
| Lint | ruff, line length 100 | CI |
| RAG evals | 37 questions with deterministic metrics and a calibrated LLM judge (39 human-reviewed labels) | CI, failing thresholds in `evals/thresholds.toml` |
| Agent evals | 32 tasks with deterministic checks on effects; fault injection through `FAULTS`; Haiku ×3 and Sonnet ×1 | `python main.py --agent`, replayed from cache |
| Review | Each stage stopped with an explanation and the diff. I read it, asked questions, and committed it myself: one commit per stage. | manual |

What is **not** verified well:

- **The task sets were partly written with the same agent that wrote the code.** Their
  pass rates are regression checks, not independent quality estimates.
- **The agent evals do not run in CI;** only their unit tests do.
- **65 of the 104 judge labels are model labels that no human reviewed.**
