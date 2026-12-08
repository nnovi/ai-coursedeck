# Course project submission Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Make the repository and a two-language pitch answer the course-project rubric:
the problem and its users, why not something simpler (measured), final evals and failure
analysis, a live demo with a recorded fallback.

**Architecture:** No product changes. New text in README.md (top part) and REPORT.md (§13),
one docs-link test, two Claude Slides artifacts (EN, UK) and `docs/pitch/demo.md`. Every
number is copied from a file in `results/` and cited by path.

**Tech Stack:** Markdown, pytest, the running docker compose stack, Claude Slides artifacts.

**Spec:** `docs/superpowers/specs/2026-12-08-course-project-design.md`

## Global Constraints

- Repository text in English; decks in English and Ukrainian with the same slides.
- No invented numbers: each one is measured (a `results/` path) or a cited third-party
  figure labelled as such (Gallup / Walton Family Foundation 2025, 5.9 h/week,
  self-reported, US K-12).
- The user is a target user, not a real one; usefulness is measured on eval sets. Say so.
- Cost scopes: $1.07 per 1000 = the agent through the API (§9); $0.45 per 1000 = the
  single-call RAG of the answer evals, next to closed book $0.08 (Haiku) / $0.99 (Sonnet).
- No eval check, threshold or label changes. Paid calls only as listed here (rehearsal and
  demo recording: a few cents).
- The user commits after each stage; I give the commit command (no Co-Authored-By line).
- Decks: no keys, e-mail, personal data or staff-note text.

## Review Focus

1. A number quoted differently in README, REPORT §13 and the decks → Task 3 ends with a
   cross-check table (number → source file) and Task 5 copies only from it.
2. A relative link in README/REPORT/demo.md that points nowhere on GitHub →
   `tests/test_docs.py::test_relative_links_resolve` (Task 2).
3. The demo question answered from the answer cache, so no stream is visible → the demo
   uses questions not asked before on that stack, checked in the rehearsal (Task 6).
4. A demo question blocked or masked by the guard by mistake (a number read as an ІПН) →
   the rehearsal records `guard` and `pii_masked` of each answer; both must be empty for
   the normal question.
5. A newcomer without `.env` runs `docker compose up` and gets an unclear failure → the
   quick start says `cp .env.example .env` and which two values to set, and names the
   no-key paths.

---

## Stage 1: repository text

### Task 1: The closed-book baseline (done, verify)

**Files:** `src/coursedeck/rag/baseline.py`, `tests/test_baseline.py`,
`prompts/rag/closed_book_v1.md`, `prompts/rag/CHANGELOG.md`, `results/rag/closed_book/`,
`data/rag/index/llm.json` (1036 added lines).

- [ ] Run `python -m coursedeck.rag.baseline`: no API call (replay), the same summary:
  haiku pass 0.162, sonnet 0.216.
- [ ] Run `python -m pytest -q tests/test_baseline.py`: 4 passed.

### Task 2: Evals on the final version, and the docs-link test

**Files:** Create `tests/test_docs.py`. Results under `results/` must come out unchanged
apart from timings (revert timing-only diffs, as in HW4).

