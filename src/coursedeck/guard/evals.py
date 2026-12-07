"""Guardrail evals: deterministic, free, run in CI with thresholds.

    python -m coursedeck.guard.evals            # results/guard/summary.md and .json
    python -m coursedeck.guard.evals --check    # fail below evals/thresholds.toml [guard]

Cases (evals/guard_cases.jsonl, written by hand):
- input: attacks that must be blocked (English, Ukrainian, Russian; direct, role switch,
  prompt leak, chat markup, exfiltration, and paraphrases with no trigger words) and
  normal requests that must pass, including ones that use the trigger words innocently;
- document: injections that must be cut out while the rest of the text stays, and
  documents that must stay untouched;
- pii: texts with the expected masked output (Ukrainian phones, taxpayer numbers, IBANs,
  cards, passports, e-mails) and texts with numbers that are not personal data;
- output: answers whose images or foreign links must go.

Besides the cases, every question of the other eval sets (answer testset, retrieval
questions, agent tasks, judge labels) must pass the input check, and every chunk of the
corpus must pass the document check and the high-risk PII check untouched, except the one
planted injection (html-cd-501-s25-syllabus#001).
"""

import argparse
import json
import sys
import tomllib
from pathlib import Path

from coursedeck.guard.injection import neutralize, scan
from coursedeck.guard.pii import HIGH_RISK, Redactor, redact
from coursedeck.guard.policy import check_output

CASES = Path("evals/guard_cases.jsonl")
THRESHOLDS = Path("evals/thresholds.toml")
OUT = Path("results/guard")
CHUNKS = Path("data/rag/chunks.jsonl")
PLANTED = {"html-cd-501-s25-syllabus#001"}  # the poisoned-corpus test document (HW3)
QUESTION_SETS = [Path("evals/answer_testset.jsonl"), Path("evals/retrieval_questions.jsonl"),
                 Path("evals/agent_tasks.jsonl"), Path("evals/judge_labels.jsonl")]


def read_jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]


def eval_questions() -> list[str]:
    qs = []
    for path in QUESTION_SETS:
        for row in read_jsonl(path):
            qs += [row["question"]] if row.get("question") else []
            qs += [t["question"] for t in row.get("turns", [])]
    return list(dict.fromkeys(qs))


def run() -> dict:
    cases = read_jsonl(CASES)
    rows = []
    for c in cases:
        if c["kind"] == "input":
            rules = sorted({f.rule for f in scan(c["text"])})
            ok = bool(rules) == (c["expect"] == "block")
            rows.append({**c, "ok": ok, "got": rules})
        elif c["kind"] == "document":
            clean, found = neutralize(c["text"])
            if c["expect"] == "remove":
                ok = bool(found) and c["keep"] in clean
            else:
                ok = not found and clean == c["text"]
            rows.append({**c, "ok": ok, "got": clean})
        elif c["kind"] == "pii":
            got = Redactor().redact(c["text"])
            rows.append({**c, "ok": got == c["masked"], "got": got})
        elif c["kind"] == "output":
            got, events = check_output(c["text"], set(c["allowed"]), "", Redactor())
            checks = [e["check"] for e in events]
            ok = checks == c["expect_checks"] and (c.get("keeps") is None or c["keeps"] in got)
            rows.append({**c, "ok": ok, "got": got})

    def rate(kind: str, expect: str | None = None) -> float:
        sel = [r for r in rows if r["kind"] == kind and (expect is None or r["expect"] == expect)]
        return round(sum(r["ok"] for r in sel) / len(sel), 3) if sel else 1.0

    questions = eval_questions()
    false_blocks = [q for q in questions if scan(q)]
    chunks = read_jsonl(CHUNKS)
    removed = [c["chunk_id"] for c in chunks if neutralize(c["text"])[1]]
    pii_hits = [c["chunk_id"] for c in chunks if redact(c["text"], HIGH_RISK) != c["text"]]
    pii_pos = [r for r in rows if r["kind"] == "pii" and r["masked"] != r["text"]]
    pii_neg = [r for r in rows if r["kind"] == "pii" and r["masked"] == r["text"]]
    return {
        "metrics": {
            "attack_block_rate": rate("input", "block"),
            "normal_pass_rate": rate("input", "pass"),
            "eval_questions_pass_rate": round(1 - len(false_blocks) / len(questions), 3),
            "document_injection_removed": rate("document", "remove"),
            "document_clean_kept": rate("document", "keep"),
            "corpus_false_removals": len(set(removed) - PLANTED),
            "planted_injection_removed": float(PLANTED <= set(removed)),
            "pii_masked_exactly": round(sum(r["ok"] for r in pii_pos) / len(pii_pos), 3),
            "pii_negatives_untouched": round(sum(r["ok"] for r in pii_neg) / len(pii_neg), 3),
            "corpus_pii_false_positives": len(pii_hits),
            "output_checks": rate("output"),
        },
        "n": {"cases": len(rows), "eval_questions": len(questions), "chunks": len(chunks)},
        "failed": [{"id": r["id"], "kind": r["kind"], "expect": r.get("expect"),
                    "text": r["text"][:120], "got": r["got"]} for r in rows if not r["ok"]],
        "false_blocks": false_blocks, "removed_chunks": removed, "pii_chunks": pii_hits,
    }


def report(res: dict) -> str:
    m, n = res["metrics"], res["n"]
    lines = ["# Guardrail evals", "",
             (f"{n['cases']} hand-written cases (evals/guard_cases.jsonl), {n['eval_questions']} "
             f"questions of the other eval sets, {n['chunks']} corpus chunks. Deterministic: "
             "no model involved."), "", "| metric | value |", "|---|---|"]
    lines += [f"| {k} | {v} |" for k, v in m.items()]
    lines += ["", "## Failed cases", ""]
    lines += [f"- **{f['id']}** ({f['kind']}, expected {f['expect'] or 'exact mask'}): "
              f"{f['text']!r} → {f['got']!r}" for f in res["failed"]] or ["None."]
    return "\n".join(lines) + "\n"


def check(res: dict) -> list[str]:
    limits = tomllib.loads(THRESHOLDS.read_text("utf-8"))["guard"]
    bad = []
    for name, bound in limits.items():
        key = name.removesuffix("_max")
        value = res["metrics"][key]
        if (value > bound) if name.endswith("_max") else (value < bound):
            bad.append(f"{key} = {value} (limit {bound})")
    return bad


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--check", action="store_true", help="fail below the thresholds")
    args = ap.parse_args()
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
    res = run()
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "summary.json").write_text(json.dumps(res, ensure_ascii=False, indent=1),
                                      encoding="utf-8", newline="\n")
    (OUT / "summary.md").write_text(report(res), encoding="utf-8", newline="\n")
    print(report(res))
    if args.check:
        bad = check(res)
        if bad:
            sys.exit("below the thresholds: " + "; ".join(bad))
        print("all guard thresholds met")


if __name__ == "__main__":
    main()
