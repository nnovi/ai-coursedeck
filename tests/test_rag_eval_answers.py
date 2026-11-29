from coursedeck.rag.eval_answers import (
    aggregate,
    calibration,
    check,
    claims_supported,
    cohen_kappa,
    found,
    score_answer,
)

ITEM = {"id": "q1", "category": "version_trap", "answerable": True,
        "facts": [["80%"], ["20%"]], "forbidden": ["25%"], "relevant_docs": ["f11"]}


def answer(status="answered", claims=None, sources=None):
    return {"status": status, "claims": claims or [], "sources": sources or [],
            "usage": {"input_tokens": 100, "output_tokens": 10, "cache_read_tokens": 0,
                      "cache_write_tokens": 0}, "cost_usd": 0.001}


def claim(text, sources=(1,), quote_found=True):
    return {"text": text, "sources": list(sources), "quote_found": quote_found,
            "valid_sources": True}


def test_found_is_case_and_space_insensitive():
    assert found("Homework  is 80 %", ["80 %"]) and found("FORTRAN", ["fortran"])
    assert not found("homework is 8%", ["80%"])


def test_score_correct_answer():
    ans = answer(claims=[claim("Homework 80%."), claim("Project 20%.")],
                 sources=[{"n": 1, "doc_id": "f11"}])
    s = score_answer(ITEM, ans)
    assert s["pass"] and s["fact_recall"] == 1.0 and s["cited_doc_precision"] == 1.0


def test_score_wrong_run_value_fails():
    ans = answer(claims=[claim("Homework 80%, project 20%, each set 25%.")],
                 sources=[{"n": 1, "doc_id": "f24"}])
    s = score_answer(ITEM, ans)
    assert s["forbidden"] and not s["pass"] and s["cited_doc_precision"] == 0.0
    assert s["context_recall"] is False


def test_refusals():
    refused = answer(status="unknown_model")
    assert not score_answer(ITEM, refused)["pass"]  # answerable but refused
    unanswerable = {**ITEM, "answerable": False, "facts": []}
    assert score_answer(unanswerable, refused)["pass"]
    assert not score_answer(unanswerable, answer(claims=[claim("x")]))["pass"]


def test_aggregate_rates():
    items = [ITEM, {**ITEM, "id": "q2", "answerable": False, "facts": []}]
    answers = [answer(claims=[claim("80% and 20%", quote_found=False)],
                      sources=[{"n": 1, "doc_id": "f11"}]), answer(status="unknown_retrieval")]
    scores = [score_answer(i, a) for i, a in zip(items, answers, strict=True)]
    agg = aggregate(scores, answers)
    assert agg["pass_rate"] == 1.0 and agg["quote_found"] == 0.0 and agg["gated"] == 1
    assert agg["cost_per_1000_usd"] == 1.0


def test_claims_supported_fills_missing_as_false():
    assert claims_supported({"claims": [{"n": 2, "supported": True}]}, 3) == [False, True, False]


def test_kappa():
    assert cohen_kappa(["a", "b", "a", "b"], ["a", "b", "a", "b"]) == 1.0
    assert cohen_kappa(["a", "a"], ["a", "a"]) is None  # single label class: undefined
    assert cohen_kappa(["a", "b", "b", "a"], ["a", "b", "a", "b"]) == 0.0


def test_calibration_counts_disagreements():
    labels = [{"label_id": "L1", "verdict": "correct", "claims_supported": [True]},
              {"label_id": "L2", "verdict": "incorrect", "claims_supported": [False]}]
    judged = {"L1": {"verdict": "correct", "claims_supported": [True]},
              "L2": {"verdict": "partial", "claims_supported": [False]}}
    cal = calibration(judged, labels)
    assert cal["verdict_accuracy"] == 0.5 and cal["claim_support_accuracy"] == 1.0
    assert cal["disagreements"] == {"incorrect->partial": 1}
    assert cal["disagreement_ids"] == ["L2"]


def test_check_fails_below_threshold(tmp_path):
    rules = tmp_path / "t.toml"
    rules.write_text("[v2]\npass_rate = 0.9\nforbidden_rate_max = 0.05\n"
                     "[judge]\nverdict_accuracy = 0.8\n")
    res = {"prompts": {"v2": {"summary": {"pass_rate": 0.85, "forbidden_rate": 0.0}}},
           "judge": {"calibration": {"verdict_accuracy": 0.9}}}
    assert check(res, rules) == ["[v2] pass_rate = 0.85 < 0.9"]
    res["prompts"]["v2"]["summary"]["forbidden_rate"] = 0.1
    res["judge"] = None
    failures = check(res, rules)
    assert "[v2] forbidden_rate = 0.1 > 0.05" in failures
    assert "[judge] verdict_accuracy: missing" in failures
