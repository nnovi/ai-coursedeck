"""Observability of the API and the job worker: metrics for the four golden signals, the
trace id in every log line, and one stored trace per request.

Metrics (Prometheus, served on METRICS_PORT, an internal port that compose does not
publish; Prometheus scrapes the api and the worker):
- **latency:** request duration per route, time to the first streamed token, model calls,
  tool calls and the stages of a search;
- **traffic:** requests per route and outcome, answers per stop reason, tokens and dollars;
- **errors:** the `outcome` of every request (`error` = 5xx, or a stream that ended in an
  error), model errors by kind (the provider's 429 is `kind="429"`), failed tool calls,
  guard events and rejections, and "I don't know" answers;
- **saturation:** requests in flight, the job queue, the wait for the search lock, the share
  of each key's daily budget spent, Redis reachability.

Labels are bounded: route templates (never raw paths), tool and model names, stop reasons,
key *names* from the configuration. Never a question, a trace id or an API key.

Trace: the record of one request, stored in Redis under `trace:<trace_id>` for TRACE_TTL_S.
It holds what the request did, not who asked what: the masked question (the model's view),
the agent's events (model calls with tokens and latency, tool calls with their stages,
guard events, limits) and the HTTP outcome. `GET /v1/traces/{id}` returns it to the key that
made the request; `python -m coursedeck.api.trace` prints it for an operator.
"""

import asyncio
import contextvars
import logging
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime

from prometheus_client import Counter, Gauge, Histogram

from coursedeck.agent.evals import UNKNOWN_RE
from coursedeck.agent.loop import SEARCH_STAGES
from coursedeck.llm.models import MODELS

log = logging.getLogger("coursedeck.obs")

# the trace id of the request (or job question) the current task works on
current_trace: contextvars.ContextVar[str] = contextvars.ContextVar("trace_id", default="-")

TRACED_ROUTES = {"/v1/ask", "/v1/ask/stream", "/v1/actions/{action_id}/confirm", "/v1/jobs"}
INDEX_SIZE = 1000  # trace ids kept in each index (the traces themselves expire by TTL)

SECONDS = (0.05, 0.1, 0.25, 0.5, 1, 2, 4, 6, 8, 10, 15, 20, 30, 45, 60, 90, 120, 180)
SHORT = (0.001, 0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30)

# --- latency ------------------------------------------------------------------------------
REQUEST_SECONDS = Histogram("coursedeck_http_request_duration_seconds",
                            "Request duration until the last byte (streams: until `done`)",
                            ["route"], buckets=SECONDS)
TTFT_SECONDS = Histogram("coursedeck_ttft_seconds",
                         "Time to the first answer token of a live (not cached) answer",
                         ["source"], buckets=SECONDS)
LLM_SECONDS = Histogram("coursedeck_llm_call_duration_seconds", "One model call",
                        ["model"], buckets=SECONDS)
TOOL_SECONDS = Histogram("coursedeck_tool_call_duration_seconds", "One tool call",
                         ["tool"], buckets=SECONDS)
SEARCH_STAGE_SECONDS = Histogram("coursedeck_search_stage_seconds",
                                 "Stages of one search (rerank_wait is saturation)",
                                 ["stage"], buckets=SHORT)
# --- traffic ------------------------------------------------------------------------------
REQUESTS = Counter("coursedeck_http_requests", "Requests by route, status and outcome "
                   "(ok, degraded, rejected, client_error, error, cancelled)",
                   ["route", "method", "status", "outcome"])
ANSWERS = Counter("coursedeck_answers", "Answers by source (api, stream, job), stop reason "
                  "and whether they came from the answer cache",
                  ["source", "stop_reason", "cached"])
TOKENS = Counter("coursedeck_llm_tokens", "Model tokens by kind", ["model", "kind"])
COST = Counter("coursedeck_cost_usd", "Model spend in dollars", ["model"])
# --- errors -------------------------------------------------------------------------------
LLM_ERRORS = Counter("coursedeck_llm_errors", "Model calls that failed after the SDK's "
                     "retries, by model and kind (connection, timeout, a status code)",
                     ["model", "kind"])
# --- degradation (also errors and saturation) -----------------------------------------------
FALLBACKS = Counter("coursedeck_llm_fallbacks", "Model calls moved to the next model of the "
                    "chain, by the model that took over", ["model"])
DEGRADED = Counter("coursedeck_degraded_answers", "Answers served degraded: fallback_model "
                   "(another model answered), no_rerank (the reranker was busy: passages in "
                   "hybrid order) or search_only (no model: passages only)", ["mode"])
CIRCUIT_OPEN = Gauge("coursedeck_llm_circuit_open", "1 from the moment a model's circuit "
                     "breaker opens until a call to it succeeds again", ["model"])
