"""Read stored request traces (the operator's view; a client uses GET /v1/traces/{id}).

    docker compose exec api python -m coursedeck.api.trace --errors      # latest failures
    docker compose exec api python -m coursedeck.api.trace --recent 20 --key teacher
    docker compose exec api python -m coursedeck.api.trace <trace_id>    # one request
    docker compose exec api python -m coursedeck.api.trace <trace_id> --json

A trace id comes from the `X-Trace-Id` header, an error body, a log line (`trace=...`), a
job result, or the list above. Redis is not published by compose, so this runs inside the
api container (REDIS_URL from its environment).
"""

import argparse
import asyncio
import json
import os
import sys

from redis.asyncio import Redis

from coursedeck.api.store import Store


def _args(d: dict, limit: int = 70) -> str:
    s = json.dumps(d, ensure_ascii=False)
    return s if len(s) <= limit else s[: limit - 1] + "…"


def describe(e: dict) -> str:
    """One trace event as one line."""
    kind = e.get("event")
    if kind == "start":
        return f"model {e['model']}, prompt {e['prompt']}"
    if kind == "llm":
        took = f", {e['latency_s']:.2f} s" if "latency_s" in e else ""
        ttft = f" (first token {e['ttft_s']:.2f} s)" if "ttft_s" in e else ""
        model = f" [{e['model']}]" if "model" in e else ""  # only a fallback model is named
        return (f"step {e['step']}{model}: {e['stop_reason']}, in {e.get('input_tokens', 0)} "
                f"+ cache {e.get('cache_read_tokens', 0)} / out {e.get('output_tokens', 0)} "
                f"tokens, ${e.get('cost_usd', 0):.6f}{took}{ttft}")
    if kind == "llm_error":
        model = f" [{e['model']}]" if "model" in e else ""
        opened = ", circuit opened" if e.get("circuit") else ""
        return f"step {e['step']}{model}: {e['error']}{opened}"
    if kind == "llm_skipped":
        return f"step {e['step']}: {e['model']} skipped ({e['reason']})"
    if kind == "fallback":
        return f"step {e['step']}: -> {e['model']}"
    if kind == "degraded":
        n = f", {e['passages']} passage(s)" if "passages" in e else ""
        return f"{e['mode']}{n}" + (f": {e['reason']}" if e.get("reason") else "")
    if kind == "tool_call":
        status = "ERROR" if e["is_error"] else "ok"
        return f"{e['tool']}({_args(e['args'])}) -> {status}, {e.get('duration_s', 0):.2f} s"
    if kind == "tool_ok":
        stages = ", ".join(f"{k.removesuffix('_s')} {v:.3f}"
                           for k, v in (e.get("timings") or {}).items() if v)
        return f"{e['tool']}: attempt {e['attempts']}" + (f"; {stages}" if stages else "")
    if kind == "tool_unavailable":
        return f"{e['tool']}: {e['reason']} (attempt {e['attempt']})"
    if kind == "guard":
        extra = e.get("rules") or e.get("found") or e.get("reason") or e.get("tool") or ""
        return f"{e.get('check')}: {e.get('action')} {extra}".rstrip()
    if kind == "limit":
        return f"{e['limit']} after {e['steps']} step(s), ${e['cost_usd']:.6f}"
    if kind == "stop":
        return (f"{e['stop_reason']} after {e['steps']} step(s), ${e['cost_usd']:.6f}, "
                f"{e['elapsed_s']} s")
    rest = {k: v for k, v in e.items() if k != "event"}
    return _args(rest, 100)


def render(t: dict) -> str:
    lines = [(f"trace {t['trace_id']}  {t['method']} {t['route']}  {t['status']} "
              f"{t['outcome']}  {t['duration_s']:.2f} s  {t['time']}  "
              f"key {t.get('key')} ({t.get('key_id')})")]
    if t.get("reason") or t.get("error"):
        lines.append(f"  reason: {t.get('reason') or '-'}   error: {t.get('error') or '-'}")
    a = t.get("answer")
    if a:
        lines.append(f"  question (masked): {a['question']}")
        lines.append(f"  answer: stop {a['stop_reason']}, {a['steps']} step(s), "
                     f"${a['cost_usd']:.6f}, cached {a['cached']}, "
                     f"citations {len(a['citations'])}, pii {a.get('pii_masked') or '-'}")
        if a.get("degraded"):
            lines.append("  degraded: " + ", ".join(f"{k} {v}"
                                                    for k, v in a["degraded"].items()))
        timings = a.get("timings") or {}
        if timings:
            lines.append("  time: " + ", ".join(
                f"{k} {v}" for k, v in timings.items()
                if k in ("total_s", "ttft_s", "llm_s", "tools_s", "search_s",
                         "lock_wait_s", "rerank_wait_s") and v))
    for i, e in enumerate(t.get("events") or [], 1):
        lines.append(f"  {i:>2}. {e.get('event', '?'):<17} {describe(e)}")
    return "\n".join(lines)


def summary(t: dict) -> str:
    a = t.get("answer") or {}
    what = a.get("stop_reason") or t.get("reason") or t.get("error") or ""
    return (f"{t['time']}  {t['trace_id']}  {t['status']} {t['outcome']:<12} "
            f"{t['duration_s']:>7.2f} s  {t['route']:<32} {what}")


async def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("trace_id", nargs="?")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--errors", nargs="?", const=10, type=int, metavar="N",
                   help="the latest N failed requests (outcome error)")
    g.add_argument("--recent", nargs="?", const=10, type=int, metavar="N")
    p.add_argument("--key", help="only requests of this key name (with --errors/--recent)")
    p.add_argument("--json", action="store_true", help="the raw stored record")
    a = p.parse_args(argv)
    if not a.trace_id and a.errors is None and a.recent is None:
        p.error("give a trace id, --errors or --recent")
    redis = Redis.from_url(os.environ.get("REDIS_URL", "redis://localhost:6379/0"),
                           decode_responses=True)
    store = Store(redis)
    try:
        if a.trace_id:
            t = await store.get_trace(a.trace_id)
            if t is None:
                print(f"no trace {a.trace_id} (wrong id, or older than TRACE_TTL_S)")
                return 1
            print(json.dumps(t, ensure_ascii=False, indent=1) if a.json else render(t))
            return 0
        n = a.errors or a.recent
        # with --key, look further back: the newest N of this key, not of everyone
        ids = await store.trace_ids(errors=a.errors is not None, n=n * 20 if a.key else n)
        found = [t for i in ids if (t := await store.get_trace(i)) is not None
                 and (a.key is None or t.get("key") == a.key)][:n]
        for t in found:
            print(summary(t))
        if not found:
            print("no traces")
        return 0
    finally:
        await redis.aclose()


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(asyncio.run(main()))
