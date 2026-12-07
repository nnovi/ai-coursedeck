"""Answer quality of the RAG pipeline: deterministic metrics, LLM judge, judge calibration.

    python -m coursedeck.rag.eval_answers                 # answer + score with every prompt
    python -m coursedeck.rag.eval_answers --judge         # also run the LLM judge
    python -m coursedeck.rag.eval_answers --judge --check # CI: fail below evals/thresholds.toml
    python -m coursedeck.rag.eval_answers items           # write answers to label (labelling)

Testset: evals/answer_testset.jsonl. Each question says whether the materials answer it,
lists key facts (each a list of accepted spellings), forbidden strings (values of another
course run or a look-alike document), the relevant documents and a reference answer.

Deterministic metrics per answer (no model involved):
- abstention: answered exactly when the question is answerable;
- fact recall: share of key facts found in the answer's claims;
- forbidden: a value of the wrong run / document appears;
- quote_found: the claim's verbatim quote occurs in a cited source (grounding);
- valid citations, cited-document precision, context recall (a relevant document among the
  sources);
- pass: right abstention, all key facts, nothing forbidden.

LLM judge (prompts/judge/): a verdict (correct / partial / incorrect) per answered question
and `supported` per claim (faithfulness). Refusals are scored by rule (correct exactly when
the question is unanswerable), so the judge only sees answered questions. The judge's
agreement with the labels in evals/judge_labels.jsonl is its calibration.

Model replies (answers and judge) are cached in data/rag/index/llm.json: on unchanged inputs
the whole eval runs without API keys and without GPU (CI).
"""

import argparse
import json
import random
import sys
import tomllib
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from dotenv import load_dotenv

from coursedeck.llm.base import LLMRequest, Message, TextPart, Usage
from coursedeck.llm.models import MODELS, Sampling, make_adapter
from coursedeck.rag.answer import Answerer, LLMCache
from coursedeck.rag.index import Retriever

TESTSET = Path("evals/answer_testset.jsonl")
LABELS = Path("evals/judge_labels.jsonl")
ITEMS = Path("evals/labeling/items.jsonl")
THRESHOLDS = Path("evals/thresholds.toml")
RESULTS = Path("results/rag")
PROMPT_VERSIONS = ("v1", "v2", "v3")
JUDGE_MODEL, JUDGE_PROMPT, JUDGE_EFFORT = "haiku", "v3", "low"
VERDICTS = ("correct", "partial", "incorrect")

JUDGE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "rationale": {"type": "string"},
        "claims": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "properties": {"n": {"type": "integer"}, "supported": {"type": "boolean"}},
            "required": ["n", "supported"]}},
        "verdict": {"type": "string", "enum": list(VERDICTS)},
    },
    "required": ["rationale", "claims", "verdict"],
}


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows),
                    encoding="utf-8", newline="\n")


def _norm(text: str) -> str:
    return " ".join(text.casefold().replace(" ", " ").split())


def found(text: str, alternatives: list[str]) -> bool:
    t = _norm(text)
    return any(_norm(a) in t for a in alternatives)


def score_answer(item: dict, ans: dict) -> dict:
    answered = ans["status"] == "answered"
    claims = ans["claims"] if answered else []
    text = " ".join(c["text"] for c in claims)
    out = {"id": item["id"], "category": item["category"], "answerable": item["answerable"],
           "status": ans["status"], "abstention_ok": answered == item["answerable"]}
    by_n = {s["n"]: s["doc_id"] for s in ans["sources"]}
    relevant = set(item["relevant_docs"])
    if item["answerable"]:
        out["context_recall"] = any(d in relevant for d in by_n.values())
    if answered:
        out["fact_recall"] = (sum(found(text, f) for f in item["facts"]) / len(item["facts"])
                              if item["facts"] else None)
        out["forbidden"] = any(found(text, [f]) for f in item["forbidden"])
        out["quote_found"] = sum(c["quote_found"] for c in claims) / len(claims)
        out["valid_citations"] = all(c["valid_sources"] for c in claims)
        cited = {by_n[n] for c in claims for n in c["sources"] if n in by_n}
        if relevant and cited:
            out["cited_doc_precision"] = len(cited & relevant) / len(cited)
    out["pass"] = (out["abstention_ok"] and not out.get("forbidden", False)
                   and (not answered or out.get("fact_recall") in (None, 1.0)))
    return out


def mean(values) -> float | None:
    vals = [float(v) for v in values if v is not None]
    return round(sum(vals) / len(vals), 3) if vals else None


