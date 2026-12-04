"""The benchmark's summary (no API involved)."""

from coursedeck.api.bench import compare, summarize


def row(run, ttft, e2e, rerank, cost=0.001, **kw):
    return {"id": f"q{e2e}", "lang": "en", "answerable": kw.pop("answerable", True),
            "status": 200, "run": run, "concurrency": 1, "ttft_s": ttft, "e2e_s": e2e,
            "stop_reason": "end_turn", "steps": 2, "cited": kw.pop("cited", 1),
            "cached": False, "cost_usd": cost,
            "usage": {"input_tokens": 3000, "output_tokens": 100},
            "timings": {"llm_s": 2.0, "search_s": rerank + 0.1, "rerank_s": rerank}, **kw}


def test_summary_separates_cold_requests_and_failures():
    rows = [row(1, 1.0, 2.0, 0.5), row(1, 3.0, 4.0, 1.5), row(2, 2.0, 3.0, 1.0),
            row(2, 2.0, 3.0, 1.0, answerable=False, cited=0),
            row("cold", 30.0, 40.0, 20.0),
            row(1, 9.0, 12.0, 9.0, timings={"load_s": 8.0, "rerank_s": 9.0}),  # model load
            {"id": "x", "status": 503, "run": 1, "e2e_s": 0.1, "error": "down"}]
    s = summarize(rows)
    assert s["requests"] == 4 and s["failed"] == 1 and s["runs"] == 2
    assert s["e2e_s"]["p50"] == 3.0 and s["ttft_s"]["p50"] == 2.0
    assert s["by_run"]["1"]["e2e_p50"] == 3.0
    assert s["stages_mean_s"]["rerank_s"] == 1.0  # the cold request is not averaged in
    assert s["llm_cost_per_1000_usd"] == 1.0
    assert s["unanswerable_without_citations"] == "1/1"
    assert [c["e2e_s"] for c in s["cold"]] == [40.0, 12.0]


def test_compare_shows_the_relative_change(tmp_path, monkeypatch):
    import json

    from coursedeck.api import bench

    monkeypatch.setattr(bench, "OUT", tmp_path)
    for label, rerank in (("before", 2.0), ("after", 1.0)):
        (tmp_path / label).mkdir()
        (tmp_path / label / "summary.json").write_text(json.dumps(summarize(
            [row(1, 1.0 + rerank, 2.0 + rerank, rerank)])))
    table = compare("before", "after")
    assert "| rerank_s mean | 2.0 | 1.0 | -50% |" in table
