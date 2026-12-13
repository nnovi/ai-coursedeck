"""Latency and cost benchmark of the running API, from the client's side.

    docker compose up -d                        # with ANSWER_CACHE_TTL_S=0 (see below)
    python -m coursedeck.api.bench --label baseline --runs 3
    python -m coursedeck.api.bench --label baseline --cold   # after `docker compose restart api`
    python -m coursedeck.api.bench --compare baseline rerank15

Every question of evals/answer_testset.jsonl (37 distinct questions, English and Ukrainian,
answerable and not) goes to `POST /v1/ask/stream`, one at a time unless --concurrency says
otherwise. Measured on the client:
- TTFT: until the first `text` event, the first token of the answer the user sees;
- end to end: until the `done` event.
From the `done` event: tokens, cost, stop reason and the server's seconds per stage (model
calls, search, and inside the search embedding, vector and BM25 search, reranking, waiting
for the search lock, the retriever's start and model loads).

The answer cache must be off (`ANSWER_CACHE_TTL_S=0`), or runs after the first would measure
Redis. The in-process caches of query embeddings and rerank scores stay on: they are part of
the service. A repeated search query in a later run is faster, so runs are also reported
separately.

`--cold` sends one question to a freshly started API: the models load inside that request.

Results: results/bench/<label>/requests.jsonl (one line per request, appended) and
summary.json / summary.md, recomputed from all lines of the label.
"""

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path

import httpx
import numpy as np
from dotenv import load_dotenv

TESTSET = Path("evals/answer_testset.jsonl")
OUT = Path("results/bench")
STAGES = ("llm_s", "search_s", "lock_wait_s", "init_s", "embed_s", "vector_s", "bm25_s",
          "rerank_wait_s", "rerank_s", "load_s")
TOKENS = ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")


def bench_key() -> str:
    """BENCH_API_KEY, else the first key of COURSEDECK_API_KEYS (never printed)."""
    key = os.environ.get("BENCH_API_KEY")
    if key:
        return key
    first = os.environ.get("COURSEDECK_API_KEYS", "").split(",")[0]
    if first.count(":") < 2:
        sys.exit("set BENCH_API_KEY or COURSEDECK_API_KEYS (name:group:key) in .env")
    return first.split(":", 2)[2]


def questions() -> list[dict]:
    return [json.loads(line) for line in TESTSET.open(encoding="utf-8") if line.strip()]


async def ask(client: httpx.AsyncClient, q: dict) -> dict:
    """One streamed question; retries after a 429 (rate limit) as a client would."""
    while True:
        t0 = time.perf_counter()
        ttft, done, error, event = None, None, None, None
        async with client.stream("POST", "/v1/ask/stream",
                                 json={"question": q["question"]}) as resp:
            if resp.status_code == 429:
                await resp.aread()
                await asyncio.sleep(int(resp.headers.get("Retry-After", "5")))
                continue
            if resp.status_code != 200:
                await resp.aread()
                return {"id": q["id"], "status": resp.status_code,
                        "error": resp.text[:300], "e2e_s": time.perf_counter() - t0}
            async for line in resp.aiter_lines():
                if line.startswith("event: "):
                    event = line[7:]
                    if event == "text" and ttft is None:
                        ttft = time.perf_counter() - t0
                elif line.startswith("data: ") and event in ("done", "error"):
                    payload = json.loads(line[6:])
                    done, error = (payload, None) if event == "done" else (None, payload)
        e2e = time.perf_counter() - t0
        out = {"id": q["id"], "lang": q["lang"], "answerable": q["answerable"], "status": 200,
               "ttft_s": round(ttft, 4) if ttft is not None else None, "e2e_s": round(e2e, 4),
               "trace_id": resp.headers.get("X-Trace-Id")}
        if error is not None:
            return {**out, "error": error}
        return {**out, "stop_reason": done["stop_reason"], "steps": done["steps"],
                "cited": len(done["citations"]), "cached": done["cached"],
                "cost_usd": done["cost_usd"], "usage": done.get("usage", {}),
                "timings": done.get("timings", {})}


