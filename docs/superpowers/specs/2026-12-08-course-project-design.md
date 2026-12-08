# Course project submission: design

Branch `course-project` (from `main` at e7e5e90). Pitch 10.12 (5 minutes), submission
17.12, 23:59, as one link to the GitHub repository.

## Intent

The course project grades the product as a whole, not the techniques of the four
homeworks: does it solve a real problem, does it work end to end, can another person
understand it, run it and trust it. The heaviest criterion (12 of 50 points) is the business
problem and its justification, and the repository has no section on it today. The pitch
needs one coherent story in two languages, English and Ukrainian.

The topic was chosen to fit the homework, so there is no real user and no field data. The
story must be convincing without inventing any: every number is either measured by the
project (in `results/`) or a cited third-party figure, labelled as such.

## The rubric (50 points + 1 bonus)

| criterion | points | where it is answered |
|---|---|---|
| business problem and justification: who, what problem, why an LLM / RAG / agent and not something simpler, how usefulness is measured | 12 | goals 1–3 |
| presentation and README: a newcomer understands it in 10 minutes and runs it with one command; architecture diagram; honest limitations | 10 | goal 4 |
| production features working together: API, cache, rate limiting, streaming, background jobs, fallback, Docker, CI | 12 | done in HW4; the README's new top part shows them as one flow, the demo shows a stream |
| observability, monitoring, security: traces and metrics, an actionable alert, guardrails, PII masking, agent action limits | 10 | done in HW4; one deck slide |
| quality and integrity: evals on the final version, failure analysis, cost per 1000 requests; works as one whole | 6 | goal 5 |
| bonus: the pitch fits 5 minutes, a live demo, the problem is clear | 1 | goals 6–7 |

The repository must hold: the code of parts 1–4 runnable with one command; README.md
(problem and user, architecture, how to run, example requests, limitations); REPORT.md
(evals on the final version, benchmark and cost, guardrail checks, failure analysis); a link
to the slides (optional).

## Goals

1. **Problem and users** at the top of the README, as three user categories, each with the
   job it does today, what CourseDeck does for it, and its measured evaluation:
   - course assistant (TA): recurring student questions (grading, dates, topics). RAG
     answers with citations or "I don't know": 0.973 pass on 37 questions, 8/8 refusals,
     p50 ~10 s, $1.07 per 1000 answers through the API;
   - lecturer: PDF → lecture card → deck draft after human confirmation. Card accuracy 0.93,
     100% valid, 5–7% hallucinated facts, ~$2 per 1000 documents; no action without
     confirmation (side-effect tasks 4/4);
   - department coordinator: course catalog and staff notes by group (MCP). Tasks
     course_runs 1/1, mcp 2/2, mcp_denied 2/2; the cache never mixes groups (test).
   The operator who runs the service is shown separately (budget, alerts, degradation).
2. **Why not something simpler**, with measured comparisons:
   - keyword search (BM25 only, a site search): R@1 0.60, R@5 0.80, one question not in
     the top 10; CourseDeck's search: R@1 0.80, R@5 1.00 (`results/rag/retrieval.md`);
   - a chat model without the materials (closed book, `python -m coursedeck.rag.baseline`):
     Haiku 0.162, Sonnet 0.216 vs RAG 0.973 on the same checks, no citations, and answers to
     out-of-scope questions (`results/rag/closed_book/`);
   - a third-party context figure: Gallup / Walton Family Foundation 2025, teachers who use
     AI weekly report saving 5.9 hours a week (self-reported, US K-12), labelled as such.
3. **How usefulness is measured**: the share of questions answered correctly with a
   source, the right "I don't know", time and cost per answer, and in production the share
   of "I don't know" answers (`coursedeck_dont_know_answers_total`).
4. **README for a newcomer in 10 minutes**: problem and users, one-command run, example
   requests (curl and their answers), architecture (already there), limitations in one
   section. The long technical sections stay below.
