# Concurrent new searches (REPORT §9.7)

`scripts/search_capacity.py 6` in a one-off container of the image, 2026-12-13, with the
api and the worker idle on the same machine. Seconds.

warm-up: {'init_s': 17.84, 'embedder_s': 7.29, 'reranker_s': 2.67, 'total_s': 27.8} (wall 27.8 s)
first new search after the warm-up: {'total_s': 7.98, 'lock_wait_s': 0.0, 'init_s': 0.0, 'embed_s': 0.2965, 'vector_s': 0.0075, 'bm25_s': 0.0031, 'rerank_wait_s': 0.0, 'rerank_s': 7.6724}

before: wait for the reranker as long as it takes: 6 concurrent new searches, wall 43.5 s; per search min / median / max 7.85 / 29.19 / 43.52 s; reranked 6, without reranking 0
| total_s | lock_wait_s | embed_s | rerank_wait_s | rerank_s | rerank_skipped |
|---|---|---|---|---|---|
| 7.85 | 0.0 | 0.0886 | 0.0 | 7.7388 |  |
| 14.74 | 0.1364 | 0.2409 | 7.4466 | 6.8949 |  |
| 22.07 | 0.398 | 0.239 | 14.0821 | 7.3265 |  |
| 29.19 | 0.6565 | 0.2309 | 21.1343 | 7.1288 |  |
| 36.28 | 0.9343 | 0.2379 | 28.0106 | 7.086 |  |
| 43.52 | 1.1843 | 0.2284 | 34.8515 | 7.2453 |  |

after: RERANK_WAIT_S=2: 6 concurrent new searches, wall 7.5 s; per search min / median / max 2.31 / 3.01 / 7.5 s; reranked 1, without reranking 5
| total_s | lock_wait_s | embed_s | rerank_wait_s | rerank_s | rerank_skipped |
|---|---|---|---|---|---|
| 7.5 | 0.0 | 0.0823 | 0.0 | 7.4025 |  |
| 2.31 | 0.0947 | 0.2012 | 2.0001 |  | 1 |
| 2.52 | 0.3106 | 0.1991 | 2.0001 |  | 1 |
| 2.77 | 0.5261 | 0.2301 | 2.0001 |  | 1 |
| 3.01 | 0.7693 | 0.2247 | 2.0001 |  | 1 |
| 3.24 | 1.0175 | 0.1965 | 2.0001 |  | 1 |
