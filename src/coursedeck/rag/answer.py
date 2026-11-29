"""Answers with citations from the retrieved chunks.

    python -m coursedeck.rag.answer "Which textbook does 18.404J use?" [--prompt v2] [--model haiku]

Pipeline for one question:
1. Route: a course number named in the question becomes a `course_id` filter; a year
   becomes a `year` filter (if that course has a run in that year), otherwise the course's
   latest run is used (`is_latest`). No course named: no filter.
2. Retrieve: hybrid search + reranking (top RETRIEVE_K).
3. Gate: if the search was not narrowed by a routed filter and the best rerank score is
   below MIN_RERANK, answer "I don't know" without calling the model (nothing relevant was
   found). Under a course filter the candidates are that course's chunks and the reranker
   scores relevant table chunks low (0.01-0.02 for a grading table), so the model decides.
4. Pack sources in rerank order until the context budget (CONTEXT_BUDGET tokens of source
   text) is used.
5. Ask the model (structured output, ANSWER_SCHEMA): `answerable` plus claims, each with
   source numbers and a verbatim quote.
6. Check every quote against the cited source text (deterministic); render the answer with
   [n] markers and a source list (document, run, section, page/slide, URL), or the
   "I don't know" text.

Model replies are cached in data/rag/index/llm.json by the hash of model + settings + system
prompt + user message, so re-running an eval on unchanged inputs costs nothing.
"""

import argparse
import hashlib
import json
import re
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

from dotenv import load_dotenv

from coursedeck.llm.base import Adapter, LLMRequest, Message, TextPart, Usage
from coursedeck.llm.models import MODELS, Sampling, make_adapter
from coursedeck.rag.chunk import n_tokens
from coursedeck.rag.dedup import norm_text
from coursedeck.rag.embed import INDEX_DIR
from coursedeck.rag.index import Hit, Retriever, parse_filters

PROMPTS = Path("prompts/rag")
DEFAULT_PROMPT = "v2"
DEFAULT_MODEL = "haiku"
DEFAULT_EFFORT = "low"
RETRIEVE_K = 8
CONTEXT_BUDGET = 2500  # tokens of source text (bge-m3 tokenizer, close to Claude's count)
MIN_RERANK = 0.05  # below this best rerank score nothing relevant was retrieved
MAX_TOKENS = 2000
COURSE_RE = re.compile(r"(?<![\w.])([A-Z]{0,4}\.?\d{1,3}[A-Z]?\.\d{2,3}[A-Z]{0,2}|[A-Z]{2,4}\.\d{3}"
                       r"[A-Z]{0,2}|RES\.\d{1,2}-\d{3})(?![\w])")
YEAR_RE = re.compile(r"\b(19\d{2}|20\d{2})\b")
CYRILLIC_RE = re.compile(r"[а-яіїєґ]", re.IGNORECASE)
DONT_KNOW = {
    "uk": "Не знаю: у матеріалах курсів немає відповіді на це питання.",
    "en": "I don't know: the course materials do not answer this question.",
}

ANSWER_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "answerable": {
            "type": "boolean",
            "description": "true if the sources state the answer (fully or in part)",
        },
        "claims": {
            "type": "array",
            "description": "the answer, one sentence per claim; empty if not answerable",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "text": {"type": "string", "description": "one sentence of the answer"},
                    "sources": {"type": "array", "items": {"type": "integer"},
                                "description": "numbers of the supporting sources"},
                    "quote": {"type": "string",
                              "description": "verbatim supporting text from the first cited source"},
                },
                "required": ["text", "sources", "quote"],
            },
        },
        "not_covered": {
            "type": "string",
            "description": "the part of the question the sources do not answer; empty if none",
        },
    },
    "required": ["answerable", "claims", "not_covered"],
}
NOT_COVERED = {"uk": "У матеріалах немає", "en": "Not in the materials"}


def question_lang(text: str) -> str:
    return "uk" if CYRILLIC_RE.search(text) else "en"


def route(question: str, chunks: list[dict]) -> dict:
    """Metadata filters implied by the question (see module docstring)."""
    years: dict[str, set[int]] = {}
    for c in chunks:
        if c.get("course_id"):
            years.setdefault(c["course_id"], set()).add(c["year"])
    courses = [c for c in COURSE_RE.findall(question) if c in years]
    if not courses:
        return {}
    course = courses[0]
    asked = [int(y) for y in YEAR_RE.findall(question)]
    in_data = [y for y in asked if y in years[course]]
    if in_data:
        return {"course_id": course, "year": in_data[0]}
    return {"course_id": course, "is_latest": True}