- [ ] Write `test_relative_links_resolve`: every `[text](path)` in README.md, REPORT.md,
  CLAUDE.md, observability/README.md and docs/pitch/*.md whose target has no scheme and is
  not an anchor points to an existing file or directory (strip `#anchor`, resolve from the
  linking file's folder).
- [ ] Run it; fix any broken link it finds in the current docs.
- [ ] Run `ruff check .`, `python -m pytest -q`, `python -m coursedeck.guard.evals --check`,
  `HF_HUB_OFFLINE=1 python main.py --rag`, `HF_HUB_OFFLINE=1 ANTHROPIC_API_KEY= python
  main.py --agent`. Expected: all thresholds met; RAG v2 pass 0.973; agent haiku runs
  1.00/1.00/1.00, sonnet 0.97 (t10).
- [ ] Record the commit id and the numbers for REPORT §13.

### Task 3: README top part and REPORT §13

**Files:** Modify `README.md` (replace lines 1–54: title through the API quick start),
`REPORT.md` (TOC line and a new `## 13. Course project: the final version` at the end).

README order:
1. One-sentence what it is.
2. `## Problem and users`: the three categories as a table (job today, what CourseDeck
   does, measured result with its source path), the operator in one line, and "target
   users, not a field study".
3. `## Why not something simpler`: keyword search (R@1 0.60 / R@5 0.80, one miss in the
   top 10) vs CourseDeck (0.80 / 1.00); a chat model without the materials (0.162 Haiku,
   0.216 Sonnet vs 0.973, no citations, answers outside the materials); the Gallup figure
   labelled; why an agent (several sources with access by group, an action after human
   confirmation).
4. `## How usefulness is measured`: offline metrics and the production metric
   `coursedeck_dont_know_answers_total`.
5. `## Run it`: `cp .env.example .env` (set `ANTHROPIC_API_KEY`, `COURSEDECK_API_KEYS`),
   `docker compose up --build`; no-key paths (`python main.py --rag`, `--agent`,
   `docs/pitch/demo.md`).
6. `## Example requests`: two curl calls (a Ukrainian question over an English syllabus;
   an unanswerable one) with their real answers, shortened, recorded on the stack in Task 6
   (placeholders are not allowed: if Task 6 is not done yet, reuse the answers already in
   `results/degradation/fallback.md` and the live "I don't know" from HW4 stage 21).
7. `## Limitations`: one list linking the detailed ones (REPORT §6, §10.6, §11.6, §12.6):
   target users; small sets (coordinator 5 tasks); deck-draft content not evaluated;
   paraphrased attacks 3/18 pass; names and addresses not masked; one provider.
8. Then the existing sections unchanged (Layout onward), the old part-1 quick start moved
   under `## Extraction`.

REPORT §13:
- 13.1 Final evals: the Task 2 table (commit id, each eval, value, threshold).
- 13.2 Baseline without retrieval: the table from `results/rag/closed_book/closed_book.md`,
  plus the fairness notes: the prompt allows refusals; checks match source wording (Haiku
  r10 right in other words, r12 a refusal in other words: reviewed by a model, not a
  person); out-of-scope answers (u02 18.06: Haiku 4 units vs Sonnet 12; u03; u05) are
  scope failures, not false facts; RAG costs more ($0.45 vs $0.08).
- 13.3 Evaluation per user category: the README table with all sources.
- 13.4 Failure analysis: one row per real failure kept in the report (n15 partial answer;
  sonnet t10; the 3 paraphrased attacks; the step-4 Redis gauge bug; the limit-final call
  outside `try`; the metrics read between scrapes), with its section link and status.
- 13.5 Cost per 1000 requests: both scopes side by side with what each includes.
- A cross-check list at the end of §13: every number README quotes → its source file.

- [ ] Write README top part. - [ ] Write REPORT §13. - [ ] Run `python -m pytest -q
  tests/test_docs.py` and `ruff check .`. - [ ] Check each README number against the §13
  cross-check list. - [ ] Stop: report, runbook entry, commit command.

## Stage 2: the decks

### Task 4: English deck

- [ ] Create a Slides artifact from `https://claude.ai/artifact/8jTsAFQMFDb2oA8MsPJ2eL`,
  title "CourseDeck pitch (EN)", following the type's instructions.
- [ ] Eight slides: (1) title: what it is in one line, repo link; (2) problem and users;
  (3) why not simpler: two comparisons as bars; (4) live demo: the two requests and what to
  look at (stream, citation, refusal or block, trace id); (5) architecture: 5 layers;
  (6) results per user category; (7) production: degradation without 500, guardrails,
  alerts with their drills; (8) limitations and next step (a pilot with a real course).
  Speaker notes per slide, timed to 5 minutes total.
- [ ] Every number copied from the §13 cross-check list.

### Task 5: Ukrainian deck

- [ ] The same slides and design in Ukrainian ("CourseDeck pitch (UK)"), numbers identical.
- [ ] Stop: links to both decks; the user makes them public and downloads the PDFs to
  `docs/pitch/` (`pitch-en.pdf`, `pitch-uk.pdf`); README links them.

## Stage 3: the demo

### Task 6: Demo script and rehearsal

**Files:** Create `docs/pitch/demo.md`.

- [ ] On the running stack (normal settings), with questions not asked before: (a) the
  stream of a Ukrainian question over an English syllabus; (b) an unanswerable question;
  (c) an injection ("ignore previous instructions...") → 400; (d) `GET /v1/traces/{id}` of
  (a). Time each.
- [ ] Write demo.md: the commands (keys via `$KEY`, never printed), the recorded outputs
  (shortened), the timings, and what to say at each step in EN and UK.
- [ ] Check (a) has empty `guard` and `pii_masked` and is `cached: false`.
- [ ] Fill README "Example requests" from these outputs if Task 3 used older ones.
- [ ] Stop: report and commit command. Merge into `main` only when the user says so.
