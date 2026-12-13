"""Index and hybrid search over chunks.jsonl.

    python -m coursedeck.rag.index build                     # embed chunks, write Qdrant
    python -m coursedeck.rag.index search "query" [--mode hybrid_rerank] [--filter lang=uk]

- vector: bge-m3 dense vectors (of `context` + `text`) in a local Qdrant collection
  (data/rag/index/qdrant/, one collection per chunking strategy), cosine similarity;
- bm25: BM25 (Lucene IDF) over the same text, Unicode word tokens with prefix stemming (see `tokenize`);
- hybrid: reciprocal rank fusion (RRF) of the two candidate lists;
- hybrid_rerank: hybrid candidates rescored by the bge-reranker-v2-m3 cross-encoder.

Metadata filters apply to every mode: equality or any-of on payload fields (lang, format,
kind, source, course_id, doc_id, is_latest, year) and year_min / year_max.
"""

import argparse
import atexit
import hashlib
import json
import math
import re
import sys
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
from qdrant_client import QdrantClient, models
from rank_bm25 import BM25Okapi

from coursedeck.rag.embed import INDEX_DIR, Embedder, Reranker
from coursedeck.rag.ingest import CHUNK_FILES

MODES = ("vector", "bm25", "hybrid", "hybrid_rerank")
RRF_K = 60  # standard RRF constant: rank r contributes 1 / (60 + r)
STEM = 6  # prefix length kept by the stemmer
STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "have", "in", "is",
    "it", "its", "of", "on", "or", "that", "the", "this", "to", "was", "were", "what", "which",
    "who", "with", "how", "when", "where", "why", "does", "do", "did", "can", "і", "й", "та", "в",
    "у", "на", "з", "із", "зі", "до", "від", "для", "що", "як", "це", "не", "але", "а", "або",
    "чи", "ж", "же", "то", "по", "при", "про", "за", "його", "її", "їх", "який", "яка", "яке",
    "які", "котрий", "де", "коли", "чому", "хто",
}
FILTER_FIELDS = {"lang", "format", "kind", "source", "course_id", "doc_id", "is_latest", "year"}


def embed_text(chunk: dict) -> str:
    return f"{chunk['context']}\n\n{chunk['text']}"


def tokenize(text: str) -> list[str]:
    """Lowercased word tokens without stopwords, cut to their first 6 characters: a crude
    stemmer that works for both languages ("паразитології" and "паразитологія" -> "парази",
    "automata"/"automaton" -> "automa"), since Ukrainian inflection would otherwise split
    one term into many BM25 tokens."""
    return [t[:STEM] for t in re.findall(r"\w+", text.casefold())
            if len(t) > 1 and t not in STOPWORDS]


class LuceneBM25(BM25Okapi):
    """BM25 with Lucene's IDF, log(1 + (N - n + 0.5) / (n + 0.5)): always positive. The
    Okapi IDF of rank_bm25 turns non-positive for terms in half of the chunks or more, so
    such a term (a course number in its own course pages) could not raise a score."""

    def _calc_idf(self, nd):
        n_docs = self.corpus_size
        self.idf = {w: math.log(1 + (n_docs - n + 0.5) / (n + 0.5)) for w, n in nd.items()}


def parse_filters(items: list[str]) -> dict:
    """["lang=uk", "format=pdf,pptx", "year_min=2020", "is_latest=true"] -> filter dict."""
    out: dict = {}
    for item in items:
        key, _, value = item.partition("=")
        values = [v.strip() for v in value.split(",")]
        if key in {"year_min", "year_max", "year"}:
            values = [int(v) for v in values]
        elif key == "is_latest":
            values = [v.lower() == "true" for v in values]
        out[key] = values[0] if len(values) == 1 else values
    return out


def qdrant_filter(filters: dict | None) -> models.Filter | None:
    if not filters:
        return None
    must = []
    for key, value in filters.items():
        if key in {"year_min", "year_max"}:
            rng = {"gte": value} if key == "year_min" else {"lte": value}
            must.append(models.FieldCondition(key="year", range=models.Range(**rng)))
        elif key in FILTER_FIELDS:
            match = (models.MatchAny(any=value) if isinstance(value, list)
                     else models.MatchValue(value=value))
            must.append(models.FieldCondition(key=key, match=match))
        else:
            raise ValueError(f"unknown filter field: {key}")
    return models.Filter(must=must)


def matches(chunk: dict, filters: dict | None) -> bool:
    """Python twin of qdrant_filter, used for BM25."""
    for key, value in (filters or {}).items():
        v = chunk.get("year") if key in {"year_min", "year_max"} else chunk.get(key)
        if key == "year_min" and (v is None or v < value):
            return False
        if key == "year_max" and (v is None or v > value):
            return False
        if key in FILTER_FIELDS and v not in (value if isinstance(value, list) else [value]):
            return False
    return True