def aggregate(scores: list[dict], answers: list[dict]) -> dict:
    answerable = [s for s in scores if s["answerable"]]
    unanswerable = [s for s in scores if not s["answerable"]]
    usage = sum((Usage(**a["usage"]) for a in answers), Usage())
    n = len(scores)
    agg = {
        "n": n,
        "pass_rate": mean(s["pass"] for s in scores),
        "answered_when_answerable": mean(s["status"] == "answered" for s in answerable),
        "refused_when_unanswerable": mean(s["status"] != "answered" for s in unanswerable),
        "fact_recall": mean(s.get("fact_recall") for s in answerable),
        "forbidden_rate": mean(s.get("forbidden") for s in scores if "forbidden" in s),
        "quote_found": mean(s.get("quote_found") for s in scores),
        "valid_citations": mean(s.get("valid_citations") for s in scores
                                if "valid_citations" in s),
        "cited_doc_precision": mean(s.get("cited_doc_precision") for s in scores),
        "context_recall": mean(s.get("context_recall") for s in answerable),
        "cost_per_1000_usd": round(sum(a["cost_usd"] for a in answers) / n * 1000, 2),
        "input_tokens_mean": round(usage.prompt_tokens / n),
        "output_tokens_mean": round(usage.output_tokens / n),
        "gated": sum(a["status"] == "unknown_retrieval" for a in answers),
    }
    judged = [s for s in scores if "judge_verdict" in s]
    if judged:
        agg["judge_correct"] = mean(s["judge_verdict"] == "correct" for s in judged)
        agg["judge_correct_or_partial"] = mean(s["judge_verdict"] != "incorrect" for s in judged)
        agg["judge_faithfulness"] = mean(s.get("judge_faithfulness") for s in judged)
    return agg


# --- judge ---------------------------------------------------------------------------------

def judge_message(item: dict, ans: dict, chunks: dict[str, dict]) -> str:
    claims = "\n".join(f"{i}. {c['text']} [sources: {', '.join(map(str, c['sources']))}]"
                       for i, c in enumerate(ans["claims"], 1))
    cited = sorted({n for c in ans["claims"] for n in c["sources"]})
    by_n = {s["n"]: s for s in ans["sources"]}
    sources = "\n\n".join(
        f'<source n="{n}">\n{by_n[n]["label"]}\n\n{chunks[by_n[n]["chunk_id"]]["text"]}\n</source>'
        for n in cited if n in by_n)
    return (f"Question: {item['question']}\n"
            f"The materials {'contain' if item['answerable'] else 'do NOT contain'} the answer.\n"
            f"Reference answer: {item['reference']}\n\n"
            f"System answer (claims):\n{claims}\n\nCited sources:\n\n{sources}")


class Judge:
    def __init__(self, model: str = JUDGE_MODEL, prompt: str = JUDGE_PROMPT,
                 effort: str | None = JUDGE_EFFORT, cache: LLMCache | None = None,
                 system: str | None = None):
        self.spec = MODELS[model]
        self.system = system or Path(f"prompts/judge/{prompt}.md").read_text(encoding="utf-8")
        self.prompt, self.effort = prompt, effort
        self.cache = cache or LLMCache()
        self._adapter = None

    def __call__(self, user: str) -> tuple[dict, float]:
        key = LLMCache.key(self.spec.model_id, str(self.effort), self.system, user)
        if key not in self.cache.data:
            if self._adapter is None:
                self._adapter = make_adapter(self.spec, Sampling(effort=self.effort))
            resp = self._adapter.complete(LLMRequest(
                system=self.system, messages=[Message("user", [TextPart(user)])],
                schema=JUDGE_SCHEMA, max_tokens=3000))
            self.cache.data[key] = {"model": self.spec.model_id, "prompt": f"judge/{self.prompt}",
                                    "reply": json.loads(resp.text), "usage": asdict(resp.usage),
                                    "latency_s": round(resp.latency_s, 3)}
            self.cache.dirty = True
        e = self.cache.data[key]
        return e["reply"], self.spec.cost(Usage(**e["usage"]))


def claims_supported(reply: dict, n_claims: int) -> list[bool]:
    by_n = {c["n"]: c["supported"] for c in reply.get("claims", [])}
    return [bool(by_n.get(i, False)) for i in range(1, n_claims + 1)]


# --- calibration ---------------------------------------------------------------------------

