"""Background-job worker: answers the questions of queued jobs.

    python -m coursedeck.api.worker          # the `worker` service in compose.yaml

Why a Redis queue and a separate worker, not FastAPI BackgroundTasks: a background task
lives in the API process, so a restart or a crash of the API loses every running and waiting
job, and long jobs compete with requests for the API's event loop and threads. Here:
- **API restart:** nothing is lost. Jobs are in Redis (append-only file on), and the worker
  keeps running.
- **Worker restart or crash:** the job it was running is still in its processing list. At
  start the worker moves it back to the queue, and the job resumes after the last answered
  question (results are saved after each question). Answering is read-only, so a question
  answered twice costs money but changes nothing.
- **Redis restart:** jobs survive through the AOF file in the `redis-data` volume.
"""

import asyncio
import contextlib
import json
import logging

import anthropic
from dotenv import load_dotenv
from redis.asyncio import Redis

from coursedeck.agent.mcp_client import McpTools
from coursedeck.api.service import AgentService, BudgetExceeded
from coursedeck.api.settings import Settings
from coursedeck.api.store import Store
from coursedeck.guard import logs as guard_logs

log = logging.getLogger("coursedeck.worker")


async def process(job_id: str, svc: AgentService) -> None:
    store, settings = svc.store, svc.settings
    job = await store.get_job(job_id)
    if job is None:  # expired
        return
    key = next((k for k in settings.api_keys.values() if k.key_id == job["key_id"]), None)
    if key is None:
        await store.update_job(job_id, status="failed",
                               error="the API key of this job is no longer configured")
        return
    questions = json.loads(job["questions"])
    results = json.loads(job["results"])
    await store.update_job(job_id, status="running")
    for question in questions[len(results):]:  # after a restart: resume where it stopped
        ans = await svc.cached(question, key)
        if ans is None:
            try:
                reservation = await svc.reserve(key)
            except BudgetExceeded:
                results.append({"question": question, "error": "daily budget exhausted"})
                await store.update_job(job_id, done=len(results), results=results)
                continue
            ans = await svc.run(question, key, reservation)
        item = ans.public()
        item.pop("tool_calls")
        results.append(item)
        await store.update_job(job_id, done=len(results), results=results)
    await store.update_job(job_id, status="done")


async def serve(svc: AgentService, stop: asyncio.Event) -> None:
    store, worker_id = svc.store, svc.settings.worker_id
    if moved := await store.recover(worker_id):
        log.warning("requeued %d unfinished job(s) of worker %s: %s", len(moved), worker_id,
                    moved)
    while not stop.is_set():
        job_id = await store.next_job(worker_id, timeout_s=2.0)
        if job_id is None:
            continue
        try:
            await process(job_id, svc)
        except Exception as e:
            log.exception("job %s failed", job_id)
            await store.update_job(job_id, status="failed", error=type(e).__name__)
        finally:
            await store.finish_job(worker_id, job_id)


async def main() -> None:
    load_dotenv()
    guard_logs.install()  # masks personal data in every log record
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    settings = Settings.from_env()
    redis = Redis.from_url(settings.redis_url, decode_responses=True)
    llm = anthropic.AsyncAnthropic(timeout=60.0, max_retries=2)
    with contextlib.ExitStack() as stack:
        mcp = {}
        if settings.use_mcp:
            for group in sorted(settings.groups):
                mcp[group] = await asyncio.to_thread(stack.enter_context,
                                                     McpTools.stdio(group=group))
        svc = AgentService(settings, Store(redis), llm, mcp)
        log.info("worker %s ready", settings.worker_id)
        try:
            await serve(svc, asyncio.Event())
        finally:
            await llm.close()
            await redis.aclose()


if __name__ == "__main__":
    with contextlib.suppress(KeyboardInterrupt):
        asyncio.run(main())
