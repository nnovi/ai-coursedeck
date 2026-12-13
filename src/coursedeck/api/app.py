"""CourseDeck HTTP API.

    uvicorn coursedeck.api.app:app            # or: docker compose up

Endpoints (all /v1 ones need an `X-API-Key` header):
- POST /v1/ask                     question -> answer with citations (JSON)
- POST /v1/ask/stream              the same as server-sent events: text deltas, tool calls,
                                   then `done` with the full answer
- POST /v1/actions/{id}/confirm    run an action the agent proposed (a deck draft)
- POST /v1/jobs                    a batch of questions in the background -> 202 + job_id
- GET  /v1/jobs/{id}               job status and results
- GET  /v1/traces/{trace_id}       what one of this key's requests did, step by step
- GET  /v1/usage                   today's spend and limits of this key
- GET  /health                     liveness and Redis

Every response carries `X-Trace-Id`; errors also carry it in the body. Metrics for
Prometheus are served on METRICS_PORT, an internal port (see api/observability.py).

Shared clients are made once, in the lifespan: the AsyncAnthropic client, the Redis
connection pool, and one coursedeck-catalog MCP connection per staff group. The lifespan
also loads the search and its models (COURSEDECK_WARMUP), before the port opens. Endpoints get
them through dependencies, so tests replace the model with `app.dependency_overrides`
and never touch the network.
"""

import asyncio
import contextlib
import json
import logging
import uuid
from contextlib import asynccontextmanager
from typing import Annotated

import anthropic
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException, Path, Request
from fastapi.responses import JSONResponse, StreamingResponse
from prometheus_client import start_http_server
from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError
from starlette.exceptions import HTTPException as StarletteHTTPException

from coursedeck.agent.fallback import Breaker
from coursedeck.agent.mcp_client import McpTools
from coursedeck.agent.runtime import ToolRuntime
from coursedeck.api import observability as obs
from coursedeck.api.schemas import (
    ActionResult,
    AskRequest,
    AskResponse,
    ErrorBody,
    JobAccepted,
    JobRequest,
    JobStatus,
)
from coursedeck.api.service import (
    AgentService,
    BudgetExceeded,
    injection_rules,
    warm_up_search,
)
from coursedeck.api.settings import ApiKey, Settings, digest
from coursedeck.api.store import Store, seconds_to_midnight_utc
from coursedeck.guard import logs as guard_logs

log = logging.getLogger("coursedeck.api")
ACTION_ID = r"^[A-Za-z0-9_-]{6,32}$"
JOB_ID = TRACE_ID = r"^[0-9a-f]{32}$"


# --- dependencies (tests override these) ---------------------------------------------------

def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_store(request: Request) -> Store:
    return Store(request.app.state.redis)


def get_llm(request: Request):
    return request.app.state.llm


def get_mcp(request: Request) -> dict:
    return request.app.state.mcp


def get_breaker(request: Request) -> Breaker | None:
    return getattr(request.app.state, "breaker", None)


def get_service(settings: Annotated[Settings, Depends(get_settings)],
                store: Annotated[Store, Depends(get_store)],
                llm: Annotated[object, Depends(get_llm)],
                mcp: Annotated[dict, Depends(get_mcp)],
                breaker: Annotated[Breaker | None, Depends(get_breaker)]) -> AgentService:
    return AgentService(settings, store, llm, mcp, breaker)


def record(request: Request) -> obs.RequestRecord:
    return request.state.obs


async def api_key(request: Request, settings: Annotated[Settings, Depends(get_settings)],
                  x_api_key: Annotated[str | None, Header()] = None) -> ApiKey:
    key = settings.api_keys.get(digest(x_api_key)) if x_api_key else None
    if key is None:
        raise HTTPException(401, "missing or unknown API key (header X-API-Key)")
    record(request).key = key
    return key


