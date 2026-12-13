# Observability and alert runbook

What is measured, where to look, and what to do when an alert fires. The code is in
`src/coursedeck/api/observability.py`, the rules in `alerts.yml` (unit tests in
`alerts.test.yml`), the dashboard in `grafana/dashboards/coursedeck.json`.

```
api, worker ──/metrics (internal :9100)──▶ Prometheus ──alerts──▶ Alertmanager ──▶ alert-sink
     │                                         ▲                                  (stand-in for
     └── traces ──▶ Redis trace:<id>           └── Grafana dashboard               Slack/pager)
```

| UI | URL (localhost only) |
|---|---|
| Grafana, dashboard "CourseDeck: golden signals" | http://localhost:3000 |
| Prometheus (queries, alert states) | http://localhost:9090/alerts |
| Alertmanager | http://localhost:9093 |
| alert-sink (the notifications sent) | http://localhost:8081/alerts |

## Four golden signals

| signal | metric | alert |
|---|---|---|
| latency | `coursedeck_http_request_duration_seconds{route}`; inside an answer: `coursedeck_ttft_seconds`, `coursedeck_llm_call_duration_seconds`, `coursedeck_tool_call_duration_seconds{tool}`, `coursedeck_search_stage_seconds{stage}` | CourseDeckSlowAnswers |
| traffic | `coursedeck_http_requests_total{route,status,outcome}`, `coursedeck_answers_total{source,stop_reason,cached}`, `coursedeck_llm_tokens_total`, `coursedeck_cost_usd_total` | CourseDeckBudgetNearlyUsed (spend) |
| errors | `outcome="error"` of the requests (5xx, or a stream that ended in an error); causes: `coursedeck_llm_errors_total{model,kind}` (the provider's 429 is `kind="429"`, overloaded `529`), `coursedeck_tool_faults_total{tool,kind}`, `coursedeck_tool_calls_total{outcome="error"}`; guard: `coursedeck_guard_events_total`, `coursedeck_rejected_requests_total{reason}`; "I don't know" answers: `coursedeck_dont_know_answers_total{source}` over `coursedeck_answers_total` | CourseDeckHighErrorRate; the provider's 429/529 move answers to the fallback model (CourseDeckFallbackModel) |
| saturation | `coursedeck_http_inflight_requests`, `coursedeck_job_queue_length`, `coursedeck_jobs_running`, the wait for the reranker (`stage="rerank_wait"`) and searches without it (`coursedeck_degraded_answers_total{mode="no_rerank"}`), full job queues (`coursedeck_rejected_requests_total{reason="job_queue_full"\|"jobs_per_key"}`), `coursedeck_budget_used_ratio{key}`, `coursedeck_redis_up` | CourseDeckSearchSaturated, CourseDeckJobsStuck, CourseDeckBudgetNearlyUsed |

`outcome` of a request: `ok`, `degraded` (served without a model: search-only passages),
`rejected` (the guard, the rate limit, the budget, the action and job limits, a full job
queue's 503 too: the service worked as designed), `client_error` (401, 404, 422), `error` (the service failed), `cancelled`
(the client closed a stream). Only `error` counts against the error rate; `degraded` has
its own alert.

Degradation: `coursedeck_degraded_answers_total{mode}` (`fallback_model`, `no_rerank`,
`search_only`),
`coursedeck_llm_fallbacks_total{model}`, `coursedeck_llm_errors_total{model,kind}` (kind:
`connection`, `timeout` or the status code) and `coursedeck_llm_circuit_open{model}`.

"I don't know" answers follow the rule of the agent evals (`answer_unknown`): a finished
answer with no citation that says the materials do not cover the question. Cached answers
count too, so the share is of what users get. It has a dashboard panel and no alert: in the
agent evals 2 of 32 tasks must answer this way, so a normal share is not zero, and a
threshold needs real traffic to set.

Labels never hold a question, an API key or a trace id; a test checks it.

## Finding one request: the trace id

Every response has an `X-Trace-Id` header; error bodies have `trace_id`; every log line has
`trace=<id>`; every job result has `trace_id`. With the id:

```bash
# the client (its own requests only)
curl -H "X-API-Key: $KEY" http://localhost:8000/v1/traces/<trace_id>
# the operator (any request), inside the api container
docker compose exec api python -m coursedeck.api.trace --errors          # latest failures
docker compose exec api python -m coursedeck.api.trace --recent 20 --key teacher
docker compose exec api python -m coursedeck.api.trace <trace_id>        # step by step
docker compose logs api worker | grep <trace_id>                         # its log lines
```

A trace holds the HTTP outcome, the masked question, every model call (tokens, cost,
latency, time to first token), every tool call (arguments, result preview, duration, search
stages, retries), guard events, limits and the stop reason. It is kept `TRACE_TTL_S`
(7 days). Personal data is masked before the agent runs, so the trace holds masks only.

## Alerts

**Who gets them:** the on-call engineer of the service. Alertmanager sends every alert to
one receiver, which here is `alert-sink`, a stand-in for the on-call channel. A deployment
points `alertmanager.yml` at Slack, Telegram or a pager.

Severity `page`: users are failing now, act immediately. `ticket`: degraded, act today.
Every notification carries `summary` (what and how much), `description` (what users see,
and the likely cause read from the metrics at that moment), `action` (the first step) and
`runbook_url` (this file).

### CourseDeckHighErrorRate

**Fires:** more than 5% of /v1 requests fail for 2 minutes (and at least 5 requests in 5
minutes, so one failure at night does not page). A failure here is what the service could
not degrade around (README, "When a dependency fails"): a model outage alone gives
search-only answers and pages as CourseDeckModelUnavailable instead.

**Users see:** 503 "the language model is unavailable, and so is the search" or "a backing
service is unavailable", or 500 "internal error", or a stream that ends with `error`.

**Do:**
1. Read the counts in the description: model errors, failed searches, internal errors
   (500), Redis up.
2. `docker compose exec api python -m coursedeck.api.trace --errors`, open one trace.
3. Then by cause:
   - `llm_error`, then a failed `search_corpus` (`tool_unavailable`, `tool_error`): the
     provider and the search are both down.
     - The provider: see CourseDeckModelUnavailable.
     - The search: `docker compose logs api | grep <trace_id>`; a model load that fails
       (the `models` volume, disk) or the index files.

     Cached answers are still served meanwhile.
   - "a backing service is unavailable" and Redis up 0:
     - `docker compose ps redis`, then `docker compose up -d redis`;
     - its AOF keeps jobs and budgets.
   - "internal error":
     - `docker compose logs api | grep <trace_id>` shows the traceback;
     - roll back to the previous image and open a bug with the trace.

**Proof:** `results/observability/drill.md` shows four things for a simulated provider
outage: the alert firing, its notification, the diagnosis from the trace, and the
resolution. It was recorded before the degradation of HW4 step 5, when a provider outage
alone still gave 503; today the same alert needs `python scripts/alert_drill.py
provider+search`. The first drill run (`run1-redis-gauge-bug/`) is kept, because its
notification blamed Redis by mistake (REPORT §11.5).

### CourseDeckModelUnavailable

**Fires:** more than 5% of new (not cached) answers are search-only for 2 minutes, with
at least 5 new answers in 5 minutes.

**Users see:** HTTP 200 with `stop_reason: "degraded"`: the three best passages with
their citations, and a note that the model is unavailable and they should ask again later.
Questions answered before still get their cached answer.

**Do:**
1. Read the description: model errors, how many were connection errors, how many auth
   errors, how many models have an open circuit breaker.
2. `docker compose exec api python -m coursedeck.api.trace --recent 5`, then `trace <id>`
   of a `degraded` one. Its `llm_error` lines name the model and the kind.
3. Then by kind:
   - `connection`: the provider is unreachable from the container. Its status page;
     `ANTHROPIC_BASE_URL` (`docker compose exec api env | grep ANTHROPIC_BASE_URL`); the
     host's network and DNS.
   - `401` / `403`: `ANTHROPIC_API_KEY` in `.env` was revoked or mistyped. Fix it, then
     `docker compose up -d api worker`.
   - `529`, `5xx`, `timeout` on every model: a provider incident. Nothing to restart.
   - only `circuit_open`: the breakers are still open after the outage; they retry each
     model every `BREAKER_COOLDOWN_S` (60 s) and close on the first success.

**Proof:** `results/degradation/drill.md` (REPORT §12): the provider made unreachable, the
answers turning search-only, the breakers opening, the alert, the diagnosis and the
resolution.

### CourseDeckFallbackModel

**Fires:** more than 20% of new answers come from the fallback model for 15 minutes (with
at least 10 new answers in 15 minutes). A ticket, not a page: users get answers.

**Users see:** normal answers, with `degraded.mode = "fallback_model"` and Sonnet as
`model`. The price per answer is about 17 times Haiku's (README, "When a dependency
fails").

**Do:**
1. `docker compose exec api python -m coursedeck.api.trace --recent 10`: the primary's
   `llm_error` kind.
2. Then by kind:
   - `529`, `5xx`, `429`, `timeout`: the provider's capacity for that model (its status
     page). Nothing to fix here.
   - `404`: the model id was retired. Set `COURSEDECK_MODEL` to its successor (and run
     the agent evals on it first, CLAUDE.md).
3. If it lasts for hours, watch CourseDeckBudgetNearlyUsed: the keys' daily budgets fill
   faster. Setting `COURSEDECK_FALLBACK_MODELS=` (empty) trades the cost for search-only
   answers.

### CourseDeckSlowAnswers

**Fires:** p95 of /v1/ask and /v1/ask/stream above 30 s for 10 minutes (with at least 10
answers in 10 minutes). The measured p95 is 20.0 s for new searches and 16.6 s over all
requests (REPORT §9.5), so 30 s is a real slowdown, not a slow question.

**Do:** the description gives p95 of the model call, the tool call and the wait for the
reranker. The largest is the cause:
- **Model call:**
  - provider latency (status page);
  - or more steps per answer: `trace --recent`, look at `steps` and `llm_s`.
- **Tool call:** the search.
  - `trace <id>` shows its stages: embed, vector, bm25, rerank.
  - `load` means a model loaded inside a request: the start-up warm-up failed (`docker
    compose logs api | grep warm-up`).
  - A long rerank: lower `COURSEDECK_RERANK_TOP`.
- **Reranker wait:** capped at `COURSEDECK_RERANK_WAIT_S` (2 s); a wait near it means
  more concurrent searches than one process reranks. See CourseDeckSearchSaturated.

### CourseDeckSearchSaturated

**Fires:** more than 20% of new answers were searched without the reranker for 15 minutes
(with at least 10 new answers in 15 minutes). A ticket: users get answers on time.

**Users see:** normal answers with `degraded.mode = "no_rerank"`. Their passages are in
hybrid-search order, which on the retrieval eval finds the right passage in the top 5 for
0.87 of the questions instead of 1.00 (REPORT §9.7). Such answers are not cached.

**Why it happens:** one rerank runs at a time per process, about 5–8 s on CPU. A search
that finds the reranker busy for `COURSEDECK_RERANK_WAIT_S` (2 s) returns without it
instead of queueing: six searches at once took up to 43.5 s before this limit and at most
7.5 s with it (`results/bench/capacity/search_concurrency.md`).

**Do:**
1. Is it real traffic? `docker compose exec api python -m coursedeck.api.trace --recent
   20 --key <name>`: one key in a loop is a client to talk to (its rate limit still
   holds).
2. Add capacity:
   - another api container on its own CPUs: each has its own index and models (about
     4.5 GB of RAM);
   - or the int8 reranker (REPORT §9.4, step 4: about 2–3× faster, needs the retrieval
     eval re-run).
3. A larger `COURSEDECK_RERANK_WAIT_S` trades waiting for quality; it does not add capacity.

### CourseDeckJobsStuck

**Fires:** jobs wait in the queue and no job finished in 15 minutes, for 15 minutes.

**Users see:** `GET /v1/jobs/{id}` stays `queued`. Once the queue holds `JOB_QUEUE_MAX`
jobs (100), new ones get 503 with `Retry-After`
(`coursedeck_rejected_requests_total{reason="job_queue_full"}`).

**Do:**
- **The worker is not scraped (down):**
  1. `docker compose ps worker` and `docker compose logs --tail 100 worker`.
  2. `docker compose up -d worker`.
  3. On start it puts its unfinished job back in the queue.
- **The worker is up and a job is running:** the job's questions are slow. See
  CourseDeckSlowAnswers, and the job's results have `trace_id`s.

### CourseDeckBudgetNearlyUsed

**Fires:** a key has spent more than 80% of its daily budget (`DAILY_BUDGET_USD`) for 5
minutes.

**Users see:** nothing yet. At 100% the key gets 429 until 00:00 UTC.

**Do:**
1. `docker compose exec api python -m coursedeck.api.trace --recent 50 --key <name>`.
2. Then by what you find:
   - **Expected growth:** raise `DAILY_BUDGET_USD`.
   - **Repeated questions with `cached false`:** the cache key changed (a new prompt or
     corpus version) or the answers are not cacheable. See README "What is not cached".
   - **Long agent loops:** many steps per answer.
   - **A key used from somewhere unexpected:** rotate it in `COURSEDECK_API_KEYS`.

### CourseDeckAPIDown

**Fires:** Prometheus has not reached the api for 1 minute.

**Do:**
1. `docker compose ps api` and `docker compose logs --tail 100 api`.
2. A crash at start is usually the configuration: `.env` (`COURSEDECK_API_KEYS`), or Redis
   not healthy.
3. While it is down, the error-rate and latency alerts are inhibited, because they would
   only repeat it.

## Checking the rules

```bash
docker run --rm -v "$PWD/observability:/obs" --entrypoint promtool prom/prometheus:v3.5.0 \
  test rules /obs/alerts.test.yml     # also in CI
python scripts/alert_drill.py provider          # live: ModelUnavailable, ~12 min, $0
python scripts/alert_drill.py provider+search   # live: HighErrorRate, ~12 min, $0
```

A real deployment changes only the receiver in `alertmanager.yml` (Slack, Telegram or a
pager instead of alert-sink); the rules and their texts stay.
