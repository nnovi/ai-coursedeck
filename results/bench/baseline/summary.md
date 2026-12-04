# Benchmark: baseline

110 requests (37 distinct questions x 3 runs, concurrency [1]), 0 failed. Client-side TTFT and end-to-end; stages from the server's timings.

| metric | p50 | p95 | p99 |
|---|---|---|---|
| ttft_s | 2.409 | 18.208 | 26.549 |
| e2e_s | 3.328 | 19.148 | 26.838 |

| run | TTFT p50 | e2e p50 |
|---|---|---|
| 1 | 12.863 | 13.47 |
| 2 | 2.024 | 2.82 |
| 3 | 1.852 | 2.525 |

| stage | mean s | p50 s |
|---|---|---|
| llm_s | 2.4421 | 2.254 |
| search_s | 5.1862 | 0.05 |
| lock_wait_s | 0.0 | 0.0 |
| init_s | 0.0 | 0.0 |
| embed_s | 0.0453 | 0.0 |
| vector_s | 0.0263 | 0.025 |
| bm25_s | 0.0032 | 0.002 |
| rerank_s | 5.1085 | 0.001 |
| load_s | 0.0 | 0.0 |

Tokens per request (mean): {'input_tokens': 4019.4, 'output_tokens': 333.0, 'cache_read_tokens': 7555.0, 'cache_write_tokens': 0.0}; steps 2.25; model cost $0.000644 per request, $0.644 per 1000. Stop reasons: {'end_turn': 110}. Unanswerable questions answered without citations: 12/24.

Cold requests (a fresh process, or the first model load; not in the statistics above):

- {'run': 'cold', 'id': 'r01', 'ttft_s': 13.8616, 'e2e_s': 14.3677, 'llm_s': 2.03, 'search_s': 12.279, 'init_s': 12.2348, 'load_s': 0.0, 'embed_s': 0.0001, 'rerank_s': 0.0003}
- {'run': 1, 'id': 'r02', 'ttft_s': 26.7968, 'e2e_s': 27.2217, 'llm_s': 1.9, 'search_s': 25.2701, 'init_s': 0.0, 'load_s': 5.3135, 'embed_s': 9.3363, 'rerank_s': 15.9109}
