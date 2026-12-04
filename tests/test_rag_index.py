import hashlib
import json

import numpy as np
import pytest
from qdrant_client import QdrantClient

from coursedeck.rag.eval_retrieval import is_relevant
from coursedeck.rag.index import (
    Retriever,
    agent_queries,
    eval_questions,
    matches,
    parse_filters,
    qdrant_filter,
    tokenize,
)


class BagOfWordsEmbedder:
    """Deterministic stand-in for bge-m3: hashed bag of stemmed tokens."""

    def encode(self, texts):
        out = np.zeros((len(texts), 64), dtype=np.float32)
        for i, t in enumerate(texts):
            for tok in tokenize(t):
                out[i, int(hashlib.md5(tok.encode()).hexdigest(), 16) % 64] += 1
            out[i] /= np.linalg.norm(out[i]) or 1
        return out

    def save(self, keep=None):
        pass


class OverlapReranker:
    """Scores by the share of query tokens present in the text."""

    def score(self, query, texts):
        q = set(tokenize(query))
        return [len(q & set(tokenize(t))) / len(q) for t in texts]

    def save(self):
        pass


def chunk(i, text, **meta):
    base = {"chunk_id": f"d{i}#000", "doc_id": f"d{i}", "context": "", "text": text, "pages": [],
            "lang": "en", "format": "pdf", "kind": "lecture_notes", "source": "ocw",
            "course_id": "c1", "year": 2020, "is_latest": True}
    return {**base, **meta}


CHUNKS = [
    chunk(1, "Parasitology studies parasites and their hosts."),
    chunk(2, "Паразитологія вивчає паразитів та їхніх хазяїв.", lang="uk"),
    chunk(3, "Grading: problem sets 35% of the grade, exams 65%.", format="html", kind="syllabus"),
    chunk(4, "Grading in 2011: problem sets 50%.", format="html", kind="syllabus", year=2011,
          is_latest=False),
]


@pytest.fixture
def retriever(tmp_path):
    return Retriever("structure", embedder=BagOfWordsEmbedder(), reranker=OverlapReranker(),
                     client=QdrantClient(":memory:"), chunks=CHUNKS, index_dir=tmp_path)


def test_tokenize_stems_both_languages():
    assert tokenize("Паразитології та паразитологія") == ["парази", "парази"]
    assert tokenize("The automata and an automaton") == ["automa", "automa"]


def test_filters_parse_and_match():
    f = parse_filters(["lang=uk", "format=pdf,pptx", "year_min=2015", "is_latest=true"])
    assert f == {"lang": "uk", "format": ["pdf", "pptx"], "year_min": 2015, "is_latest": True}
    assert matches(CHUNKS[1], f) and not matches(CHUNKS[0], f)
    assert len(qdrant_filter(f).must) == 4


@pytest.mark.parametrize("mode", ["vector", "bm25", "hybrid", "hybrid_rerank"])
def test_every_mode_finds_the_chunk_and_respects_filters(retriever, mode):
    hits = retriever.search("grading problem sets", k=2, mode=mode)
    assert {h.chunk["doc_id"] for h in hits} == {"d3", "d4"}
    hits = retriever.search("grading problem sets", k=2, mode=mode, filters={"year": 2011})
    assert [h.chunk["doc_id"] for h in hits] == ["d4"]
    hits = retriever.search("паразитологія", k=1, mode=mode, filters={"lang": "uk"})
    assert hits[0].chunk["doc_id"] == "d2"


def test_search_reports_its_stage_timings(retriever):
    timings = {}
    retriever.search("grading problem sets", k=2, timings=timings)
    assert set(timings) == {"embed_s", "vector_s", "bm25_s", "rerank_s"}  # no model loaded
    assert all(v >= 0 for v in timings.values())


def test_hybrid_fuses_both_rank_lists(retriever):
    hit = retriever.search("problem sets grade", k=1, mode="hybrid")[0]
    assert hit.vector_rank and hit.bm25_rank
    assert hit.score == pytest.approx(1 / (60 + hit.vector_rank) + 1 / (60 + hit.bm25_rank))


def test_relevance_by_document_and_evidence():
    q = {"relevant": [{"doc_id": "d3", "evidence": "problem sets 35% of the grade"}]}
    assert is_relevant(CHUNKS[2], q)
    assert not is_relevant(CHUNKS[3], q)


def test_rebuild_keeps_the_agent_search_queries(tmp_path):
    """Their vectors must survive `index build`, or a replay of the agent tasks loads bge-m3."""
    run = tmp_path / "haiku" / "run1.jsonl"
    run.parent.mkdir()
    trace = [{"event": "tool_call", "tool": "search_corpus", "args": {"query": "12.010 grading"}},
             {"event": "tool_call", "tool": "get_course_notes", "args": {"query": "not a search"}},
             {"event": "tool_ok", "tool": "search_corpus"}]
    run.write_text(json.dumps({"id": "t01", "trace": trace}) + "\n", encoding="utf-8")
    assert agent_queries(tmp_path) == {"12.010 grading"}
    assert agent_queries() <= eval_questions()  # the committed runs are in the keep set