5. **REPORT section 13 "Course project: final version"**: all evals re-run on the final
   commit (replays, free), the closed-book baseline with its fairness notes, the
   evaluation per user category, and a failure analysis that collects the real failures
   kept in sections 4, 7.x, 8, 10, 11, 12 (with links).
6. **Two decks** (Claude Slides artifacts), English and Ukrainian, same structure, about 8
   slides for 5 minutes: title; problem and users; why not simpler (the two comparisons);
   demo; architecture (5 layers); results per user category; production (degradation,
   guardrails, alerts); limitations and next steps.
7. **Demo script** `docs/pitch/demo.md`: two or three real requests end to end (a streamed
   answer with a citation to a Ukrainian question over an English syllabus; an "I don't
   know"; a blocked injection; the trace of one), each with its recorded output as the
   fallback if the network or the provider fails during the pitch.

## Non-goals

- New product features. The system is frozen except for fixes found while preparing.
- A screen recording (only the user can make one) and a user study.
- Changing eval checks, thresholds or labels.

## Anti-goals

- Any invented number, user quote or "hours saved" estimate presented as measured.
- A baseline set up to fail: the closed-book prompt allows refusals, and the report says
  where the deterministic checks favour the RAG answers (they match the sources' wording).
- Private data in the decks: no keys, e-mail or personal data; the staff notes are invented
  and their text does not go into the slides.

## Constraints

- Repository text in English; the decks in English and Ukrainian.
- The user commits; one stage at a time with a report and a commit command.
- Paid runs only with approval; the user approved the closed-book baseline (spent ~$0.04)
  and said the budget may grow if needed.
- Artifacts are private when created; the user makes them public on claude.ai.

## Approaches (decided)

The decks: (1) Claude Slides artifacts, (2) Marp Markdown in the repo, (3) a generated
.pptx. The user picked (1): the best-looking result, downloadable as .pptx or PDF and
editable later. The repository gets the PDF exports (the user downloads them) in
`docs/pitch/` and the links in the README.

The usefulness measurement: a stopwatch study by the user was offered and declined; it is
replaced by the two automated comparisons in goal 2.

## Settled while writing this (calls, not the user's decisions)

- **The graders read `main`.** The work stays on `course-project`. It is merged into `main`
  before 17.12, after its CI is green and the user says so, as with every homework.
- **One command needs a key.** `docker compose up --build` with `.env`
  (`ANTHROPIC_API_KEY`, `COURSEDECK_API_KEYS`) is the run. The quick start also names the
  free paths that need no key: the eval replays (`python main.py --rag`, `--agent`) and
  the recorded demo outputs in `docs/pitch/demo.md`. No new "recorded mode" in the code.
- **The demo is live,** within the pitch's 2–3 minutes: two requests (a streamed Ukrainian
  question over an English syllabus with its citation, then a blocked injection or an "I
  don't know"), and the trace of the first if time allows. The recorded outputs are the
  fallback. One rehearsal on the running stack is part of the plan (a few cents).
- **Cost figures.** Two measured numbers answer two different questions, and each is
  quoted with its scope:
  - $1.07 per 1000 answers is the product path (the agent through the API, several model
    calls per answer, §9): the TA's headline;
  - $0.45 per 1000 is the single-call RAG pipeline of the answer evals. It sits next to the
    closed-book costs ($0.08 Haiku, $0.99 Sonnet), because those were measured on the same
    questions and the same pipeline shape.
- **The reply cache.** The baseline run only added entries to `data/rag/index/llm.json`
  (1036 lines added, none removed or changed), so earlier replays are unaffected. It is
  committed with the baseline, so the baseline replays free too.

## Decided by the builder

- The order of README sections below the new top part, and the slide design.
- Which demo questions, as long as they show a citation, a refusal and a blocked attack.
- Order of work: README and REPORT first (the decks quote them), then the decks, then the
  demo script.
