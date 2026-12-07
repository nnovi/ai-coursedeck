"""CourseDeck HTTP API.

    uvicorn coursedeck.api.app:app            # or: docker compose up

Endpoints (all /v1 ones need an `X-API-Key` header):
- POST /v1/ask                     question -> answer with citations (JSON)
- POST /v1/ask/stream              the same as server-sent events: text deltas, tool calls,
                                   then `done` with the full answer
- POST /v1/actions/{id}/confirm    run an action the agent proposed (a deck draft)
- POST /v1/jobs                    a batch of questions in the background -> 202 + job_id
- GET  /v1/jobs/{id}               job status and results
- GET  /v1/usage                   today's spend and limits of this key
- GET  /health                     liveness and Redis

Shared clients are made once, in the lifespan: the AsyncAnthropic client, the Redis
connection pool, and one coursedeck-catalog MCP connection per staff group. Endpoints get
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
from redis.asyncio import Redis
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import TimeoutError as RedisTimeoutError

from coursedeck.agent.mcp_client import McpTools
from coursedeck.agent.runtime import ToolRuntime
from coursedeck.api.schemas import (
    ActionResult,
    AskRequest,
    AskResponse,
    ErrorBody,
    JobAccepted,
    JobRequest,
    JobStatus,
)
from coursedeck.api.service import AgentService, BudgetExceeded, injection_rules
from coursedeck.api.settings import ApiKey, Settings, digest
from coursedeck.api.store import Store, seconds_to_midnight_utc
from coursedeck.guard import logs as guard_logs

log = logging.getLogger("coursedeck.api")
ACTION_ID = r"^[A-Za-z0-9_-]{6,32}$"
JOB_ID = r"^[0-9a-f]{32}$"


# --- dependencies (tests override these) ---------------------------------------------------

def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_store(request: Request) -> Store:
    return Store(request.app.state.redis)


def get_llm(request: Request):
    return request.app.state.llm


def get_mcp(request: Request) -> dict:
    return request.app.state.mcp


def get_service(settings: Annotated[Settings, Depends(get_settings)],
                store: Annotated[Store, Depends(get_store)],
                llm: Annotated[object, Depends(get_llm)],
                mcp: Annotated[dict, Depends(get_mcp)]) -> AgentService:
    return AgentService(settings, store, llm, mcp)


async def api_key(settings: Annotated[Settings, Depends(get_settings)],
                  x_api_key: Annotated[str | None, Header()] = None) -> ApiKey:
    key = settings.api_keys.get(digest(x_api_key)) if x_api_key else None
    if key is None:
        raise HTTPException(401, "missing or unknown API key (header X-API-Key)")
    return key


async def rate_limited(key: Annotated[ApiKey, Depends(api_key)],
                       settings: Annotated[Settings, Depends(get_settings)],
                       store: Annotated[Store, Depends(get_store)]) -> ApiKey:
    allowed, retry_after = await store.hit(key.key_id, settings.rate_limit,
                                           settings.rate_window_s)
    if not allowed:
        raise HTTPException(429, f"rate limit: {settings.rate_limit} requests per "
                                 f"{settings.rate_window_s} s", {"Retry-After": str(retry_after)})
    return key


def check_input(question: str, trace: str, key: ApiKey) -> None:
    """The input guard, before the cache, the budget and the agent: a prompt-injection
    attempt gets 400 and never reaches the model."""
    rules = injection_rules(question)
    if rules:
        log.warning("blocked input trace=%s key=%s rules=%s", trace, key.key_id, rules)
        raise HTTPException(400, {"error": "blocked by the input guard: the request tries to "
                                           "change or reveal the assistant's instructions",
                                  "rules": rules})


def log_answer(trace: str, key: ApiKey, ans) -> None:
    """One line per answer. Only masked text: `ans.question` is what the model saw."""
    log.info("answer %s", json.dumps({
        "trace_id": trace, "key": key.key_id, "question": ans.question,
        "stop_reason": ans.stop_reason, "cached": ans.cached, "steps": ans.steps,
        "cost_usd": ans.cost_usd, "pii_masked": ans.pii_masked,
        "guard": [g.get("check") for g in ans.guard],
        "total_s": (ans.timings or {}).get("total_s")}, ensure_ascii=False))
    log.debug("trace %s %s", trace, json.dumps(ans.trace, ensure_ascii=False))


def budget_exhausted(settings: Settings) -> HTTPException:
    return HTTPException(429, f"daily budget of ${settings.daily_budget_usd:.2f} for this key "
                              "is used up; it resets at 00:00 UTC",
                         {"Retry-After": str(seconds_to_midnight_utc())})


Key = Annotated[ApiKey, Depends(rate_limited)]
Service = Annotated[AgentService, Depends(get_service)]


# --- app ----------------------------------------------------------------------------------

def create_app(settings: Settings | None = None) -> FastAPI:
    guard_logs.install()  # every log record of the process is masked when it is made

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if settings is None:
            load_dotenv()  # local runs; in Docker the variables come from compose
            logging.basicConfig(level=logging.INFO,
                                format="%(asctime)s %(levelname)s %(name)s %(message)s")
        s = settings or Settings.from_env()
        app.state.settings = s
        app.state.redis = Redis.from_url(s.redis_url, decode_responses=True)
        app.state.llm = anthropic.AsyncAnthropic(timeout=60.0, max_retries=2)
        app.state.mcp = {}
        with contextlib.ExitStack() as stack:
            if s.use_mcp:  # one server process per staff group: the group is the key's
                for group in sorted(s.groups):
                    app.state.mcp[group] = await asyncio.to_thread(
                        stack.enter_context, McpTools.stdio(group=group))
            try:
                yield
            finally:
                await app.state.llm.close()
                await app.state.redis.aclose()

    app = FastAPI(title="CourseDeck API", version="0.4.0", lifespan=lifespan,
                  responses={401: {"model": ErrorBody}, 429: {"model": ErrorBody}})

    @app.middleware("http")
    async def trace_id(request: Request, call_next):
        request.state.trace_id = uuid.uuid4().hex
        response = await call_next(request)
        response.headers["X-Trace-Id"] = request.state.trace_id
        return response

    @app.exception_handler(RedisConnectionError)
    @app.exception_handler(RedisTimeoutError)
    async def redis_down(request: Request, exc: Exception):
        log.error("redis unavailable: %s", exc)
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
        trace = request.state.trace_id
        check_input(body.question, trace, key)
        hit = await svc.cached(body.question, key)
        if hit is not None:
            log_answer(trace, key, hit)
            return AskResponse(trace_id=trace, **hit.public())
        try:
            reservation = await svc.reserve(key)
        except BudgetExceeded:
            raise budget_exhausted(svc.settings) from None
        ans = await svc.run(body.question, key, reservation)
        log_answer(trace, key, ans)
        if ans.stop_reason == "error":
            raise HTTPException(503, "the language model is unavailable; try again later",
                                {"Retry-After": "30"})
        return AskResponse(trace_id=trace, **ans.public())

    @app.post("/v1/ask/stream", response_class=StreamingResponse,
              responses={200: {"content": {"text/event-stream": {}}}})
    async def ask_stream(body: AskRequest, request: Request, key: Key, svc: Service):
        """Server-sent events: `text` (a delta of the model's text), `tool_call`,
        `tool_result`, `limit`, then `done` (the AskResponse) or `error`."""
        trace = request.state.trace_id
        check_input(body.question, trace, key)
        hit = await svc.cached(body.question, key)
        reservation = None
        if hit is None:  # checked before the stream starts, so it is a real 429
            try:
                reservation = await svc.reserve(key)
            except BudgetExceeded:
                raise budget_exhausted(svc.settings) from None
        queue: asyncio.Queue = asyncio.Queue()

        async def produce():
            try:
                if hit is not None:
                    await queue.put({"event": "text", "text": hit.answer})
                    ans = hit
                else:
                    ans = await svc.run(body.question, key, reservation, sink=queue.put)
                log_answer(trace, key, ans)
                done = AskResponse(trace_id=trace, **ans.public()).model_dump()
                await queue.put({"event": "done", **done})
            except Exception:
                log.exception("stream %s failed", trace)
                await queue.put({"event": "error", "detail": "internal error",
                                 "trace_id": trace})
            finally:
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
    async def confirm(action_id: Annotated[str, Path(pattern=ACTION_ID)], key: Key,
                      store: Annotated[Store, Depends(get_store)],
                      settings: Annotated[Settings, Depends(get_settings)]):
        """The human confirmation of an action the agent proposed: it runs only here, once,
        only for the key whose request proposed it, only for keys allowed to act, and at
        most ACTIONS_PER_DAY times a day per key."""
        if not settings.can_act(key):
            raise HTTPException(403, "this API key may not run actions")
        if not await store.count_action(key.key_id, settings.actions_per_day):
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
            raise HTTPException(502, f"the action failed: {out.content}")
        log.info("action %s by key=%s: %s %s", action_id, key.key_id, action["tool"],
                 out.data["status"])
        return ActionResult(action_id=action_id, tool=action["tool"],
                            status=out.data["status"], result=out.data)

    @app.post("/v1/jobs", status_code=202, response_model=JobAccepted)
    async def submit_job(body: JobRequest, request: Request, key: Key,
                         store: Annotated[Store, Depends(get_store)],
                         settings: Annotated[Settings, Depends(get_settings)]):
        for q in body.questions:  # the whole job is refused, before it is queued
            check_input(q, request.state.trace_id, key)
        job_id = uuid.uuid4().hex
        await store.create_job(job_id, key.key_id, body.questions, settings.job_ttl_s)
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