async def run_label(url: str, label: str, runs: int, concurrency: int, cold: bool,
                    limit: int | None) -> None:
    items = questions()[:1] if cold else questions()[:limit]
    path = OUT / label / "requests.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    sem = asyncio.Semaphore(concurrency)
    async with httpx.AsyncClient(base_url=url, headers={"X-API-Key": bench_key()},
                                 timeout=300.0) as client:
        for run in range(1, runs + 1):
            async def one(q: dict, run: int = run) -> dict:
                async with sem:
                    res = await ask(client, q)
                res.update(run="cold" if cold else run, concurrency=concurrency)
                print(f"run {res['run']} {q['id']}: ttft {res.get('ttft_s')} s, "
                      f"e2e {res['e2e_s']:.2f} s, ${res.get('cost_usd', 0):.5f}, "
                      f"{res.get('stop_reason', res.get('error'))}", flush=True)
                return res
            results = await asyncio.gather(*(one(q) for q in items))
            with path.open("a", encoding="utf-8", newline="\n") as f:
                for r in results:
                    f.write(json.dumps(r, ensure_ascii=False) + "\n")
    write_summary(label)


# --- summary ------------------------------------------------------------------------------

def pct(values: list[float], p: float) -> float | None:
    """Percentile with linear interpolation; with n values, p99 is close to the maximum."""
    return round(float(np.percentile(values, p)), 3) if values else None


def is_cold(r: dict) -> bool:
    """A request that paid a one-time start cost: the first one of a fresh process, or the
    first one whose search needed a model that was not loaded yet (the first query missing
    from the embedding cache)."""
    t = r.get("timings") or {}
    return r.get("run") == "cold" or t.get("load_s", 0) > 0 or t.get("init_s", 0) > 1


def summarize(rows: list[dict]) -> dict:
    warm = [r for r in rows if not is_cold(r) and r["status"] == 200
            and "error" not in r and not r.get("cached")]
    cold = [r for r in rows if is_cold(r)]
    ttft = [r["ttft_s"] for r in warm if r["ttft_s"] is not None]
    e2e = [r["e2e_s"] for r in warm]
    stages = {s: [r["timings"].get(s, 0.0) for r in warm] for s in STAGES}
    tokens = {t: [r["usage"].get(t, 0) for r in warm] for t in TOKENS}
    cost = [r["cost_usd"] for r in warm]
    runs = sorted({r["run"] for r in warm})
    unanswerable = [r for r in warm if not r["answerable"]]
    return {
        "requests": len(warm), "failed": sum(r["status"] != 200 or "error" in r for r in rows),
        "distinct_questions": len({r["id"] for r in warm}), "runs": len(runs),
        "concurrency": sorted({r.get("concurrency", 1) for r in warm}),
        "ttft_s": {"p50": pct(ttft, 50), "p95": pct(ttft, 95), "p99": pct(ttft, 99)},
        "e2e_s": {"p50": pct(e2e, 50), "p95": pct(e2e, 95), "p99": pct(e2e, 99)},
        "by_run": {str(run): {"ttft_p50": pct([r["ttft_s"] for r in warm if r["run"] == run
                                               and r["ttft_s"] is not None], 50),
                              "e2e_p50": pct([r["e2e_s"] for r in warm if r["run"] == run], 50)}
                   for run in runs},
        "stages_mean_s": {s: round(float(np.mean(v)), 4) if v else None
                          for s, v in stages.items()},
        "stages_p50_s": {s: pct(v, 50) for s, v in stages.items()},
        "tokens_mean": {t: round(float(np.mean(v)), 1) if v else None
                        for t, v in tokens.items()},
        "steps_mean": round(float(np.mean([r["steps"] for r in warm])), 2) if warm else None,
        "cost_mean_usd": round(float(np.mean(cost)), 6) if cost else None,
        "llm_cost_per_1000_usd": round(float(np.mean(cost)) * 1000, 3) if cost else None,
        "stop_reasons": {s: sum(r["stop_reason"] == s for r in warm)
                         for s in sorted({r["stop_reason"] for r in warm})},
        "unanswerable_without_citations": (f"{sum(r['cited'] == 0 for r in unanswerable)}/"
                                           f"{len(unanswerable)}"),
        "cold": [{"run": r["run"], "id": r["id"], "ttft_s": r["ttft_s"], "e2e_s": r["e2e_s"], **{
            s: r.get("timings", {}).get(s) for s in ("llm_s", "search_s", "init_s",
                                                      "load_s", "embed_s", "rerank_s")}}
                 for r in cold],
    }


