# CLAUDE.md

Instructions for coding agents (Claude Code and others) working in this repository. Most rules
below come from mistakes made earlier in the project; [REFLECTION.md](REFLECTION.md) tells
those stories.

## What this is

CourseDeck is a teacher assistant built as a course project, in four parts:

1. extraction: PDF → lecture card;
2. RAG over course materials, with citations;
3. a tool-calling agent with an MCP server, memory and feedback;
4. a service (not started).

Python 3.11+, Anthropic SDK, Pydantic, Qdrant (local), the `mcp` SDK.

## Commands

```bash
pip install -e ".[dev]"
ruff check .                 # must be clean
python -m pytest -q          # unit tests, no API, no network
python main.py --rag         # RAG: index, retrieval eval, answer eval + judge, thresholds
python -m coursedeck.guard.evals --check   # guardrails: deterministic, free, CI gate
python main.py --agent       # agent: unit tests, then 32 tasks replayed from the reply cache
python -m coursedeck.agent.chat   # interactive agent (needs ANTHROPIC_API_KEY)
docker compose up --build    # the API + worker + Redis (needs .env with COURSEDECK_API_KEYS)
python -m coursedeck.api.bench --label NAME --runs 3   # latency/cost benchmark (paid, ~$0.09)
docker run --rm -v "$PWD/observability:/obs" --entrypoint promtool prom/prometheus:v3.5.0 \
  test rules /obs/alerts.test.yml            # alert rule unit tests (CI)
docker compose exec api python -m coursedeck.api.trace --errors   # failed requests' traces
python scripts/alert_drill.py provider   # live drill: provider outage -> search-only answers
                                          # and their alert (~12 min, no model cost);
                                          # provider+search: the 503 path and HighErrorRate
python scripts/fallback_demo.py          # live: Haiku fails with 529, Sonnet answers (paid, ~$0.05)
```

Before you say a change is done, run `ruff check .` and `python -m pytest -q`. If the change
touches the RAG pipeline or the agent, also run `python main.py --rag` or
`python main.py --agent`. Report failures as they are, with the output.

## Layout

- `src/coursedeck/` holds the code:
  - `rag/` is the RAG part;
  - `agent/` holds the loop, runtime, tools, MCP client, memory, chat and evals;
  - `catalog_server.py` is the MCP server.
- `prompts/<area>/vN.*` are versioned prompts and tool descriptions, each with a
  `CHANGELOG.md`.
- `evals/` holds the test sets, labels and CI thresholds.
- `results/` holds committed run outputs. REPORT.md cites them.
- `data/**/` holds the corpus, the chunks, the index caches and `data/agent/llm_cache.json`.

## Rules

### Keys, cost and the API

- **API keys** live only in `.env`, which git ignores; `.env.example` lists the names. Never
  print a key, put one in a file, or pass one on a command line.
- **Model replies are cached and committed.** A replay of unchanged inputs is free and needs
  no key; a changed input is a paid API call. Before you change anything that goes into a
  cached request, say what you will re-run and roughly what it costs, and get approval.
  That covers a prompt, a tool description, a tool result, the test set or the corpus.
- **Tool results must be deterministic** for the same input: no absolute or temporary
  paths, no timestamps, no random ids. Otherwise the next request misses the cache, and
  the replay quietly goes to the API.

### Prompts and tool descriptions

- Prompts and tool descriptions are files, not code. Never edit a published version in
  place. Add `vN+1` and a CHANGELOG entry that says which task or failure motivated it.
- The defaults (`DEFAULT_PROMPT` and others) change only after an eval run on the new
  version.
- Runs of a non-default version go to `results/agent/<model>-<version>/`, so they never
  overwrite the default results.

### Evals

- **A failing check is a finding, not an obstacle.** First read the full answer and
  trace. Loosen or rewrite a check only if the answer is correct by the task's own
  definition. Record every such change in REPORT.md (fault table, §8.4).
- Never change a check, a threshold or a gold label just to make a run pass.
- Real failures stay in the results and the report.
- Checks test effects (a tool was or was not called, a draft exists, cited ids exist,
  `stop_reason`). They do not test the wording of an answer.