async def count_requests(rec: obs.RequestRecord, key: ApiKey, settings: Settings,
                         store: Store, n: int = 1) -> None:
    """The rate limit: `n` requests of this key in the current window (a job is one per
    question), or 429 with Retry-After."""
    rec.store, rec.ttl_s = store, settings.trace_ttl_s  # from here on the trace is saved
    allowed, retry_after = await store.hit(key.key_id, settings.rate_limit,
                                           settings.rate_window_s, n)
    if not allowed:
        reject(rec, "rate_limit")
        raise HTTPException(429, f"rate limit: {settings.rate_limit} requests per "
                                 f"{settings.rate_window_s} s; a job counts one request per "
                                 "question", {"Retry-After": str(retry_after)})


async def rate_limited(request: Request, key: Annotated[ApiKey, Depends(api_key)],
                       settings: Annotated[Settings, Depends(get_settings)],
                       store: Annotated[Store, Depends(get_store)]) -> ApiKey:
    await count_requests(record(request), key, settings, store)
    return key


def reject(rec: obs.RequestRecord, reason: str) -> None:
    rec.reason = reason
    obs.reject(reason)


def check_input(question: str, rec: obs.RequestRecord, key: ApiKey) -> None:
    """The input guard, before the cache, the budget and the agent: a prompt-injection
    attempt gets 400 and never reaches the model."""
    rules = injection_rules(question)
    if rules:
        log.warning("blocked input key=%s rules=%s", key.key_id, rules)
        reject(rec, "guard")
        obs.GUARD_EVENTS.labels("injection_input", "blocked").inc()
        raise HTTPException(400, {"error": "blocked by the input guard: the request tries to "
                                           "change or reveal the assistant's instructions",
                                  "rules": rules})


def log_answer(key: ApiKey, ans) -> None:
    """One line per answer (the trace id is in the log format). Only masked text:
    `ans.question` is what the model saw."""
    log.info("answer %s", json.dumps({
        "key": key.key_id, "question": ans.question,
        "stop_reason": ans.stop_reason, "cached": ans.cached, "steps": ans.steps,
        "model": ans.model, "degraded": (ans.degraded or {}).get("mode"),
        "cost_usd": ans.cost_usd, "pii_masked": ans.pii_masked,
        "guard": [g.get("check") for g in ans.guard],
        "total_s": (ans.timings or {}).get("total_s")}, ensure_ascii=False))


def budget_exhausted(rec: obs.RequestRecord, settings: Settings) -> HTTPException:
    reject(rec, "budget")
    return HTTPException(429, f"daily budget of ${settings.daily_budget_usd:.2f} for this key "
                              "is used up; it resets at 00:00 UTC",
                         {"Retry-After": str(seconds_to_midnight_utc())})


async def finish(rec: obs.RequestRecord, status: int, outcome: str | None = None) -> None:
    """Metrics of the request, then its trace (only for the traced routes, once the key is
    known: a trace belongs to the key that made the request)."""
    trace = rec.finish(status, outcome)
    if rec.route in obs.TRACED_ROUTES and rec.store is not None and rec.key is not None:
        await obs.save_trace(rec.store, trace, rec.ttl_s)


Key = Annotated[ApiKey, Depends(rate_limited)]
Service = Annotated[AgentService, Depends(get_service)]


# --- app ----------------------------------------------------------------------------------

