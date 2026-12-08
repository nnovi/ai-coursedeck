"""Baseline without retrieval: what a chat model answers to the same test questions.

    python -m coursedeck.rag.baseline                    # haiku and sonnet, closed book
    python -m coursedeck.rag.baseline --models haiku

The course-project question "why not just ask a chat model?" gets a measured answer: the
37 questions of evals/answer_testset.jsonl go to the model with no sources
(prompts/rag/closed_book_v1.md), and are scored by the same deterministic checks as the RAG
answers (`eval_answers.score_answer`): the right abstention (8 questions are not answered by
the materials), all key facts, no value of a wrong course run or document. A closed-book
answer has no sources, so it can never cite one.

The prompt lets the model refuse, so the baseline is not set up to fail. The RAG numbers it
is compared with are the default answer prompt's (v2) from results/rag/answers.json.

Replies are cached in data/rag/index/llm.json like the RAG answers: a replay is free.
Results: results/rag/closed_book/ (answers per model, summary.json, closed_book.md).
"""

import argparse
import json
import re
import sys
from dataclasses import asdict
from pathlib import Path

from dotenv import load_dotenv

from coursedeck.llm.base import Adapter, LLMRequest, Message, TextPart, Usage
from coursedeck.llm.models import MODELS, Sampling, make_adapter
from coursedeck.rag.answer import DEFAULT_EFFORT, DEFAULT_PROMPT, MAX_TOKENS, PROMPTS, LLMCache
from coursedeck.rag.eval_answers import (
    RESULTS,
    TESTSET,
    aggregate,
    read_jsonl,
    score_answer,
    write_jsonl,
)

PROMPT = "closed_book_v1"
OUT = RESULTS / "closed_book"
SCHEMA = {"type": "object", "additionalProperties": False,
          "properties": {"answer": {"type": "string"}}, "required": ["answer"]}
REFUSAL_RE = re.compile(r"^\W*(i don.t know|не знаю)", re.IGNORECASE)
KEYS = ("pass_rate", "answered_when_answerable", "refused_when_unanswerable", "fact_recall",
        "forbidden_rate", "valid_citations", "cost_per_1000_usd")


class ClosedBook:
    def __init__(self, model: str, cache: LLMCache, adapter: Adapter | None = None,
                 effort: str | None = DEFAULT_EFFORT):
        self.spec, self.cache, self.effort = MODELS[model], cache, effort
        self.system = (PROMPTS / f"{PROMPT}.md").read_text(encoding="utf-8")
        self._adapter = adapter

    def answer(self, question: str) -> dict:
        key = LLMCache.key(self.spec.model_id, str(self.effort), self.system, question,
                           json.dumps(SCHEMA, sort_keys=True))
        if key not in self.cache.data:
            if self._adapter is None:
                self._adapter = make_adapter(self.spec, Sampling(effort=self.effort))
            resp = self._adapter.complete(LLMRequest(
                system=self.system, messages=[Message("user", [TextPart(question)])],
                schema=SCHEMA, max_tokens=MAX_TOKENS))
            self.cache.data[key] = {"model": self.spec.model_id, "prompt": PROMPT,
                                    "reply": json.loads(resp.text), "usage": asdict(resp.usage),
                                    "latency_s": round(resp.latency_s, 3)}
            self.cache.dirty = True
        e = self.cache.data[key]
        return as_answer(question, e["reply"]["answer"], Usage(**e["usage"]),
                         self.spec.cost(Usage(**e["usage"])), self.spec.alias)


def as_answer(question: str, text: str, usage: Usage, cost: float, model: str) -> dict:
    """The answer in the record format `score_answer` reads: one claim with the whole text,
    no sources (so no valid citation)."""
    text = text.strip()
    answered = bool(text) and not REFUSAL_RE.search(text)
    claims = [{"text": text, "sources": [], "quote": "", "quote_found": False,
               "valid_sources": False}] if answered else []
    return {"question": question, "status": "answered" if answered else "unknown_model",
            "claims": claims, "sources": [], "text": text, "model": model, "prompt": PROMPT,
            "usage": asdict(usage), "cost_usd": cost}


