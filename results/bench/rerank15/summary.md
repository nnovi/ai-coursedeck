# Benchmark: rerank15

110 requests (37 distinct questions x 3 runs, concurrency [1]), 0 failed. Client-side TTFT and end-to-end; stages from the server's timings.

| metric | p50 | p95 | p99 |
|---|---|---|---|
| ttft_s | 4.018 | 15.511 | 19.4 |
| e2e_s | 4.637 | 16.638 | 20.14 |

| run | TTFT p50 | e2e p50 |
|---|---|---|
| 1 | 8.648 | 9.099 |
| 2 | 2.524 | 3.533 |
| 3 | 1.909 | 2.4 |

| stage | mean s | p50 s |
|---|---|---|
| llm_s | 2.5405 | 2.225 |
| search_s | 3.9261 | 1.187 |
| lock_wait_s | 0.0 | 0.0 |
| init_s | 0.0 | 0.0 |
| embed_s | 0.0788 | 0.049 |
| vector_s | 0.0251 | 0.021 |
| bm25_s | 0.0026 | 0.002 |
| rerank_s | 3.817 | 1.065 |
| load_s | 0.0 | 0.0 |

Tokens per request (mean): {'input_tokens': 4089.9, 'output_tokens': 330.1, 'cache_read_tokens': 7707.3, 'cache_write_tokens': 0.0}; steps 2.3; model cost $0.000651 per request, $0.651 per 1000. Stop reasons: {'end_turn': 110}. Unanswerable questions answered without citations: 11/24.

Cold requests (a fresh process, or the first model load; not in the statistics above):

- {'run': 'cold', 'id': 'r01', 'ttft_s': 12.7849, 'e2e_s': 13.1105, 'llm_s': 1.822, 'search_s': 11.248, 'init_s': 11.2293, 'load_s': 0.0, 'embed_s': 0.0001, 'rerank_s': 0.0001}
- {'run': 1, 'id': 'r02', 'ttft_s': 17.5737, 'e2e_s': 18.2425, 'llm_s': 2.119, 'search_s': 16.0668, 'init_s': 0.0, 'load_s': 4.6398, 'embed_s': 6.9814, 'rerank_s': 9.0732}
