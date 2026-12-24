"""Gate 2 regression checks. No database or provider writes."""
import numpy as np
import pytest

from app.services.rag import retriever as r


def test_compound_terms_and_acronyms():
    assert r.tokenize("How does built-up land affect WHO PM2.5 sub-index Sentinel-2?") == [
        "built", "up", "land", "affect", "who", "pm2.5", "subindex", "sentinel-2"]


@pytest.mark.parametrize("scores", [{}, {"uhi": float("nan")}, {"uhi": .95}])
def test_invalid_or_partial_dense_results_are_never_hybrid(monkeypatch, scores):
    from types import SimpleNamespace
    monkeypatch.setattr(r, "_embedder", lambda: SimpleNamespace(name="test", min_cos=.62))
    monkeypatch.setattr(r, "_vector_scores", lambda *a, **k: scores)
    trace = {}
    kw = r.retrieve("surface heat", mode="bm25")
    assert kw and r.retrieve("surface heat", trace=trace) == kw
    assert trace["retrieval_mode"] == "bm25" and trace["fallback_reason"] == "dense_results_incomplete"
    assert r.retrieve("surface heat", mode="embed") == []
    assert r.retrieve("surface heat", strict=True) == []


def test_matrix_and_revision_validation(monkeypatch):
    from app.services.rag import vector_store as vs
    from app.services.rag.corpus import CorpusUnavailable
    from types import SimpleNamespace
    assert vs.valid_matrix(["a", "b"], np.eye(2), 2)
    assert not vs.valid_matrix(["a", "a"], np.eye(2), 2)
    assert not vs.valid_matrix(["a", "b"], np.eye(2), 3)
    assert not vs.valid_matrix(["a", "b"], np.zeros((2, 2)), 2)
    assert not vs.valid_matrix(["a"], np.array([[np.nan]]), 1)
    items = r.load_items()
    changed = [{**items[0], "content": "different text"}, *items[1:]]
    assert vs.embedding_fingerprint(items) == vs.embedding_fingerprint(reversed(items))
    stale = {"items": len(items), "embedding_inputs_sha256": vs.embedding_fingerprint(changed)}
    monkeypatch.setattr(r, "_embedder", lambda: SimpleNamespace(name="test", dim=2))
    monkeypatch.setattr(vs, "get_store", lambda *args: SimpleNamespace(meta=lambda: stale))
    with pytest.raises(CorpusUnavailable, match="stale_embedding_inputs"):
        r._store.__wrapped__()


def test_bm25_failure_is_distinct(monkeypatch):
    from app.services.rag.corpus import CorpusUnavailable
    def fail(*args):
        raise RuntimeError("private details")
    monkeypatch.setattr(r.BM25, "score", fail)
    trace = {}
    with pytest.raises(CorpusUnavailable, match="bm25_search_failed"):
        r.retrieve("heat", trace=trace)
    assert trace == {"retrieval_error": "bm25_search_failed"}


@pytest.mark.parametrize("answer,citations,expected", [
    ("Trees provide shade.", ["trees"], True),
    ("Trees provide shade.", ["water"], False),
    ("Trees do not provide shade.", ["trees"], False),
    ("Trees provide shade.", ["trees", "water"], False),
    ("Trees provide shade.", ["unknown"], False),
    ("Trees provide 42 hours of shade.", ["trees"], False),
    ("Trees provide 42 hours of shade.", ["trees", "water"], False),
    ("Trees provide shade here.", ["trees"], False),
    ("Trees provide shade. Water reflects light.", ["trees"], False),
    ("Trees provide shade. Water reflects light.", ["trees", "water"], True),
])
def test_ask_only_uses_supporting_citations(monkeypatch, answer, citations, expected):
    import asyncio
    from app.services.rag import explainer as ex
    evidence = {kid: dict(knowledge_id=kid, title=kid, source="Fixture", content=body,
                          publisher="Fixture", year=2020, kind="note")
                for kid, body in [("trees", "Trees provide shade."), ("water", "Water reflects light at 42 degrees.")]}
    def retrieve(*args, trace, **kwargs):
        trace.update(retrieval_mode="bm25", fallback_reason="embedding_model_unavailable")
        return list(evidence.values())

    async def complete(*args):
        return {"answer": answer, "citations": citations}, {"provider": "test"}

    monkeypatch.setattr(ex, "ai_enabled", lambda: True)
    monkeypatch.setattr(ex, "complete_json", complete)
    monkeypatch.setattr(r, "retrieve", retrieve)
    monkeypatch.setattr(r, "get", evidence.get)
    result = asyncio.run(ex.answer_question("How do trees and water affect the environment?"))
    assert result["answer_status"] == ("answered" if expected else "evidence_rejected")
    assert [c["knowledge_id"] for c in result["citations"]] == (citations if expected else [])
    if expected:
        assert "BM25" in result["warnings"][0]
        assert all(c["publisher"] == "Fixture" and c["year"] == 2020 for c in result["citations"])


def test_truncation_keeps_relevant_late_sentence():
    from app.services.rag.guardrails import sanitize_passages
    text = "General background. " * 60 + "Vegetation provides shade."
    item = sanitize_passages([dict(knowledge_id="a", content=text)], question="Vegetation shade?")[0]
    assert "Vegetation provides shade." in item["content"]
    assert len(item["content"]) <= 700


def test_pgvector_failure_is_reported_without_private_detail(monkeypatch):
    from types import SimpleNamespace
    from app.services.rag.vector_store import PgVectorStore
    store = PgVectorStore(None)
    def fail(*args):
        raise RuntimeError("private details")
    monkeypatch.setattr(store, "search", fail)
    monkeypatch.setattr(r, "_store", lambda: store)
    monkeypatch.setattr(r, "_embedder", lambda: SimpleNamespace(dim=2, embed_query=lambda q: [1, 0]))
    trace = {}
    assert r.retrieve("heat", trace=trace)
    assert trace["fallback_reason"] == "pgvector_search_failed"
    assert trace["retrieval_mode"] == "bm25"
    assert "private details" not in str(trace)


def test_fusion_preserves_strong_sparse_match(monkeypatch):
    """A first-place lexical result should beat a pair of middling ranks."""
    from types import SimpleNamespace
    docs = tuple(dict(knowledge_id=str(i), kind="note") for i in range(16))
    index = SimpleNamespace(score=lambda tokens: list(range(16, 0, -1)))
    monkeypatch.setattr(r, "load_items", lambda: docs)
    monkeypatch.setattr(r, "_by_id", lambda: {d["knowledge_id"]: d for d in docs})
    monkeypatch.setattr(r, "_index", lambda: index)
    monkeypatch.setattr(r, "_embedder", lambda: SimpleNamespace(min_cos=.62, name="test"))
    monkeypatch.setattr(r, "_vector_scores", lambda query: {str(i): i / 16 for i in range(16)})
    trace = {}
    hits = r.retrieve("heat", k=5, trace=trace)
    assert trace["retrieval_mode"] == "hybrid"
    assert [row["knowledge_id"] for row in hits[:2]] == ["0", "15"]
    assert hits[0]["score"] == round(1 / 11 + 1 / 26, 4)