def run(models: list[str], cache: LLMCache | None = None,
        adapters: dict[str, Adapter] | None = None) -> dict:
    items = read_jsonl(TESTSET)
    cache = cache or LLMCache()
    out: dict = {"n_questions": len(items), "prompt": PROMPT, "models": {}}
    for m in models:
        cb = ClosedBook(m, cache, (adapters or {}).get(m))
        answers, scores = [], []
        for item in items:
            ans = {**cb.answer(item["question"]), "id": item["id"]}
            answers.append(ans)
            scores.append(score_answer(item, ans))
        cache.save()
        write_jsonl(OUT / f"answers_{m}.jsonl", answers)
        out["models"][m] = {"summary": aggregate(scores, answers), "per_question": scores}
    return out


def rag_reference(path: Path = RESULTS / "answers.json") -> dict | None:
    """The default RAG prompt's results from the last `eval_answers` run."""
    if not path.exists():
        return None
    return json.loads(path.read_text("utf-8"))["prompts"].get(DEFAULT_PROMPT)


def report(res: dict, rag: dict | None) -> str:
    models = list(res["models"])
    cols = ([f"RAG, prompt {DEFAULT_PROMPT} (haiku)"] if rag else []) + \
        [f"closed book ({m})" for m in models]
    sums = ([rag["summary"]] if rag else []) + [res["models"][m]["summary"] for m in models]
    lines = ["# Baseline without retrieval", "",
             (f"Generated by `python -m coursedeck.rag.baseline` on {res['n_questions']} "
              f"questions (`{TESTSET.as_posix()}`), prompt `prompts/rag/{PROMPT}.md`. Same "
              "deterministic checks as the RAG answers; the RAG column is from "
              "`results/rag/answers.json`."), "",
             "| metric | " + " | ".join(cols) + " |", "|---|" + "---|" * len(cols)]
    for k in KEYS:
        lines.append(f"| {k} | " + " | ".join("–" if s.get(k) is None else str(s[k])
                                              for s in sums) + " |")
    items = {i["id"]: i for i in read_jsonl(TESTSET)}
    rag_q = {s["id"]: s for s in rag["per_question"]} if rag else {}
    lines += ["", "## Per question", "",
              "| id | category | answerable | " + " | ".join(cols) + " |",
              "|---|---|---|" + "---|" * len(cols)]

    def cell(s: dict) -> str:
        return f"{'✓' if s['pass'] else '✗'} {s['status']}"

    for i, s0 in enumerate(res["models"][models[0]]["per_question"]):
        row = ([cell(rag_q[s0["id"]])] if s0["id"] in rag_q else (["–"] if rag else []))
        row += [cell(res["models"][m]["per_question"][i]) for m in models]
        lines.append(f"| {s0['id']} | {s0['category']} | {s0['answerable']} | "
                     + " | ".join(row) + " |")
    lines += ["", "## Wrong closed-book answers", ""]
    for m in models:
        answers = {a["id"]: a for a in read_jsonl(OUT / f"answers_{m}.jsonl")}
        wrong = [s for s in res["models"][m]["per_question"] if not s["pass"]]
        lines += [f"### {m}: {len(wrong)} of {res['n_questions']}", ""]
        for s in wrong:
            it = items[s["id"]]
            lines += [f"- **{s['id']}** {it['question']}",
                      f"  - reference: {it['reference']}",
                      f"  - answer: {answers[s['id']]['text'][:400]}"]
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--models", nargs="*", default=["haiku", "sonnet"], choices=list(MODELS))
    args = ap.parse_args()
    load_dotenv()
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
    res = run(args.models)
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "summary.json").write_text(json.dumps(res, ensure_ascii=False, indent=1) + "\n",
                                      encoding="utf-8", newline="\n")
    (OUT / "closed_book.md").write_text(report(res, rag_reference()), encoding="utf-8",
                                        newline="\n")
    for m, r in res["models"].items():
        print(f"{m}: " + ", ".join(f"{k}={r['summary'].get(k)}" for k in KEYS))
    print(f"-> {OUT / 'closed_book.md'}")


if __name__ == "__main__":
    main()