TOOL_CALLS = Counter("coursedeck_tool_calls", "Tool calls by result as the model saw it",
                     ["tool", "outcome"])
TOOL_FAULTS = Counter("coursedeck_tool_faults", "Failures inside tool calls (some were "
                      "retried): tool_unavailable, schema_error, tool_error, tool_exception",
                      ["tool", "kind"])
GUARD_EVENTS = Counter("coursedeck_guard_events", "What the guardrails did",
                       ["check", "action"])
DONT_KNOW = Counter("coursedeck_dont_know_answers", "Answers that say the materials do not "
                    "cover the question (cached ones too), by source", ["source"])
REJECTED = Counter("coursedeck_rejected_requests", "Requests refused before the agent ran",
                   ["reason"])
# --- saturation ---------------------------------------------------------------------------
INFLIGHT = Gauge("coursedeck_http_inflight_requests", "Requests being served now")
JOB_QUEUE = Gauge("coursedeck_job_queue_length", "Jobs waiting for the worker")
JOBS_RUNNING = Gauge("coursedeck_jobs_running", "Jobs a worker has taken and not finished")
BUDGET_USED = Gauge("coursedeck_budget_used_ratio", "Share of today's budget spent, per key",
                    ["key"])
REDIS_UP = Gauge("coursedeck_redis_up", "1 if the last Redis check succeeded")
JOBS = Counter("coursedeck_jobs", "Finished jobs by status", ["status"])
JOB_SECONDS = Histogram("coursedeck_job_duration_seconds", "One job, all its questions",
                        buckets=SECONDS + (300, 600, 1200))

TOOL_FAULT_EVENTS = {"tool_unavailable", "schema_error", "tool_error", "tool_exception"}


# --- logs ---------------------------------------------------------------------------------

LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s trace=%(trace_id)s %(message)s"
_installed = False


def install_logging() -> None:
    """Every log record gets `trace_id` (from `current_trace`), so all lines of one request,
    ours and the libraries', can be found with `grep <trace_id>`."""
    global _installed
    if _installed:
        return
    base = logging.getLogRecordFactory()

    def factory(*args, **kwargs) -> logging.LogRecord:
        record = base(*args, **kwargs)
        record.trace_id = current_trace.get()
        return record

    logging.setLogRecordFactory(factory)
    _installed = True


# --- one request --------------------------------------------------------------------------

def breaker_changed(model: str, is_open: bool) -> None:
    """The circuit breaker's hook (`model` is an alias of llm.models)."""
    CIRCUIT_OPEN.labels(MODELS[model].model_id).set(int(is_open))


def outcome_of(status: int, reason: str | None = None) -> str:
    if reason:  # refused on purpose, even with 503 (a full job queue): not an error
        return "rejected"  # the guard, the rate limit, the budget, the action and job limits
    if status >= 500:
        return "error"
    if status == 429:
        return "rejected"
    if status >= 400:
        return "client_error"
    return "ok"


def says_unknown(ans) -> bool:
    """An "I don't know" answer, by the rule of the agent evals (`answer_unknown`): a finished
    answer with no citation that says the materials do not cover the question. A rising
    share means the search stopped finding what users ask about (an index or corpus
    problem), or users ask about something the corpus lacks."""
    return ans.stop_reason == "end_turn" and not ans.citations and bool(
        UNKNOWN_RE.search(ans.answer))


def observe_answer(ans, source: str) -> None:
    """Metrics of one answer (an `api.service.Answer`), from its trace."""
    ANSWERS.labels(source, ans.stop_reason, str(ans.cached).lower()).inc()
    if says_unknown(ans):
        DONT_KNOW.labels(source).inc()
    if ans.cached:  # no model call, no tool call: nothing else happened
        return
    if ans.degraded:
        DEGRADED.labels(ans.degraded["mode"]).inc()
    # tokens and dollars go to the model that made the answer (the fallback's, if it took
    # over); each call's latency and error to the model that made that call
    COST.labels(ans.model).inc(ans.cost_usd)
    for kind, n in (ans.usage or {}).items():
        if n:
            TOKENS.labels(ans.model, kind.removesuffix("_tokens")).inc(n)
    if (ans.timings or {}).get("ttft_s") is not None:
        TTFT_SECONDS.labels(source).observe(ans.timings["ttft_s"])
    primary = next((e["model"] for e in ans.trace if e.get("event") == "start"), ans.model)

    def model_of(e: dict) -> str:  # a call names its model only when it is a fallback
        return MODELS[e["model"]].model_id if "model" in e else primary

    for e in ans.trace:
        kind = e.get("event")
        if kind == "llm" and "latency_s" in e:
            LLM_SECONDS.labels(model_of(e)).observe(e["latency_s"])
        elif kind == "llm_error":
            LLM_ERRORS.labels(model_of(e), e.get("kind", "other")).inc()
        elif kind == "fallback":
            FALLBACKS.labels(model_of(e)).inc()
        elif kind == "tool_call":
            TOOL_CALLS.labels(e["tool"], "error" if e["is_error"] else "ok").inc()
            TOOL_SECONDS.labels(e["tool"]).observe(e.get("duration_s", 0.0))
        elif kind in TOOL_FAULT_EVENTS:
            TOOL_FAULTS.labels(e.get("tool", "?"), kind).inc()
        elif kind == "tool_ok":
            for stage, s in (e.get("timings") or {}).items():
                if stage in SEARCH_STAGES:
                    SEARCH_STAGE_SECONDS.labels(stage.removesuffix("_s")).observe(s)
        elif kind == "guard":
            GUARD_EVENTS.labels(e.get("check", "?"), e.get("action", "?")).inc()