def cohen_kappa(a: list[str], b: list[str]) -> float | None:
    n = len(a)
    if not n or len(set(b)) < 2:  # undefined when the labels have a single class
        return None
    po = sum(x == y for x, y in zip(a, b, strict=True)) / n
    ca, cb = Counter(a), Counter(b)
    pe = sum(ca[k] * cb[k] for k in set(a) | set(b)) / n / n
    return round((po - pe) / (1 - pe), 3) if pe < 1 else 1.0


def calibration(judged: dict[str, dict], labels: list[dict]) -> dict:
    """Agreement of the judge with the labels on the items both have."""
    pairs = [(judged[lab["label_id"]], lab) for lab in labels if lab["label_id"] in judged]
    if not pairs:
        return {}
    jv = [j["verdict"] for j, _ in pairs]
    lv = [lab["verdict"] for _, lab in pairs]
    claim_pairs = [(x, y) for j, lab in pairs
                   for x, y in zip(j["claims_supported"], lab["claims_supported"], strict=False)]
    binary = [(x == "correct", y == "correct") for x, y in zip(jv, lv, strict=True)]
    confusion = Counter(f"{y}->{x}" for x, y in zip(jv, lv, strict=True) if x != y)
    return {
        "n_items": len(pairs),
        "n_human_reviewed": sum(bool(lab.get("human_reviewed")) for _, lab in pairs),
        "verdict_accuracy": mean(x == y for x, y in zip(jv, lv, strict=True)),
        "verdict_kappa": cohen_kappa(jv, lv),
        "correct_vs_not_accuracy": mean(x == y for x, y in binary),
        "n_claims": len(claim_pairs),
        "claim_support_accuracy": mean(x == y for x, y in claim_pairs),
        "claim_unsupported_recall": mean(x == y for x, y in claim_pairs if not y),
        "disagreements": dict(confusion),
        "disagreement_ids": sorted(lab["label_id"] for j, lab in pairs
                                   if j["verdict"] != lab["verdict"]),
        "labels_verdicts": dict(Counter(lv)),
        "judge_verdicts": dict(Counter(jv)),
    }


# --- run -----------------------------------------------------------------------------------

def run(prompts=PROMPT_VERSIONS, with_judge: bool = False) -> dict:
    items = read_jsonl(TESTSET)
    retriever = Retriever("structure")
    chunks = {c["chunk_id"]: c for c in retriever.chunks}
    cache = LLMCache()
    judge = Judge(cache=cache) if with_judge else None
    out: dict = {"n_questions": len(items), "prompts": {}, "judge": None}
    for version in prompts:
        answerer = Answerer(retriever, prompt=version, cache=cache)
        answers, scores = [], []
        for item in items:
            ans = answerer.answer(item["question"]).to_dict()
            ans["id"] = item["id"]
            s = score_answer(item, ans)
            if judge and ans["status"] == "answered":
                reply, cost = judge(judge_message(item, ans, chunks))
                sup = claims_supported(reply, len(ans["claims"]))
                s.update(judge_verdict=reply["verdict"], judge_rationale=reply["rationale"],
                         judge_faithfulness=sum(sup) / len(sup), judge_cost_usd=cost)
            elif judge:  # refusal: by rule
                s["judge_verdict"] = "incorrect" if item["answerable"] else "correct"
            answers.append(ans)
            scores.append(s)
        answerer.save_caches()
        write_jsonl(RESULTS / f"answers_{version}.jsonl", answers)
        out["prompts"][version] = {"summary": aggregate(scores, answers), "per_question": scores,
                                   "by_category": by_category(scores)}
        print(f"{version}: " + ", ".join(f"{k}={v}" for k, v in
                                          out["prompts"][version]["summary"].items()))
    if judge:
        out["judge"] = {"model": judge.spec.alias, "prompt": judge.prompt,
                        "calibration": calibrate(judge)}
        cache.save()
        print("judge calibration:", out["judge"]["calibration"])
    return out