@dataclass
class Source:
    n: int
    chunk: dict
    rerank_score: float | None

    @property
    def label(self) -> str:
        c = self.chunk
        code = c.get("course_id") or ""
        code = "" if code.isdigit() else code  # Zenodo record ids are not course codes
        parts = [code, c.get("course_title") or "", c.get("version") or ""]
        head = " ".join(p for p in parts[:2] if p)
        doc = c["title"] if len(c["title"]) <= 90 else c["title"][:87] + "..."
        section = (c.get("section") or "").split(" > ")[-1][:90]
        where = ""
        if c.get("pages"):
            unit = "slide" if c["format"] == "pptx" else "p."
            lo, hi = min(c["pages"]), max(c["pages"])
            where = f", {unit} {lo}" + (f"-{hi}" if hi > lo else "")
        return (f"{head}, {parts[2]}: {doc}" if head else f"{doc} ({parts[2]})") + \
            (f" — {section}" if section and section != c["title"] else "") + where


def select_sources(hits: list[Hit], budget: int = CONTEXT_BUDGET) -> list[Source]:
    """Sources in rerank order while their text fits the budget; a chunk that does not fit
    is skipped (a smaller one further down may still fit)."""
    out, used = [], 0
    for h in hits:
        cost = h.chunk.get("n_tokens") or n_tokens(h.chunk["text"])
        if used + cost > budget:
            continue
        used += cost
        out.append(Source(len(out) + 1, h.chunk, h.rerank_score))
    return out


def build_user_message(question: str, sources: list[Source]) -> str:
    blocks = [f'<source n="{s.n}">\n{s.label}\n{s.chunk.get("url") or ""}\n\n{s.chunk["text"]}\n'
              "</source>" for s in sources]
    return "Sources:\n\n" + "\n\n".join(blocks) + f"\n\nQuestion: {question}"


def load_prompt(version: str) -> str:
    return (PROMPTS / f"{version}.md").read_text(encoding="utf-8")


@dataclass
class Claim:
    text: str
    sources: list[int]
    quote: str
    quote_found: bool = False  # the quote occurs in a cited source (normalized text)
    valid_sources: bool = True  # every cited number is one of the given sources


@dataclass
class Answer:
    question: str
    lang: str
    filters: dict
    status: str  # answered | unknown_retrieval (gate) | unknown_model (answerable=false)
    claims: list[Claim]
    not_covered: str
    sources: list[Source]
    text: str
    prompt: str
    model: str
    usage: Usage = field(default_factory=Usage)
    cost_usd: float = 0.0
    latency_s: float = 0.0
    cached: bool = False

    @property
    def cited(self) -> list[Source]:
        nums = {n for c in self.claims for n in c.sources}
        return [s for s in self.sources if s.n in nums]

    def to_dict(self) -> dict:
        d = asdict(self)
        d["sources"] = [{"n": s.n, "chunk_id": s.chunk["chunk_id"], "doc_id": s.chunk["doc_id"],
                         "label": s.label, "url": s.chunk.get("url"),
                         "rerank_score": s.rerank_score} for s in self.sources]
        return d


def check_claims(raw: list[dict], sources: list[Source]) -> list[Claim]:
    by_n = {s.n: norm_text(s.chunk["text"]) for s in sources}
    out = []
    for c in raw:
        nums = [n for n in dict.fromkeys(c.get("sources") or [])]
        quote = norm_text(c.get("quote") or "")
        out.append(Claim(
            text=c.get("text", "").strip(), sources=nums, quote=c.get("quote", ""),
            quote_found=bool(quote) and any(quote in by_n.get(n, "") for n in nums),
            valid_sources=bool(nums) and all(n in by_n for n in nums)))
    return out


def render(ans: Answer) -> str:
    if ans.status != "answered":
        return DONT_KNOW[ans.lang]
    body = " ".join(f"{c.text} {''.join(f'[{n}]' for n in c.sources)}" for c in ans.claims)
    if ans.not_covered:
        body += f"\n\n{NOT_COVERED[ans.lang]}: {ans.not_covered}"
    refs = [f"[{s.n}] {s.label}" + (f" <{s.chunk['url']}>" if s.chunk.get("url") else "")
            for s in ans.cited]
    title = "Джерела" if ans.lang == "uk" else "Sources"
    return body + f"\n\n{title}:\n" + "\n".join(refs)


class LLMCache:
    def __init__(self, path: Path = INDEX_DIR / "llm.json"):
        self.path = path
        self.data: dict = json.loads(path.read_text("utf-8")) if path.exists() else {}
        self.dirty = False

    @staticmethod
    def key(*parts: str) -> str:
        return hashlib.sha1("\x1f".join(parts).encode()).hexdigest()

    def save(self) -> None:
        if self.dirty:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self.data, ensure_ascii=False, indent=0,
                                            sort_keys=True), encoding="utf-8", newline="\n")
            self.dirty = False


