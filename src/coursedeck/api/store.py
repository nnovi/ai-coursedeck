"""Redis state of the API: rate limits, daily budgets, the answer cache, pending actions and
background jobs, request traces. Every key is namespaced and carries a TTL, except the job
queues and the two trace indexes (kept at their newest 1000 ids).

Rate limit: a fixed window per API key. INCR and EXPIRE(NX) run in one MULTI/EXEC
transaction, so the counter never stays without a TTL (a crash between the two commands
cannot block a key forever), and the remaining TTL is the Retry-After.

Daily budget: per key and UTC day, in micro-dollars. A request *reserves* its maximum cost
before the agent runs (INCRBY), and returns what it did not spend afterwards (DECRBY). With
concurrent requests the total can therefore never pass the limit, which a check of the
spend so far would allow (N requests could all see the same remaining budget).

Jobs: `job:<id>` hashes, a queue list and a processing list per worker (LMOVE from one to
the other). A job that a crashed worker was running is still in its processing list, and
the worker moves it back to the queue when it starts again. The queue is bounded, in all
and per key (`jobs:active:<key_id>`, the key's queued and running jobs).
"""

import json
import time
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from redis.asyncio import Redis
from redis.exceptions import WatchError

MICRO = 1_000_000
MIN_RESERVE_USD = 0.002  # below this a request cannot even make one model call
QUEUE = "jobs:queue"
TRACES_RECENT, TRACES_ERRORS = "traces:recent", "traces:errors"