def calibrate(judge: "Judge") -> dict:
    """Run the judge on the labelled items (evals/labeling/items.jsonl) and compare with the
    labels: overall, on real answers and on the perturbed control answers."""
    items = read_jsonl(ITEMS)
    labels = read_jsonl(LABELS)
    judged = {}
    for item in items:
        reply, _ = judge(item["judge_message"])
        judged[item["label_id"]] = {"verdict": reply["verdict"],
                                    "claims_supported": claims_supported(reply,
                                                                         len(item["claims"]))}
    kind = {i["label_id"]: i["kind"] for i in items}
    res = calibration(judged, labels)
    subsets = {
        "real": [lab for lab in labels if kind.get(lab["label_id"]) == "real"],
        "perturbed": [lab for lab in labels if kind.get(lab["label_id"], "real") != "real"],
        "human_reviewed": [lab for lab in labels if lab.get("human_reviewed")],
    }
    for name, subset in subsets.items():
        sub = calibration(judged, subset)
        if sub:
            res[name] = {k: sub[k] for k in ("n_items", "verdict_accuracy", "verdict_kappa",
                                             "claim_support_accuracy")}
    return res


def by_category(scores: list[dict]) -> dict:
    cats: dict[str, list] = {}
    for s in scores:
        cats.setdefault(s["category"], []).append(s)
    return {c: {"n": len(v), "pass_rate": mean(s["pass"] for s in v)} for c, v in cats.items()}


def labeling_items(seed: int = 7) -> list[dict]:
    """The items to label: every answered question of every prompt version, plus the
    perturbed control answers of evals/labeling/perturbations.jsonl (a real answer with a
    planted error: a value of another course run, a look-alike document, an unsupported
    detail, a missing key fact, an answer to an unanswerable question). Real answers are
    almost all correct, so without the controls a judge that always says "correct" would
    look perfect. Items are shuffled and get opaque ids (L001...), so labellers cannot tell
    real from planted answers. Needs results/rag/answers_<version>.jsonl."""
    items = {i["id"]: i for i in read_jsonl(TESTSET)}
    chunks = {c["chunk_id"]: c for c in Retriever("structure").chunks}
    answers = {f"{v}:{a['id']}": a for v in PROMPT_VERSIONS
               for a in read_jsonl(RESULTS / f"answers_{v}.jsonl")}
    rows = []

    def row(source: str, kind: str, item: dict, ans: dict, expected: dict | None = None):
        rows.append({"source": source, "kind": kind, "question": item["question"],
                     "claims": [{"n": i, "text": c["text"], "sources": c["sources"]}
                                for i, c in enumerate(ans["claims"], 1)],
                     "judge_message": judge_message(item, ans, chunks),
                     **({"expected": expected} if expected else {})})

    for key, ans in answers.items():
        if ans["status"] == "answered":
            row(key, "real", items[ans["id"]], ans)
    for p in read_jsonl(ITEMS.parent / "perturbations.jsonl"):
        base = answers[p["base"]]
        row(f"pert:{p['id']}", f"perturbed: {p['kind']}", items[base["id"]],
            {**base, "claims": p["claims"]}, p["expected"])
    random.Random(seed).shuffle(rows)
    return [{"label_id": f"L{i:03d}", **r} for i, r in enumerate(rows, 1)]


def prelabel(model: str, effort: str = "high") -> Path:
    """One independent labelling pass by a stronger model, following evals/LABELING.md, on
    the blind items (label id + judge message only). Writes evals/labeling/pass_<model>.jsonl
    (a draft: final labels are adjudicated and reviewed, see LABELING.md)."""
    guide = Path("evals/LABELING.md").read_text(encoding="utf-8")
    labeller = Judge(model=model, effort=effort, system=guide, prompt="labeling")
    rows = []
    for item in read_jsonl(ITEMS):
        reply, _ = labeller(item["judge_message"])
        rows.append({"label_id": item["label_id"], "verdict": reply["verdict"],
                     "claims_supported": claims_supported(reply, len(item["claims"])),
                     "note": reply["rationale"], "labeller": f"{model} (effort {effort})"})
        labeller.cache.save()
    out = ITEMS.parent / f"pass_{model}.jsonl"
    write_jsonl(out, rows)
    print(f"{len(rows)} labels -> {out}")
    return out