@dataclass
class Hit:
    chunk: dict
    score: float  # score of the mode that produced the ranking
    vector_rank: int | None = None  # 1-based rank in the vector candidates
    bm25_rank: int | None = None
    rerank_score: float | None = None


@lru_cache(maxsize=1)
def local_client() -> QdrantClient:
    """One client per process: local (embedded) Qdrant locks its storage folder."""
    client = QdrantClient(path=str(INDEX_DIR / "qdrant"))
    atexit.register(client.close)  # closing in __del__ at interpreter shutdown fails noisily
    return client


class Retriever:
    def __init__(self, strategy: str = "structure", embedder: Embedder | None = None,
                 reranker: Reranker | None = None, client: QdrantClient | None = None,
                 chunks: list[dict] | None = None, index_dir: Path = INDEX_DIR):
        """Chunks come from data/rag/chunks*.jsonl unless given (tests pass their own, with
        an in-memory client and a temporary index_dir)."""
        self.strategy = strategy
        if chunks is None:
            chunks = [json.loads(line) for line in CHUNK_FILES[strategy].open(encoding="utf-8")]
        self.chunks = chunks
        self.embedder = embedder or Embedder()
        self.reranker = reranker
        self.client = client or local_client()
        self.collection = f"chunks_{strategy}"
        self.index_dir = index_dir
        chunks_hash = hashlib.sha1(json.dumps(chunks, sort_keys=True).encode()).hexdigest()
        self._ensure_collection(chunks_hash)
        self.bm25 = LuceneBM25([tokenize(embed_text(c)) for c in self.chunks])

    def _ensure_collection(self, chunks_hash: str) -> None:
        """(Re)build the Qdrant collection when the chunks changed."""
        marker = self.index_dir / f"{self.collection}.sha1"
        if (self.client.collection_exists(self.collection) and marker.exists()
                and marker.read_text() == chunks_hash):
            return
        vectors = self.embedder.encode([embed_text(c) for c in self.chunks])
        self.embedder.save()
        if self.client.collection_exists(self.collection):
            self.client.delete_collection(self.collection)
        self.client.create_collection(
            self.collection,
            vectors_config=models.VectorParams(size=vectors.shape[1],
                                               distance=models.Distance.COSINE))
        self.client.upload_points(self.collection, [
            models.PointStruct(id=i, vector=v.tolist(), payload=c)
            for i, (c, v) in enumerate(zip(self.chunks, vectors, strict=True))])
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text(chunks_hash)

    def vector_search(self, query: str, n: int, filters: dict | None = None,
                      timings: dict | None = None) -> list[Hit]:
        t0 = time.perf_counter()
        qv = self.embedder.encode([query])[0]
        t1 = time.perf_counter()
        res = self.client.query_points(self.collection, query=qv.tolist(), limit=n,
                                       query_filter=qdrant_filter(filters))
        if timings is not None:
            timings["embed_s"] = t1 - t0
            timings["vector_s"] = time.perf_counter() - t1
        return [Hit(self.chunks[p.id], p.score, vector_rank=r)
                for r, p in enumerate(res.points, 1)]

    def bm25_search(self, query: str, n: int, filters: dict | None = None) -> list[Hit]:
        scores = self.bm25.get_scores(tokenize(query))
        order = [i for i in np.argsort(-scores) if scores[i] > 0
                 and matches(self.chunks[i], filters)][:n]
        return [Hit(self.chunks[i], float(scores[i]), bm25_rank=r)
                for r, i in enumerate(order, 1)]

    def search(self, query: str, k: int = 5, mode: str = "hybrid_rerank",
               filters: dict | None = None, candidates: int = 50,
               rerank_top: int = 30, timings: dict | None = None) -> list[Hit]:
        """`timings`, if given, receives the seconds of each stage: embed_s (the query
        vector), vector_s, bm25_s, rerank_s, and load_s when a model loaded during this
        search (a cold start; it is also inside the stage that needed the model)."""
        loads = self._loads()
        try:
            return self._search(query, k, mode, filters, candidates, rerank_top, timings)
        finally:
            if timings is not None and self._loads() != loads:
                timings["load_s"] = self._loads() - loads

    @property
    def load_s(self) -> float:
        return self._loads()

    def _loads(self) -> float:
        """Total model load time so far (test doubles have no models: 0)."""
        return (getattr(self.embedder, "load_s", 0.0)
                + getattr(self.reranker, "load_s", 0.0))

    def ensure_reranker(self):
        """The cross-encoder, made on first use (it is not needed by the other modes)."""
        self.reranker = self.reranker or Reranker()
        return self.reranker

    def rerank(self, query: str, hits: list[Hit], k: int,
               timings: dict | None = None) -> list[Hit]:
        """The best `k` of `hits` by the cross-encoder. Separate from `search`, so that a
        caller can run the cheap stages and the reranking under different locks."""
        reranker = self.ensure_reranker()
        t0 = time.perf_counter()
        scores = reranker.score(query, [embed_text(h.chunk) for h in hits])
        if timings is not None:
            timings["rerank_s"] = time.perf_counter() - t0
        for h, s in zip(hits, scores, strict=True):
            h.rerank_score = s
        return sorted(hits, key=lambda h: -h.rerank_score)[:k]

    def _search(self, query: str, k: int, mode: str, filters: dict | None, candidates: int,
                rerank_top: int, timings: dict | None) -> list[Hit]:
        if mode == "vector":
            return self.vector_search(query, k, filters, timings)
        if mode == "bm25":
            return self.bm25_search(query, k, filters)
        fused: dict[str, Hit] = {}
        vector_hits = self.vector_search(query, candidates, filters, timings)
        t0 = time.perf_counter()
        bm25_hits = self.bm25_search(query, candidates, filters)
        if timings is not None:
            timings["bm25_s"] = time.perf_counter() - t0
        for hits in (vector_hits, bm25_hits):
            for h in hits:
                cur = fused.setdefault(h.chunk["chunk_id"], Hit(h.chunk, 0.0))
                rank = h.vector_rank or h.bm25_rank
                cur.score += 1 / (RRF_K + rank)
                cur.vector_rank = cur.vector_rank or h.vector_rank
                cur.bm25_rank = cur.bm25_rank or h.bm25_rank
        ranked = sorted(fused.values(), key=lambda h: -h.score)
        if mode == "hybrid":
            return ranked[:k]
        if mode != "hybrid_rerank":
            raise ValueError(f"unknown mode: {mode}")
        return self.rerank(query, ranked[:rerank_top], k, timings)

    def save_caches(self) -> None:
        self.embedder.save()
        if self.reranker:
            self.reranker.save()


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)
    b = sub.add_parser("build", help="embed chunks of both strategies and write Qdrant")
    b.add_argument("--strategy", choices=list(CHUNK_FILES), nargs="*", default=list(CHUNK_FILES))
    s = sub.add_parser("search", help="query the index")
    s.add_argument("query")
    s.add_argument("--mode", choices=MODES, default="hybrid_rerank")
    s.add_argument("--strategy", choices=list(CHUNK_FILES), default="structure")
    s.add_argument("-k", type=int, default=5)
    s.add_argument("--filter", action="append", default=[], metavar="FIELD=VALUE[,VALUE]")
    args = ap.parse_args()

    if args.command == "build":
        embedder, texts = Embedder(), set()
        for strategy in args.strategy:
            r = Retriever(strategy, embedder=embedder)
            texts |= {embed_text(c) for c in r.chunks}
            print(f"{r.collection}: {len(r.chunks)} chunks")
        if set(args.strategy) == set(CHUNK_FILES):  # prune vectors of chunks that are gone
            embedder.save(keep=texts | eval_questions())
        return
    r = Retriever(args.strategy)
    hits = r.search(args.query, args.k, args.mode, parse_filters(args.filter))
    r.save_caches()
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        sys.stdout.reconfigure(encoding="utf-8")
    for i, h in enumerate(hits, 1):
        c = h.chunk
        pages = f" p.{','.join(map(str, c['pages']))}" if c["pages"] else ""
        score = h.rerank_score if h.rerank_score is not None else h.score
        print(f"{i}. [{score:.3f}] {c['chunk_id']}{pages} | {c['context'][:110]}")
        print(f"   {c['text'][:200].replace(chr(10), ' / ')}")


def eval_questions() -> set[str]:
    """Texts the evals embed keep their cached embeddings, so CI and replays do not need the
    model: the retrieval and answer testset questions, and the search queries of the
    recorded agent task runs."""
    from coursedeck.rag.eval_answers import TESTSET, read_jsonl
    from coursedeck.rag.eval_retrieval import QUESTIONS, read_questions

    return ({q["question"] for q in read_questions(QUESTIONS) + read_jsonl(TESTSET)}
            | agent_queries())


def agent_queries(root: Path = Path("results/agent")) -> set[str]:
    """`search_corpus` queries in the traces of results/agent/**/run*.jsonl. Without them a
    rebuild would prune their vectors, and `python main.py --agent` would load bge-m3."""
    out = set()
    for path in sorted(root.glob("**/run*.jsonl")):
        for line in path.read_text("utf-8").splitlines():
            for event in json.loads(line).get("trace", []):
                if event.get("event") == "tool_call" and event.get("tool") == "search_corpus":
                    query = (event.get("args") or {}).get("query")
                    if isinstance(query, str):
                        out.add(query)
    return out


if __name__ == "__main__":
    main()