def seconds_to_midnight_utc(now: datetime | None = None) -> int:
    now = now or datetime.now(UTC)
    midnight = (now + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    return max(1, int((midnight - now).total_seconds()))


@dataclass
class Reservation:
    key: str  # the Redis budget key (of the day the reservation was made)
    micro: int

    @property
    def usd(self) -> float:
        return self.micro / MICRO


class Store:
    def __init__(self, redis: Redis):
        self.r = redis  # decode_responses=True

    # --- rate limit ---------------------------------------------------------------------

    async def hit(self, key_id: str, limit: int, window_s: int,
                  n: int = 1) -> tuple[bool, int]:
        """Count `n` requests (a job counts one per question); returns (allowed,
        retry_after_s). A refused hit is taken back: it does not use up the window."""
        k = f"rl:{key_id}:{window_s}"
        async with self.r.pipeline(transaction=True) as p:
            p.incrby(k, n)
            p.expire(k, window_s, nx=True)
            count, _ = await p.execute()
        if count <= limit:
            return True, 0
        await self.unhit(key_id, window_s, n)
        return False, max(1, await self.r.ttl(k))

    async def unhit(self, key_id: str, window_s: int, n: int = 1) -> None:
        await self.r.decrby(f"rl:{key_id}:{window_s}", n)

    # --- daily budget -------------------------------------------------------------------

    @staticmethod
    def _budget_key(key_id: str, now: datetime | None = None) -> str:
        return f"budget:{key_id}:{(now or datetime.now(UTC)):%Y-%m-%d}"

    async def reserve(self, key_id: str, max_usd: float, daily_usd: float,
                      now: datetime | None = None) -> Reservation | None:
        """Reserve up to `max_usd` of today's budget; None if not even MIN_RESERVE_USD is
        left. A partial reservation (the end of the budget) is allowed."""
        k = self._budget_key(key_id, now)
        want, limit = int(max_usd * MICRO), int(daily_usd * MICRO)
        async with self.r.pipeline(transaction=True) as p:
            p.incrby(k, want)
            p.expire(k, 2 * 86400)
            total, _ = await p.execute()
        over = total - limit
        if over <= 0:
            return Reservation(k, want)
        got = want - over
        if got < MIN_RESERVE_USD * MICRO:
            await self.r.decrby(k, want)
            return None
        await self.r.decrby(k, over)
        return Reservation(k, got)

    async def settle(self, res: Reservation, spent_usd: float) -> None:
        """Return the unspent part of a reservation."""
        unused = res.micro - min(res.micro, round(spent_usd * MICRO))
        if unused:
            await self.r.decrby(res.key, unused)

    async def spent_today(self, key_id: str) -> float:
        return int(await self.r.get(self._budget_key(key_id)) or 0) / MICRO

    # --- answer cache -------------------------------------------------------------------

    async def get_answer(self, cache_key: str) -> dict | None:
        raw = await self.r.get(f"answer:{cache_key}")
        return json.loads(raw) if raw else None

    async def set_answer(self, cache_key: str, value: dict, ttl_s: int) -> None:
        await self.r.set(f"answer:{cache_key}", json.dumps(value, ensure_ascii=False), ex=ttl_s)

    # --- pending actions ----------------------------------------------------------------

    async def add_pending(self, key_id: str, action_id: str, tool: str, args: dict,
                          ttl_s: int) -> None:
        await self.r.set(f"action:{key_id}:{action_id}",
                         json.dumps({"tool": tool, "args": args}, ensure_ascii=False), ex=ttl_s)

    @staticmethod
    def _actions_key(key_id: str) -> str:
        return f"actions:{key_id}:{datetime.now(UTC):%Y-%m-%d}"

    async def count_action(self, key_id: str, per_day: int) -> bool:
        """Count one confirmed action against today's limit; False (and nothing counted) if
        the limit is reached. INCR first, so two confirmations at once cannot both pass."""
        k = self._actions_key(key_id)
        async with self.r.pipeline(transaction=True) as p:
            p.incr(k)
            p.expire(k, 2 * 86400)
            n, _ = await p.execute()
        if n > per_day:
            await self.r.decr(k)
            return False
        return True

    async def uncount_action(self, key_id: str) -> None:
        await self.r.decr(self._actions_key(key_id))

    async def actions_today(self, key_id: str) -> int:
        return int(await self.r.get(self._actions_key(key_id)) or 0)

    async def take_pending(self, key_id: str, action_id: str) -> dict | None:
        """GETDEL: an action can be confirmed once, and only with the key that created it
        (the key id is part of the Redis key, so another key does not even see it)."""
        raw = await self.r.getdel(f"action:{key_id}:{action_id}")
        return json.loads(raw) if raw else None

    # --- jobs ---------------------------------------------------------------------------

    async def create_job(self, job_id: str, key_id: str, questions: list[str], ttl_s: int,
                         queue_max: int | None = None, per_key: int | None = None) -> str:
        """Queue a job unless the queue holds `queue_max` jobs ("queue_full") or the key
        has `per_key` jobs queued or running ("key_busy"); "ok" if queued. The checks and
        the push are one optimistic transaction (WATCH): two submissions at once cannot
        both take the last place. A key's active jobs are a set that the worker empties
        (finish_job); ids whose job has expired are dropped from it here."""
        now = time.time()
        k, active = f"job:{job_id}", f"jobs:active:{key_id}"
        async with self.r.pipeline(transaction=True) as p:
            while True:
                try:
                    await p.watch(QUEUE, active)
                    if queue_max is not None and await p.llen(QUEUE) >= queue_max:
                        return "queue_full"
                    ids = await p.smembers(active)
                    gone = [i for i in ids if not await p.exists(f"job:{i}")]
                    if per_key is not None and len(ids) - len(gone) >= per_key:
                        return "key_busy"
                    p.multi()
                    if gone:
                        p.srem(active, *gone)
                    p.hset(k, mapping={
                        "key_id": key_id, "status": "queued", "total": len(questions),
                        "done": 0, "questions": json.dumps(questions, ensure_ascii=False),
                        "results": "[]", "created": now, "updated": now})
                    p.expire(k, ttl_s)
                    p.sadd(active, job_id)
                    p.expire(active, ttl_s)
                    p.lpush(QUEUE, job_id)
                    await p.execute()
                    return "ok"
                except WatchError:  # another submission changed the queue: check again
                    continue

    async def get_job(self, job_id: str) -> dict | None:
        job = await self.r.hgetall(f"job:{job_id}")
        return job or None

    async def update_job(self, job_id: str, **fields) -> None:
        fields["updated"] = time.time()
        await self.r.hset(f"job:{job_id}", mapping={
            k: json.dumps(v, ensure_ascii=False) if isinstance(v, list | dict) else v
            for k, v in fields.items()})

    async def queue_length(self) -> int:
        return await self.r.llen(QUEUE)

    async def jobs_running(self) -> int:
        n = 0
        async for k in self.r.scan_iter(match="jobs:processing:*"):
            n += await self.r.llen(k)
        return n

    async def next_job(self, worker_id: str, timeout_s: float = 5.0) -> str | None:
        """Blocks up to `timeout_s`; the job id moves to this worker's processing list."""
        return await self.r.blmove(QUEUE, f"jobs:processing:{worker_id}", timeout_s,
                                   "RIGHT", "LEFT")

    async def finish_job(self, worker_id: str, job_id: str) -> None:
        """Off the worker's processing list, and off its key's active jobs (the key may
        queue another)."""
        key_id = await self.r.hget(f"job:{job_id}", "key_id")
        await self.r.lrem(f"jobs:processing:{worker_id}", 0, job_id)
        if key_id:
            await self.r.srem(f"jobs:active:{key_id}", job_id)

    # --- traces -------------------------------------------------------------------------

    async def save_trace(self, record: dict, ttl_s: int, index_size: int) -> None:
        """`trace:<id>` with a TTL, and the id in the indexes of recent and failed requests
        (sorted sets by time, trimmed to the newest `index_size`)."""
        trace_id, now = record["trace_id"], time.time()
        async with self.r.pipeline(transaction=True) as p:
            p.set(f"trace:{trace_id}", json.dumps(record, ensure_ascii=False, default=str),
                  ex=ttl_s)
            indexes = [TRACES_RECENT] + ([TRACES_ERRORS] if record["outcome"] == "error"
                                         else [])
            for index in indexes:
                p.zadd(index, {trace_id: now})
                p.zremrangebyrank(index, 0, -index_size - 1)
            await p.execute()

    async def get_trace(self, trace_id: str) -> dict | None:
        raw = await self.r.get(f"trace:{trace_id}")
        return json.loads(raw) if raw else None

    async def trace_ids(self, errors: bool = False, n: int = 10) -> list[str]:
        """Newest first. An id whose trace has expired is skipped by the reader."""
        return await self.r.zrevrange(TRACES_ERRORS if errors else TRACES_RECENT, 0, n - 1)

    async def recover(self, worker_id: str) -> list[str]:
        """Jobs this worker was running when it stopped go back to the queue (they are
        read-only work, so running one again is safe)."""
        moved = []
        while (job_id := await self.r.lmove(f"jobs:processing:{worker_id}", QUEUE,
                                            "RIGHT", "RIGHT")) is not None:
            moved.append(job_id)
        return moved