class Answerer:
    def __init__(self, retriever: Retriever | None = None, model: str = DEFAULT_MODEL,
                 prompt: str = DEFAULT_PROMPT, effort: str | None = DEFAULT_EFFORT,
                 adapter: Adapter | None = None, cache: LLMCache | None = None,
                 budget: int = CONTEXT_BUDGET, min_rerank: float = MIN_RERANK,
                 use_routing: bool = True):
        self.retriever = retriever or Retriever("structure")
        self.spec = MODELS[model]
        self.prompt_version, self.system = prompt, load_prompt(prompt)
        self.effort = effort
        self._adapter = adapter
        self.cache = cache or LLMCache()
        self.budget, self.min_rerank, self.use_routing = budget, min_rerank, use_routing

    @property
    def adapter(self) -> Adapter:
        if self._adapter is None:
            self._adapter = make_adapter(self.spec, Sampling(effort=self.effort))
        return self._adapter

    def _complete(self, user: str) -> tuple[dict, Usage, float, bool]:
        key = LLMCache.key(self.spec.model_id, str(self.effort), self.system, user,
                           json.dumps(ANSWER_SCHEMA, sort_keys=True))
        if key in self.cache.data:
            e = self.cache.data[key]
            return e["reply"], Usage(**e["usage"]), e["latency_s"], True
        resp = self.adapter.complete(LLMRequest(
            system=self.system, messages=[Message("user", [TextPart(user)])],
            schema=ANSWER_SCHEMA, max_tokens=MAX_TOKENS))
        reply = json.loads(resp.text)
        self.cache.data[key] = {"model": self.spec.model_id, "prompt": self.prompt_version,
                                "reply": reply, "usage": asdict(resp.usage),
                                "latency_s": round(resp.latency_s, 3)}
        self.cache.dirty = True
        return reply, resp.usage, resp.latency_s, False

    def answer(self, question: str, filters: dict | None = None) -> Answer:
        lang = question_lang(question)
        if filters is None:
            filters = route(question, self.retriever.chunks) if self.use_routing else {}
        hits = self.retriever.search(question, RETRIEVE_K, "hybrid_rerank", filters or None)
        if not hits and filters:  # a routed filter that matches nothing: search everything
            filters = {}
            hits = self.retriever.search(question, RETRIEVE_K, "hybrid_rerank")
        base = {"question": question, "lang": lang, "filters": filters,
                "prompt": self.prompt_version, "model": self.spec.alias}
        best = max((h.rerank_score or 0.0 for h in hits), default=0.0)
        if not filters and best < self.min_rerank:
            ans = Answer(**base, status="unknown_retrieval", claims=[], not_covered="",
                         sources=[], text="")
            ans.text = render(ans)
            return ans
        sources = select_sources(hits, self.budget)
        reply, usage, latency, cached = self._complete(build_user_message(question, sources))
        claims = check_claims(reply.get("claims") or [], sources)
        status = "answered" if reply.get("answerable") and claims else "unknown_model"
        ans = Answer(**base, status=status, claims=claims if status == "answered" else [],
                     not_covered=(reply.get("not_covered") or "").strip()
                     if status == "answered" else "",
                     sources=sources, text="", usage=usage, cost_usd=self.spec.cost(usage),
                     latency_s=latency, cached=cached)
        ans.text = render(ans)
        return ans

    def save_caches(self) -> None:
        self.cache.save()
        self.retriever.save_caches()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("question")
    ap.add_argument("--prompt", default=DEFAULT_PROMPT)
    ap.add_argument("--model", default=DEFAULT_MODEL, choices=list(MODELS))
    ap.add_argument("--effort", default=DEFAULT_EFFORT)
    ap.add_argument("--filter", action="append", default=None, metavar="FIELD=VALUE[,VALUE]",
                    help="explicit filters (turn off routing)")
    ap.add_argument("--json", action="store_true", help="print the full answer record")
    args = ap.parse_args()
    load_dotenv()
    a = Answerer(model=args.model, prompt=args.prompt, effort=args.effort or None)
    ans = a.answer(args.question, parse_filters(args.filter) if args.filter else None)
    a.save_caches()
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
    if args.json:
        print(json.dumps(ans.to_dict(), ensure_ascii=False, indent=1))
        return
    print(ans.text)
    unverified = [i for i, c in enumerate(ans.claims, 1) if not c.quote_found]
    print(f"\n[{ans.status}; filters={ans.filters}; {ans.usage.prompt_tokens}+"
          f"{ans.usage.output_tokens} tokens, ${ans.cost_usd:.5f}"
          f"{', cached' if ans.cached else ''}"
          f"{f'; quotes not found for claims {unverified}' if unverified else ''}]")


if __name__ == "__main__":
    main()