def create_app(settings: Settings | None = None) -> FastAPI:
    guard_logs.install()  # every log record of the process is masked when it is made
    obs.install_logging()  # ... and carries the trace id of its request

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if settings is None:
            load_dotenv()  # local runs; in Docker the variables come from compose
            logging.basicConfig(level=logging.INFO, format=obs.LOG_FORMAT)
        s = settings or Settings.from_env()
        app.state.settings = s
        app.state.redis = Redis.from_url(s.redis_url, decode_responses=True)
        app.state.llm = anthropic.AsyncAnthropic(timeout=60.0, max_retries=2)
        # one breaker for the process: every request learns from the failures of the others
        app.state.breaker = Breaker.for_settings(s, on_change=obs.breaker_changed)
        for m in (s.model, *s.fallback_models):
            obs.breaker_changed(m, False)  # the series exists (0) before anything fails
        app.state.mcp = {}
        if s.metrics_port:
            start_http_server(s.metrics_port)  # a daemon thread; internal port only
        if s.warm_up:  # the port opens after this: no request meets a cold search
            await warm_up_search()
        with contextlib.ExitStack() as stack:
            if s.use_mcp:  # one server process per staff group: the group is the key's
                for group in sorted(s.groups):
                    app.state.mcp[group] = await asyncio.to_thread(
                        stack.enter_context, McpTools.stdio(group=group))
            refresher = (asyncio.create_task(obs.gauge_loop(Store(app.state.redis), s))
                         if s.metrics_port else None)
            try:
                yield
            finally:
                if refresher is not None:
                    refresher.cancel()
                await app.state.llm.close()
                await app.state.redis.aclose()

    app = FastAPI(title="CourseDeck API", version="0.5.0", lifespan=lifespan,
                  responses={401: {"model": ErrorBody}, 429: {"model": ErrorBody}})

    @app.middleware("http")
    async def observe(request: Request, call_next):
        """Trace id, metrics and the trace of every request. An unexpected exception becomes
        a JSON 500 with the trace id (and a log line with the traceback), not a bare 500."""
        trace = uuid.uuid4().hex
        token = obs.current_trace.set(trace)
        rec = obs.RequestRecord(trace, route="unmatched", method=request.method)
        request.state.trace_id, request.state.obs = trace, rec
        obs.INFLIGHT.inc()
        try:
            response = await call_next(request)
        except Exception as e:
            log.exception("unhandled error in %s %s", request.method, request.url.path)
            rec.error = type(e).__name__
            response = JSONResponse({"detail": "internal error", "trace_id": trace},
                                    status_code=500)
        rec.route = getattr(request.scope.get("route"), "path", "unmatched")
        response.headers["X-Trace-Id"] = trace
        if not rec.deferred:  # a stream is finished by its producer
            obs.INFLIGHT.dec()
            await finish(rec, response.status_code)
        obs.current_trace.reset(token)
        return response

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request: Request, exc: StarletteHTTPException):
        return JSONResponse({"detail": exc.detail,
                             "trace_id": getattr(request.state, "trace_id", None)},
                            status_code=exc.status_code, headers=exc.headers)

    @app.exception_handler(RedisConnectionError)
    @app.exception_handler(RedisTimeoutError)
    async def redis_down(request: Request, exc: Exception):
        log.error("redis unavailable: %s", exc)
        if hasattr(request.state, "obs"):
            request.state.obs.error = type(exc).__name__
        return JSONResponse({"detail": "a backing service is unavailable; try again later",
                             "trace_id": getattr(request.state, "trace_id", None)},
                            status_code=503, headers={"Retry-After": "5"})

    @app.get("/health")
    async def health(store: Annotated[Store, Depends(get_store)]):
        try:
            await store.r.ping()
            return {"status": "ok", "redis": True, "jobs_queued": await store.queue_length()}
        except (RedisConnectionError, RedisTimeoutError):
            return JSONResponse({"status": "degraded", "redis": False}, status_code=503)

    @app.post("/v1/ask", response_model=AskResponse)
    async def ask(body: AskRequest, request: Request, key: Key, svc: Service):
        trace, rec = request.state.trace_id, record(request)
        check_input(body.question, rec, key)
        hit = await svc.cached(body.question, key)
        if hit is not None:
            rec.answer = hit
            obs.observe_answer(hit, "api")
            log_answer(key, hit)
            return AskResponse(trace_id=trace, **hit.public())
        try:
            reservation = await svc.reserve(key)
        except BudgetExceeded:
            raise budget_exhausted(rec, svc.settings) from None
        ans = await svc.run(body.question, key, reservation)
        rec.answer = ans
        obs.observe_answer(ans, "api")
        log_answer(key, ans)
        if ans.stop_reason == "error":  # no model answered and the search failed too
            rec.error = "llm_unavailable"
            raise HTTPException(503, "the language model is unavailable, and so is the search "
                                     "that would stand in for it; try again later",
                                {"Retry-After": "30"})
        return AskResponse(trace_id=trace, **ans.public())

    @app.post("/v1/ask/stream", response_class=StreamingResponse,
              responses={200: {"content": {"text/event-stream": {}}}})
    async def ask_stream(body: AskRequest, request: Request, key: Key, svc: Service):
        """Server-sent events: `text` (a delta of the model's text), `tool_call`,
        `tool_result`, `limit`, then `done` (the AskResponse) or `error`. Degradation adds
        `fallback` (the next model takes over; the text of the current step starts again)
        and `degraded` (no model: the passages follow as one `text`)."""
        trace, rec = request.state.trace_id, record(request)
        check_input(body.question, rec, key)
        hit = await svc.cached(body.question, key)
        reservation = None
        if hit is None:  # checked before the stream starts, so it is a real 429
            try:
                reservation = await svc.reserve(key)
            except BudgetExceeded:
                raise budget_exhausted(rec, svc.settings) from None
        queue: asyncio.Queue = asyncio.Queue()
        rec.deferred = True  # the request ends with the stream, not with the headers

        async def produce():
            obs.current_trace.set(trace)  # this task's log lines belong to the request
            outcome = "error"
            try:
                if hit is not None:
                    await queue.put({"event": "text", "text": hit.answer})
                    ans = hit
                else:
                    ans = await svc.run(body.question, key, reservation, sink=queue.put)
                rec.answer = ans
                obs.observe_answer(ans, "stream")
                log_answer(key, ans)
                done = AskResponse(trace_id=trace, **ans.public()).model_dump()
                await queue.put({"event": "done", **done})
                outcome = None  # from the answer: `error` if the model was unavailable
            except asyncio.CancelledError:
                outcome, rec.error = "cancelled", "client disconnected"
                raise
            except Exception as e:
                log.exception("stream failed")
                rec.error = type(e).__name__
                await queue.put({"event": "error", "detail": "internal error",
                                 "trace_id": trace})
            finally:
                obs.INFLIGHT.dec()
                await finish(rec, 200, outcome)
                await queue.put(None)

        async def events():
            task = asyncio.create_task(produce())
            try:
                while (event := await queue.get()) is not None:
                    name = event.pop("event")
                    yield f"event: {name}\ndata: {json.dumps(event, ensure_ascii=False)}\n\n"
            finally:  # the client went away: stop the agent (the budget is settled anyway)
                if not task.done():
                    task.cancel()

        return StreamingResponse(events(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache"})

    @app.post("/v1/actions/{action_id}/confirm", response_model=ActionResult)
    async def confirm(action_id: Annotated[str, Path(pattern=ACTION_ID)], request: Request,
                      key: Key, store: Annotated[Store, Depends(get_store)],
                      settings: Annotated[Settings, Depends(get_settings)]):
        """The human confirmation of an action the agent proposed: it runs only here, once,
        only for the key whose request proposed it, only for keys allowed to act, and at
        most ACTIONS_PER_DAY times a day per key."""
        rec = record(request)
        if not settings.can_act(key):
            reject(rec, "action_forbidden")
            raise HTTPException(403, "this API key may not run actions")
        if not await store.count_action(key.key_id, settings.actions_per_day):
            reject(rec, "action_limit")
            raise HTTPException(429, f"limit of {settings.actions_per_day} actions per day "
                                     "for this key; it resets at 00:00 UTC",
                                {"Retry-After": str(seconds_to_midnight_utc())})
        action = await store.take_pending(key.key_id, action_id)
        if action is None:
            await store.uncount_action(key.key_id)
            raise HTTPException(404, "no pending action with this id for this key (expired, "
                                     "already confirmed, or proposed for another key)")
        runtime = ToolRuntime(approver=lambda tool, args: True)
        out = await asyncio.to_thread(runtime.execute, action["tool"], action["args"])
        if out.is_error or out.data is None:
            await store.uncount_action(key.key_id)
            rec.error = "action_failed"
            raise HTTPException(502, f"the action failed: {out.content}")
        log.info("action %s by key=%s: %s %s", action_id, key.key_id, action["tool"],
                 out.data["status"])
        return ActionResult(action_id=action_id, tool=action["tool"],
                            status=out.data["status"], result=out.data)

    @app.post("/v1/jobs", status_code=202, response_model=JobAccepted)
    async def submit_job(body: JobRequest, request: Request,
                         key: Annotated[ApiKey, Depends(api_key)],
                         store: Annotated[Store, Depends(get_store)],
                         settings: Annotated[Settings, Depends(get_settings)]):
        """A batch in the background. It counts one request per question against the rate
        limit, and the queue is bounded: in all (503) and per key (429)."""
        rec, n = record(request), len(body.questions)
        await count_requests(rec, key, settings, store, n)
        for q in body.questions:  # the whole job is refused, before it is queued
            check_input(q, rec, key)
        job_id = uuid.uuid4().hex
        status = await store.create_job(job_id, key.key_id, body.questions, settings.job_ttl_s,
                                        settings.job_queue_max, settings.jobs_per_key)
        if status != "ok":  # not queued: the questions do not count against the rate limit
            await store.unhit(key.key_id, settings.rate_window_s, n)
        if status == "queue_full":
            reject(rec, "job_queue_full")
            raise HTTPException(503, f"the job queue is full ({settings.job_queue_max} jobs); "
                                     "try again later", {"Retry-After": "60"})
        if status == "key_busy":
            reject(rec, "jobs_per_key")
            raise HTTPException(429, f"this key already has {settings.jobs_per_key} jobs "
                                     "queued or running; wait for one to finish",
                                {"Retry-After": "60"})
        log.info("job %s queued: %d question(s)", job_id, n)
        url = f"/v1/jobs/{job_id}"
        return JSONResponse(JobAccepted(job_id=job_id, status="queued",
                                        status_url=url).model_dump(),
                            status_code=202, headers={"Location": url})

    @app.get("/v1/jobs/{job_id}", response_model=JobStatus)
    async def job_status(job_id: Annotated[str, Path(pattern=JOB_ID)],
                         key: Annotated[ApiKey, Depends(api_key)],
                         store: Annotated[Store, Depends(get_store)]):
        job = await store.get_job(job_id)
        if job is None or job["key_id"] != key.key_id:  # another key's job does not exist
            raise HTTPException(404, "no such job for this key")
        return JobStatus(job_id=job_id, status=job["status"], total=int(job["total"]),
                         done=int(job["done"]), results=json.loads(job["results"]),
                         error=job.get("error"), created=float(job["created"]),
                         updated=float(job["updated"]))

    @app.get("/v1/traces/{trace_id}")
    async def get_trace(trace_id: Annotated[str, Path(pattern=TRACE_ID)],
                        key: Annotated[ApiKey, Depends(api_key)],
                        store: Annotated[Store, Depends(get_store)]):
        """The stored trace of one request (or job question) of this key: the masked
        question, the model and tool calls with tokens, timings and errors, guard events,
        the HTTP outcome. Another key's trace does not exist for the caller."""
        trace = await store.get_trace(trace_id)
        if trace is None or trace.get("key_id") != key.key_id:
            raise HTTPException(404, "no such trace for this key (or it has expired)")
        return trace

    @app.get("/v1/usage")
    async def usage(key: Annotated[ApiKey, Depends(api_key)],
                    store: Annotated[Store, Depends(get_store)],
                    settings: Annotated[Settings, Depends(get_settings)]):
        spent = await store.spent_today(key.key_id)
        return {"key": key.name, "group": key.group, "spent_today_usd": round(spent, 6),
                "daily_budget_usd": settings.daily_budget_usd,
                "rate_limit": f"{settings.rate_limit} per {settings.rate_window_s} s",
                "can_act": settings.can_act(key),
                "actions_today": await store.actions_today(key.key_id),
                "actions_per_day": settings.actions_per_day}

    return app


app = create_app()
