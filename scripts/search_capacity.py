"""Concurrent new searches with and without the rerank wait limit (REPORT §9.7). No model
call and no cost: the search alone, with the real index and models.

    docker compose run --rm --no-deps -v "$PWD/evals:/app/evals:ro" \
        -v "$PWD/scripts:/app/scripts:ro" --entrypoint python api scripts/search_capacity.py 6

Run it in a one-off container of the image, not in the running api: the local Qdrant
folder admits one process. Prints the warm-up, the first new search after it, then N
searches at once that no cache has seen, first waiting for the reranker as long as it
takes (the behaviour before the fix), then with RERANK_WAIT_S=2 (the image's setting).
"""

import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from coursedeck.agent import tools
from coursedeck.agent.tools import TIMINGS, SearchArgs

COLUMNS = ("total_s", "lock_wait_s", "embed_s", "rerank_wait_s", "rerank_s", "rerank_skipped")


def one(question: str) -> dict:
    t = time.perf_counter()
    out = tools.search_corpus(SearchArgs(query=question[:300], k=5))
    return {"total_s": round(time.perf_counter() - t, 2), **out[TIMINGS]}


def burst(label: str, questions: list[str], wait: float | None) -> None:
    tools.RERANK_WAIT_S = wait
    t = time.perf_counter()
    with ThreadPoolExecutor(len(questions)) as ex:
        rows = list(ex.map(one, questions))
    wall = time.perf_counter() - t
    totals = sorted(r["total_s"] for r in rows)
    skipped = sum(1 for r in rows if r.get("rerank_skipped"))
    print(f"\n{label}: {len(rows)} concurrent new searches, wall {wall:.1f} s; per search "
          f"min / median / max {totals[0]} / {totals[len(totals) // 2]} / {totals[-1]} s; "
          f"reranked {len(rows) - skipped}, without reranking {skipped}")
    print("| " + " | ".join(COLUMNS) + " |")
    print("|" + "---|" * len(COLUMNS))
    for r in rows:
        print("| " + " | ".join(str(r.get(c, "")) for c in COLUMNS) + " |")


def main() -> None:
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 6
    tools.WRITE_CACHES = False  # the measurement must not change the committed caches
    questions = [json.loads(line)["question"] for line in
                 Path("evals/answer_testset.jsonl").read_text(encoding="utf-8").splitlines()]
    t = time.perf_counter()
    print("warm-up:", tools.warm_up(), f"(wall {time.perf_counter() - t:.1f} s)")
    print("first new search after the warm-up:", one(questions[0] + " (after warm-up)"))
    # a suffix makes every query new to the embedding and rerank caches
    burst("before: wait for the reranker as long as it takes",
          [q + " (a)" for q in questions[1:n + 1]], None)
    burst("after: RERANK_WAIT_S=2", [q + " (b)" for q in questions[1:n + 1]], 2.0)


if __name__ == "__main__":
    main()
