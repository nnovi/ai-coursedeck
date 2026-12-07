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
| errors | `outcome="error"` of the requests (5xx, or a stream that ended in an error); causes: `coursedeck_llm_errors_total`, `coursedeck_tool_faults_total{tool,kind}`, `coursedeck_tool_calls_total{outcome="error"}`; guard: `coursedeck_guard_events_total`, `coursedeck_rejected_requests_total{reason}` | CourseDeckHighErrorRate |
| saturation | `coursedeck_http_inflight_requests`, `coursedeck_job_queue_length`, `coursedeck_jobs_running`, the search lock wait (`stage="lock_wait"`), `coursedeck_budget_used_ratio{key}`, `coursedeck_redis_up` | CourseDeckJobsStuck, CourseDeckBudgetNearlyUsed |

`outcome` of a request: `ok`, `rejected` (the guard, the rate limit, the budget, the action
limits: the service worked as designed), `client_error` (401, 404, 422), `error` (the
service failed), `cancelled` (the client closed a stream). Only `error` counts against the
error rate.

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

Severity `page`: users are failing now, act immediately. `ticket`: degraded, act today.
Every notification carries `summary` (what and how much), `description` (what users see,
and the likely cause read from the metrics at that moment), `action` (the first step) and
`runbook_url` (this file).

### CourseDeckHighErrorRate

**Fires:** more than 5% of /v1 requests fail for 2 minutes (and at least 5 requests in 5
minutes, so one failure at night does not page).

**Users see:** 503 "the language model is unavailable" or "a backing service is
unavailable", or 500 "internal error", or a stream that ends with `error`.

**Do:**
1. Read the counts in the description: model errors, internal errors (500), Redis up.
2. `docker compose exec api python -m coursedeck.api.trace --errors`, open one trace.
3. Then by cause:
   - `llm_error` event (APIConnectionError, 5xx, 529 overloaded, 401):
     - check the provider's status page;
     - check that `ANTHROPIC_API_KEY` is valid and `ANTHROPIC_BASE_URL` is right.
     
     Cached answers are still served meanwhile. Nothing to restart; the alert resolves
     by itself when the provider recovers.
   - "a backing service is unavailable" and Redis up 0:
     - `docker compose ps redis`, then `docker compose up -d redis`;
     - its AOF keeps jobs and budgets.
   - "internal error":
     - `docker compose logs api | grep <trace_id>` shows the traceback;
     - roll back to the previous image and open a bug with the trace.

**Proof:** `results/observability/drill.md` shows four things for a simulated provider
outage: the alert firing, its notification, the diagnosis from the trace, and the
resolution. The first drill run (`run1-redis-gauge-bug/`) is kept, because its
notification blamed Redis by mistake (REPORT §11.5).

### CourseDeckSlowAnswers

**Fires:** p95 of /v1/ask and /v1/ask/stream above 30 s for 10 minutes (with at least 10
answers in 10 minutes). The measured p95 is 20.0 s for new searches and 16.6 s over all
requests (REPORT §9.5), so 30 s is a real slowdown, not a slow question.

**Do:** the description gives p95 of the model call, the tool call and the search-lock
wait. The largest is the cause:
- **Model call:**
  - provider latency (status page);
  - or more steps per answer: `trace --recent`, look at `steps` and `llm_s`.
- **Tool call:** the search.
  - `trace <id>` shows its stages: embed, vector, bm25, rerank.
  - `load` means a cold start: models loaded after a restart.
  - A long rerank: lower `COURSEDECK_RERANK_TOP`.
- **Lock wait:** more concurrent searches than one process serves (the search runs one at
  a time). Add api replicas behind a balancer.

### CourseDeckJobsStuck

**Fires:** jobs wait in the queue and no job finished in 15 minutes, for 15 minutes.

**Users see:** `GET /v1/jobs/{id}` stays `queued`.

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
python scripts/alert_drill.py         # live, against the running stack, ~12 min, $0
```

A real deployment changes only the receiver in `alertmanager.yml` (Slack, Telegram or a
pager instead of alert-sink); the rules and their texts stay.