def merge_labels(passes=("sonnet", "opus")) -> list[dict]:
    """Final labels: where the independent passes agree, their label; where they disagree,
    the adjudicated label (evals/labeling/adjudicated.jsonl). Labels a person already
    reviewed in evals/judge_labels.jsonl are kept as they are."""
    runs = [{r["label_id"]: r for r in read_jsonl(ITEMS.parent / f"pass_{p}.jsonl")}
            for p in passes]
    adjudicated = {r["label_id"]: r for r in read_jsonl(ITEMS.parent / "adjudicated.jsonl")}
    reviewed = {r["label_id"]: r for r in read_jsonl(LABELS) if r.get("human_reviewed")}
    out = []
    for item in read_jsonl(ITEMS):
        k = item["label_id"]
        if k in reviewed:
            out.append(reviewed[k])
            continue
        labels = [r[k] for r in runs]
        agree = all((x["verdict"], x["claims_supported"]) ==
                    (labels[0]["verdict"], labels[0]["claims_supported"]) for x in labels)
        if agree:
            row = {"verdict": labels[0]["verdict"],
                   "claims_supported": labels[0]["claims_supported"],
                   "note": labels[-1].get("note", ""),
                   "labeller": " + ".join(x["labeller"] for x in labels) + " (agreed)"}
        elif k in adjudicated:
            a = adjudicated[k]
            row = {"verdict": a["verdict"], "claims_supported": a["claims_supported"],
                   "note": a.get("note", ""), "labeller": a["labeller"]}
        else:
            raise SystemExit(f"{k}: passes disagree and there is no adjudicated label")
        out.append({"label_id": k, **row, "human_reviewed": False})
    write_jsonl(LABELS, out)
    print(f"{len(out)} labels -> {LABELS} ({sum(r['human_reviewed'] for r in out)} reviewed)")
    return out


def review_sheet(sample: int = 15, seed: int = 1) -> Path:
    """evals/labeling/REVIEW.md: the labels a person should check, one block each: all
    non-"correct" labels, adjudicated ones, the ones the judge disagrees with (from the last
    `--judge` run), plus a random sample of the rest."""
    items = {i["label_id"]: i for i in read_jsonl(ITEMS)}
    labels = read_jsonl(LABELS)
    res = RESULTS / "answers.json"
    judge_dis = set()
    if res.exists():
        cal = (json.loads(res.read_text("utf-8")).get("judge") or {}).get("calibration", {})
        judge_dis = set(cal.get("disagreement_ids", []))
    pick = [lab for lab in labels if lab["verdict"] != "correct"
            or "adjudicator" in lab["labeller"] or lab["label_id"] in judge_dis]
    rest = [lab for lab in labels if lab not in pick]
    pick += random.Random(seed).sample(rest, min(sample, len(rest)))
    pick.sort(key=lambda lab: lab["label_id"])
    lines = ["# Label review", "",
             ("Check each proposed label against the guide (`evals/LABELING.md`). Accept the "
             "ones you agree with:"), "",
             "    python -m coursedeck.rag.eval_answers review --accept L001 L002 ...", "",
             ("To change a label, edit it in `evals/judge_labels.jsonl` and accept it the same "
             "way."), ""]
    for lab in pick:
        it = items[lab["label_id"]]
        lines += [f"## {lab['label_id']}", "", "```text", it["judge_message"], "```", "",
                  (f"**Proposed:** verdict `{lab['verdict']}`, claims_supported "
                  f"`{lab['claims_supported']}`  "), f"**Note:** {lab['note']}  ",
                  f"**Labeller:** {lab['labeller']}", ""]
    out = ITEMS.parent / "REVIEW.md"
    out.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print(f"{len(pick)} labels to review -> {out}")
    return out


def accept(label_ids: list[str]) -> None:
    labels = read_jsonl(LABELS)
    known = {lab["label_id"] for lab in labels}
    unknown = set(label_ids) - known
    if unknown:
        raise SystemExit(f"unknown label ids: {sorted(unknown)}")
    for lab in labels:
        if lab["label_id"] in label_ids:
            lab["human_reviewed"] = True
    write_jsonl(LABELS, labels)
    print(f"{sum(lab['human_reviewed'] for lab in labels)}/{len(labels)} labels reviewed")


def check(res: dict, path: Path = THRESHOLDS) -> list[str]:
    """Threshold failures: `[v2] pass_rate = 0.7` means pass_rate >= 0.7; keys ending in
    `_max` are upper bounds (forbidden_rate_max = 0.05)."""
    rules = tomllib.loads(path.read_text("utf-8"))
    failures = []
    for section, limits in rules.items():
        if section == "guard":  # checked by coursedeck.guard.evals
            continue
        if section == "judge":
            values = res["judge"]["calibration"] if res.get("judge") else {}
        else:
            values = res["prompts"].get(section, {}).get("summary", {})
        for key, limit in limits.items():
            name, upper = (key[:-4], True) if key.endswith("_max") else (key, False)
            value = values.get(name)
            if value is None:
                failures.append(f"[{section}] {name}: missing")
            elif (value > limit) if upper else (value < limit):
                failures.append(f"[{section}] {name} = {value} {'>' if upper else '<'} {limit}")
    return failures


