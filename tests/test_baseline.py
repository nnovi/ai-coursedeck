import json

from coursedeck.llm.base import LLMResponse, Usage
from coursedeck.rag import baseline
from coursedeck.rag.answer import LLMCache
from coursedeck.rag.eval_answers import score_answer

ITEM = {"id": "r01", "category": "fact", "question": "What share is homework in 18.404J?",
        "answerable": True, "facts": [["35%", "35 %"]],
        "forbidden": ["25%"], "relevant_docs": ["d1"], "reference": "35%"}
UNANSWERABLE = {**ITEM, "id": "n01", "question": "Who taught 18.404J in 1975?",
                "answerable": False, "facts": [], "forbidden": []}


class ScriptedAdapter:
    def __init__(self, answers: list[str]):
        self.answers, self.requests = list(answers), []

    def complete(self, request):
        self.requests.append(request)
        return LLMResponse(json.dumps({"answer": self.answers.pop(0)}), "end_turn",
                           Usage(100, 20), 0.3)


def ans(text: str) -> dict:
    return baseline.as_answer("q", text, Usage(), 0.0, "haiku")


def test_a_right_fact_without_sources_passes_but_cites_nothing():
    s = score_answer(ITEM, ans("Homework is 35% of the grade."))
    assert s["pass"] and s["fact_recall"] == 1.0
    assert s["valid_citations"] is False and s["context_recall"] is False


def test_a_confident_wrong_value_fails():
    s = score_answer(ITEM, ans("Homework counts for 25%."))
    assert not s["pass"] and s["forbidden"]


def test_refusals_in_both_languages_are_abstentions():
    for text in ("I don't know.", "I don’t know.", "Не знаю."):
        assert ans(text)["status"] == "unknown_model"
        assert score_answer(UNANSWERABLE, ans(text))["pass"]
    assert ans("I think it is 35%, but I don't know for sure.")["status"] == "answered"


def test_replies_are_cached_and_the_question_goes_without_sources(tmp_path, monkeypatch):
    monkeypatch.setattr(baseline, "OUT", tmp_path / "out")
    monkeypatch.setattr(baseline, "read_jsonl", lambda path: [ITEM, UNANSWERABLE]
                        if path == baseline.TESTSET else [])
    cache = LLMCache(tmp_path / "llm.json")
    adapter = ScriptedAdapter(["35%.", "Не знаю."])
    res = baseline.run(["haiku"], cache, {"haiku": adapter})
    assert res["models"]["haiku"]["summary"]["pass_rate"] == 1.0
    sent = adapter.requests[0].messages[0].parts[0].text
    assert "Sources" not in sent and "<source" not in sent
    replay = baseline.run(["haiku"], LLMCache(tmp_path / "llm.json"), {"haiku": adapter})
    assert replay["models"]["haiku"]["summary"] == res["models"]["haiku"]["summary"]
    assert len(adapter.requests) == 2  # the replay made no call