def markdown(label: str, s: dict) -> str:
    head = (f"{s['requests']} requests ({s['distinct_questions']} distinct questions x "
            f"{s['runs']} runs, concurrency {s['concurrency']}), {s['failed']} failed. "
            "Client-side TTFT and end-to-end; stages from the server's timings.")
    lines = [f"# Benchmark: {label}", "", head, "",
             "| metric | p50 | p95 | p99 |", "|---|---|---|---|"]
    for m in ("ttft_s", "e2e_s"):
        lines.append(f"| {m} | {s[m]['p50']} | {s[m]['p95']} | {s[m]['p99']} |")
    lines += ["", "| run | TTFT p50 | e2e p50 |", "|---|---|---|"]
    lines += [f"| {run} | {v['ttft_p50']} | {v['e2e_p50']} |" for run, v in s["by_run"].items()]
    lines += ["", "| stage | mean s | p50 s |", "|---|---|---|"]
    lines += [f"| {st} | {s['stages_mean_s'][st]} | {s['stages_p50_s'][st]} |" for st in STAGES]
    tail = (f"Tokens per request (mean): {s['tokens_mean']}; steps {s['steps_mean']}; "
            f"model cost ${s['cost_mean_usd']} per request, ${s['llm_cost_per_1000_usd']} "
            f"per 1000. Stop reasons: {s['stop_reasons']}. Unanswerable questions answered "
            f"without citations: {s['unanswerable_without_citations']}.")
    lines += ["", tail]
    if s["cold"]:
        lines += ["", ("Cold requests (a fresh process, or the first model load; not in the "
                       "statistics above):"), ""]
        lines += [f"- {c}" for c in s["cold"]]
    return "\n".join(lines) + "\n"


def write_summary(label: str) -> dict:
    rows = [json.loads(line) for line in (OUT / label / "requests.jsonl").open(encoding="utf-8")]
    s = summarize(rows)
    (OUT / label / "summary.json").write_text(json.dumps(s, indent=1), encoding="utf-8",
                                              newline="\n")
    (OUT / label / "summary.md").write_text(markdown(label, s), encoding="utf-8", newline="\n")
    print(markdown(label, s))
    return s


def compare(a: str, b: str) -> str:
    sa, sb = (json.loads((OUT / x / "summary.json").read_text("utf-8")) for x in (a, b))

    def row(name: str, va, vb) -> str:
        change = f"{(vb - va) / va:+.0%}" if va and vb is not None else "–"
        return f"| {name} | {va} | {vb} | {change} |"

    lines = [f"| metric | {a} | {b} | change |", "|---|---|---|---|"]
    for m in ("ttft_s", "e2e_s"):
        for p in ("p50", "p95", "p99"):
            lines.append(row(f"{m} {p}", sa[m][p], sb[m][p]))
    for st in ("llm_s", "search_s", "rerank_s", "embed_s"):
        lines.append(row(f"{st} mean", sa["stages_mean_s"][st], sb["stages_mean_s"][st]))
    for t in TOKENS:
        lines.append(row(f"{t} mean", sa["tokens_mean"][t], sb["tokens_mean"][t]))
    lines.append(row("model $ per 1000", sa["llm_cost_per_1000_usd"],
                     sb["llm_cost_per_1000_usd"]))
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--url", default="http://localhost:8000")
    ap.add_argument("--label", default="baseline")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--concurrency", type=int, default=1)
    ap.add_argument("--limit", type=int, help="only the first N questions")
    ap.add_argument("--cold", action="store_true", help="one question to a fresh API process")
    ap.add_argument("--summary", action="store_true", help="only recompute the summary")
    ap.add_argument("--compare", nargs=2, metavar=("BEFORE", "AFTER"))
    args = ap.parse_args()
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
    if args.compare:
        print(compare(*args.compare))
        return
    if args.summary:
        write_summary(args.label)
        return
    load_dotenv()
    asyncio.run(run_label(args.url, args.label, 1 if args.cold else args.runs,
                          args.concurrency, args.cold, args.limit))


if __name__ == "__main__":
    main()