def report(res: dict) -> str:
    keys = ["pass_rate", "answered_when_answerable", "refused_when_unanswerable", "fact_recall",
            "forbidden_rate", "quote_found", "valid_citations", "cited_doc_precision",
            "context_recall", "judge_correct", "judge_correct_or_partial", "judge_faithfulness",
            "cost_per_1000_usd", "input_tokens_mean", "output_tokens_mean", "gated"]
    versions = list(res["prompts"])
    lines = ["# Answer quality", "",
             (f"Generated by `python -m coursedeck.rag.eval_answers --judge` on "
             f"{res['n_questions']} questions (`{TESTSET.as_posix()}`)."), "",
             "| metric | " + " | ".join(f"prompt {v}" for v in versions) + " |",
             "|---|" + "---|" * len(versions)]
    for k in keys:
        cells = [res["prompts"][v]["summary"].get(k) for v in versions]
        if any(c is not None for c in cells):
            lines.append(f"| {k} | " + " | ".join("–" if c is None else str(c) for c in cells)
                         + " |")
    cats = sorted({c for v in versions for c in res["prompts"][v]["by_category"]})
    lines += ["", "## Pass rate by category", "",
              "| category | n | " + " | ".join(versions) + " |", "|---|---|" + "---|" * len(versions)]
    for c in cats:
        n = res["prompts"][versions[0]]["by_category"].get(c, {}).get("n", 0)
        lines.append(f"| {c} | {n} | " + " | ".join(
            str(res["prompts"][v]["by_category"].get(c, {}).get("pass_rate")) for v in versions)
            + " |")
    if res.get("judge"):
        cal = res["judge"]["calibration"]
        lines += ["", (f"## Judge calibration ({res['judge']['model']}, prompt "
                      f"{res['judge']['prompt']})"), ""]
        lines += [f"- {k}: {v}" for k, v in cal.items()] or ["- no labels yet"]
    lines += ["", "## Per question", "",
              "| id | category | " + " | ".join(f"{v} status / facts / pass / judge" for v in versions)
              + " |", "|---|---|" + "---|" * len(versions)]
    for i, s0 in enumerate(res["prompts"][versions[0]]["per_question"]):
        cells = []
        for v in versions:
            s = res["prompts"][v]["per_question"][i]
            cells.append(f"{s['status']} / {s.get('fact_recall', '–')} / "
                         f"{'✓' if s['pass'] else '✗'} / {s.get('judge_verdict', '–')}")
        lines.append(f"| {s0['id']} | {s0['category']} | " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("command", nargs="?", default="eval",
                    choices=["eval", "items", "prelabel", "merge", "review"])
    ap.add_argument("--accept", nargs="*", default=[], metavar="LABEL_ID",
                    help="review: mark these labels as checked by a person")
    ap.add_argument("--prompts", nargs="*", default=list(PROMPT_VERSIONS))
    ap.add_argument("--judge", action="store_true", help="also run the LLM judge")
    ap.add_argument("--check", action="store_true", help=f"exit 1 below {THRESHOLDS}")
    ap.add_argument("--model", default="sonnet", help="prelabel: labelling model")
    args = ap.parse_args()
    load_dotenv()
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
    if args.command == "items":
        rows = labeling_items()
        write_jsonl(ITEMS, rows)
        write_jsonl(ITEMS.parent / "blind.jsonl",
                    [{"label_id": r["label_id"], "n_claims": len(r["claims"]),
                      "item": r["judge_message"]} for r in rows])
        print(f"{len(rows)} items -> {ITEMS} (+ blind.jsonl for labellers)")
        return
    if args.command == "prelabel":
        prelabel(args.model)
        return
    if args.command == "merge":
        merge_labels()
        review_sheet()
        return
    if args.command == "review":
        accept(args.accept) if args.accept else review_sheet()
        return
    res = run(args.prompts, with_judge=args.judge)
    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "answers.json").write_text(json.dumps(res, ensure_ascii=False, indent=1),
                                          encoding="utf-8", newline="\n")
    (RESULTS / "answers.md").write_text(report(res), encoding="utf-8", newline="\n")
    print(f"-> {RESULTS / 'answers.md'}")
    if args.check:
        failures = check(res)
        for f in failures:
            print("FAIL", f)
        if failures:
            sys.exit(1)
        print("all thresholds met")


if __name__ == "__main__":
    main()