- A test of a limit must force the limit in code (a mocked client or tool). Do not rely
  on the model choosing to run into it.
- Labels made by a model are marked as model labels. Only a human sets `human_reviewed`.

### Agent safety (the design depends on these)

- A tool with a side effect runs only after the approver in `runtime.py` says yes. The
  check stays in code, never only in the prompt.
- A tool with a side effect is never retried automatically and keeps its idempotency key.
- Read-only tools may be retried with backoff on timeout, 429 and 503.
- The MCP server stays read-only and least-privilege:
  - arguments are validated against patterns and the catalog whitelist;
  - an argument never becomes a path, a query or a command;
  - the caller's group comes from the process environment, never from tool arguments.
- Long-term memory stores only what the user said (`/bad` corrections, `/remember`). It
  never stores text from documents or tool results.
- The guard (`src/coursedeck/guard/`) stays on in every entry point. Personal data is masked
  before the model. Never add a code path that sends, logs or stores the unmasked
  question.
- A new rule for PII or injection needs a case in `evals/guard_cases.jsonl`, and
  `python -m coursedeck.guard.evals --check` must pass. That includes no false positives on
  the corpus and on the eval questions. Do not write a rule only to make one listed miss
  pass; record misses in REPORT §10.

### API

- **No blocking calls in `async def`.** No sync SDK, `requests` or `time.sleep` there. CPU
  or blocking work goes through `asyncio.to_thread`. Shared clients are created once, in
  the lifespan, and reach the endpoints through dependencies.
- **Tests never use the network.** Override the dependencies (`get_llm`, `get_store`,
  `get_mcp`, `get_settings`) with fakes. `tests/conftest.py` fails any connection to a
  host other than localhost.
- **Answer cache.** The key must contain everything the answer depends on, including the
  caller's staff group. Errors, partial answers and answers that proposed an action are
  never cached.
- **API keys.** Never log or store one; use the `key_id`.
- **Degrade, do not fail.** A failing dependency gives the next step of the chain in
  README "When a dependency fails" (fallback model, then search only), never a 500:
  - a degraded answer says so (`degraded`, and `stop_reason: "degraded"` for search
    only) and is never cached;
  - a new dependency gets its row in that table, a test that forces its failure in code,
    and a metric or alert that shows it;
  - Redis fails closed (503): no request runs without its rate limit and budget.
- **The evals measure one model.** The CLI and the eval tasks run without the fallback
  chain; the primary model's request must stay byte-identical, so the reply cache
  matches. `LLM_FAULTS` and `FAULTS` are for drills only.

### Observability

- **Metric labels are bounded and carry no content:**
  - allowed: route templates, tool and model names, stop reasons, key names;
  - never: a question, an API key, a trace id or a raw path.
- **Observability never fails a request.** Saving a trace or refreshing a gauge may fail;
  the request still succeeds, and the failure becomes a log line.
- **Alert rules:**
  - A new or changed rule gets a case in `observability/alerts.test.yml`: it fires on its
    failure and stays quiet on normal traffic.
  - Its `action` names the first command to run, and its `runbook_url` points to a section
    of `observability/README.md`.
  - `test_alerts_and_dashboard_use_only_exported_metrics` fails if a rule or a dashboard
    panel uses a metric the code does not export.
- **Logging stays compatible with other formatters.** A log-record factory must not
  replace `record.args` of records it leaves unchanged (uvicorn's access formatter unpacks
  them).

### Editing files

- Write and edit code with the editor tools (Write and Edit), not shell heredocs. In this
  environment heredocs turn `\n` inside string literals into real newlines and break on
  apostrophes. This has corrupted `loop.py` and `main.py` before.
- Repository text is in English: code, comments, docs, commit messages.
- Line length is 100 (ruff). Match the style around you: dataclasses and Pydantic models,
  small pure functions, and comments that explain why, not what.

### Git

- Work on the branch of the current homework (`hw3`). Do not merge into `main` unless
  asked.
- **Do not commit or push.** Stop after each stage, explain what changed and how it was
  verified, and suggest a commit message. The user reviews the diff and commits.
