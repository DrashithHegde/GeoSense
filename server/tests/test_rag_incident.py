import json
import logging
from unittest.mock import AsyncMock

import httpx
import pytest

from app.services.rag import explainer, llm


def run(coro):
    import asyncio
    return asyncio.run(coro)


NOTE = {"knowledge_id": "trees", "kind": "note", "title": "Trees", "content": "Trees provide shade.",
        "source": "Test evidence"}


@pytest.mark.parametrize("scenario,status", [
    ("valid", "answered"),
    ("missing_citation", "evidence_rejected"),
    ("bad_citation", "evidence_rejected"),
    ("malformed", "invalid_model_output"),
    ("insufficient", "insufficient_evidence"),
    ("provider", "generation_unavailable"),
    ("retrieval", "retrieval_unavailable"),
    ("empty", "insufficient_evidence"),
    ("filtered", "insufficient_evidence"),
])
def test_ask_preserves_typed_outcomes(monkeypatch, scenario, status):
    def retrieve(*args, **kwargs):
        if scenario == "retrieval":
            raise RuntimeError("internal error")
        return [] if scenario == "empty" else [{}] if scenario == "filtered" else [NOTE]

    async def complete(system, user):
        assert json.loads(user)["KNOWLEDGE"][0]["knowledge_id"] == "trees"
        if scenario == "provider":
            raise llm.LLMUnavailable("private provider detail")
        result = {"answer": "Trees provide shade.", "citations": ["trees"]}
        if scenario == "malformed":
            result = {"answer": []}
        elif scenario == "insufficient":
            result = {"answer": "OUT_OF_SCOPE", "citations": []}
        elif scenario == "bad_citation":
            result["citations"] = ["unseen"]
        elif scenario == "missing_citation":
            result["citations"] = []
        return result, {"provider": "test"}

    monkeypatch.setattr(explainer, "ai_enabled", lambda: True)
    monkeypatch.setattr(explainer.retriever, "retrieve", retrieve)
    monkeypatch.setattr(explainer.retriever, "get", lambda kid: NOTE if kid == "trees" else None)
    generator = AsyncMock(side_effect=complete)
    monkeypatch.setattr(explainer, "complete_json", generator)
    out = run(explainer.answer_question("What helps cool a dense neighbourhood?"))
    assert out["answer_status"] == status
    assert [c["knowledge_id"] for c in out["citations"]] == (["trees"] if status == "answered" else [])
    assert "private provider detail" not in json.dumps(out)
    if scenario in {"empty", "filtered", "retrieval"}:
        generator.assert_not_awaited()


def test_provider_exhaustion_is_bounded_and_logs_only_safe_fields(monkeypatch, caplog):
    req = httpx.Request("POST", "https://example.org")
    failures = [
        httpx.HTTPStatusError("private body", request=req, response=httpx.Response(
            429, headers={"Retry-After": "1"}, json={"error": {"status": "RESOURCE_EXHAUSTED", "message": "private body"}}
        )),
        httpx.ReadTimeout("private timeout", request=req),
        httpx.HTTPStatusError("private body", request=req, response=httpx.Response(
            403, json={"error": {"code": "permissions_error", "message": "private body"}}
        )),
    ]
    monkeypatch.setattr(llm, "configured_providers", lambda: [("gemini", "test"), ("groq", "test")])
    monkeypatch.setattr(llm, "_CACHE", {})
    monkeypatch.setattr(llm, "_COOLDOWN", {})
    call, sleep = AsyncMock(side_effect=failures), AsyncMock()
    monkeypatch.setattr(llm, "_call", call)
    monkeypatch.setattr(llm.asyncio, "sleep", sleep)
    with caplog.at_level(logging.WARNING), pytest.raises(llm.LLMUnavailable):
        run(llm.complete_json("system", "question"))
    assert [c.args[0] for c in call.await_args_list] == ["gemini", "gemini", "groq"]
    sleep.assert_awaited_once_with(1.5)
    assert "RESOURCE_EXHAUSTED" in caplog.text and "permissions_error" in caplog.text
    assert "private" not in caplog.text


@pytest.mark.parametrize("first,second", [("gemini", "groq"), ("groq", "gemini")])
def test_provider_fallback_can_still_answer(monkeypatch, first, second):
    monkeypatch.setattr(llm, "configured_providers", lambda: [(first, "test"), (second, "test")])
    monkeypatch.setattr(llm, "_CACHE", {})
    monkeypatch.setattr(llm, "_COOLDOWN", {})
    req = httpx.Request("POST", "https://example.org")
    error = httpx.HTTPStatusError("failure", request=req, response=httpx.Response(400))
    call = AsyncMock(side_effect=[error, ({"answer": "OK"}, {"provider": second})])
    monkeypatch.setattr(llm, "_call", call)
    answer, meta = run(llm.complete_json("system", "question"))
    assert answer["answer"] == "OK"
    assert meta["provider"] == second and first in meta["fallback_from"]


def test_required_index_reports_empty_or_missing_table():
    from unittest.mock import MagicMock
    from app.services.rag.corpus import CorpusUnavailable
    from app.services.rag.readiness import verify_document_index

    engine = MagicMock()
    conn = engine.connect.return_value.__enter__.return_value
    for results, message in [
        ([None], "missing_rag_items"),
        (["rag_items", None], "missing_rag_meta"),
        (["rag_items", "rag_meta", None], "empty_document_index"),
        (["rag_items", "rag_meta", 1, {}], "embedding_metadata_mismatch"),
    ]:
        conn.execute.return_value.scalar.side_effect = results
        with pytest.raises(CorpusUnavailable, match=message):
            verify_document_index(engine, MagicMock(), 2164)


def test_required_vectors_do_not_silently_fall_back(monkeypatch):
    from types import SimpleNamespace
    from app.core import config
    from app.services.rag import retriever
    from app.services.rag.corpus import CorpusUnavailable

    monkeypatch.setattr(config, "get_settings", lambda: SimpleNamespace(rag_required_passages=2164))
    monkeypatch.setattr(retriever, "_embedder", lambda: SimpleNamespace(dim=3, embed_query=lambda q: [1, 0, 0]))
    monkeypatch.setattr(retriever, "_store", lambda: None)
    with pytest.raises(CorpusUnavailable, match="required_vector_store_unavailable"):
        retriever._vector_scores("vegetation")