def reject(reason: str) -> None:
    REJECTED.labels(reason).inc()


@dataclass
class RequestRecord:
    """What the middleware and the endpoint learn about one request. The endpoint and the
    auth dependency fill in `key`, `store`, `answer`, `reason`; the middleware (or, for a
    stream, the stream's producer) calls `finish` once."""

    trace_id: str
    route: str
    method: str
    started: float = field(default_factory=time.perf_counter)
    started_at: float = field(default_factory=time.time)
    key: object | None = None  # settings.ApiKey
    store: object | None = None  # store.Store, set once the key is known
    ttl_s: int = 7 * 24 * 3600  # of the saved trace
    answer: object | None = None  # service.Answer
    reason: str | None = None  # why it was rejected: guard, rate_limit, budget, ...
    error: str | None = None  # an exception type, or what failed
    deferred: bool = False  # a stream: finished by its producer, not by the middleware
    done: bool = False

    def finish(self, status: int, outcome: str | None = None) -> dict:
        """Record the metrics and return the trace record (to be saved)."""
        self.done = True
        duration = time.perf_counter() - self.started
        outcome = outcome or outcome_of(status, self.reason)
        if self.answer is not None and self.answer.stop_reason == "error":
            outcome = "error"
        elif self.answer is not None and self.answer.stop_reason == "degraded":
            outcome = "degraded"  # served, but without a model: not an error, not ok
        REQUESTS.labels(self.route, self.method, str(status), outcome).inc()
        REQUEST_SECONDS.labels(self.route).observe(duration)
        return trace_record(self, status, outcome, duration)


def trace_record(rec: RequestRecord, status: int, outcome: str, duration: float) -> dict:
    out = {"trace_id": rec.trace_id,
           "time": datetime.fromtimestamp(rec.started_at, UTC).isoformat(timespec="seconds"),
           "route": rec.route, "method": rec.method, "status": status, "outcome": outcome,
           "duration_s": round(duration, 4), "reason": rec.reason, "error": rec.error,
           "key_id": getattr(rec.key, "key_id", None), "key": getattr(rec.key, "name", None)}
    if rec.answer is not None:
        public = rec.answer.public()
        public.pop("tool_calls")  # also in the events, with durations
        out["answer"] = public
        out["events"] = rec.answer.trace
    return out


async def save_trace(store, record: dict, ttl_s: int) -> None:
    """Never fails the request: a trace that cannot be saved is logged and dropped."""
    try:
        await store.save_trace(record, ttl_s, INDEX_SIZE)
    except Exception as e:  # noqa: BLE001 - observability must not take the service down
        log.warning("trace %s not saved: %s", record.get("trace_id"), type(e).__name__)


async def gauge_loop(store, settings, every_s: float = 15.0) -> None:
    """Run in every process that exports metrics (api and worker). A gauge that a process
    exports but never sets reads 0: found in the alert drill, where the worker's
    never-refreshed `coursedeck_redis_up 0` made `min()` report Redis down."""
    while True:
        await refresh_gauges(store, settings)
        await asyncio.sleep(every_s)


async def refresh_gauges(store, settings) -> None:
    """Saturation gauges that live in Redis (the scrape itself cannot await)."""
    try:
        JOB_QUEUE.set(await store.queue_length())
        JOBS_RUNNING.set(await store.jobs_running())
        for key in settings.api_keys.values():
            spent = await store.spent_today(key.key_id)
            BUDGET_USED.labels(key.name).set(spent / settings.daily_budget_usd
                                             if settings.daily_budget_usd else 0.0)
        REDIS_UP.set(1)
    except Exception as e:  # noqa: BLE001 - Redis down is what this gauge reports
        REDIS_UP.set(0)
        log.warning("gauges not refreshed: %s", type(e).__name__)
