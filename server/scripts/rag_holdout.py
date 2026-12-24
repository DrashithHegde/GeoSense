"""Annotation validation and read-only snapshot metadata for the RAG evaluator."""
from __future__ import annotations

import hashlib
import inspect
import json
import subprocess
from importlib.metadata import PackageNotFoundError, version

from app.core.cities import CITIES
from app.services.rag import corpus, embedder, retriever, vector_store

CATEGORIES = {
    "notes": (True, False), "documents": (False, True),
    "mixed": (True, True), "insufficient": (False, False),
}
JUDGMENT_FIELDS = {"note_ids": "note", "passage_ids": "passage"}


def fingerprint(value) -> str:
    canonical = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def corpus_fingerprint(items) -> str:
    return fingerprint(sorted(items, key=lambda item: item["knowledge_id"]))


def normalize(question: str) -> str:
    return " ".join(question.casefold().split())


def validate(rows, items, excluded=(), *, require_review=False):
    """Resolve reviewed labels against the full corpus before comparing corpus scopes."""
    lookup = {item["knowledge_id"]: item for item in items}
    sources = {doc["id"]: doc for doc in corpus.load_sources()}
    excluded_text = {normalize(row["q"]) for row in excluded}
    item_text = {normalize(item[field]) for item in items for field in ("content", "title") if item.get(field)}
    seen, questions = set(), set()
    dataset_versions = set()
    if not rows:
        raise ValueError("Holdout is empty")
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Each holdout row must be an object")
        qid = row.get("id")
        q = row.get("q")
        dataset_version = row.get("dataset_version")
        if not isinstance(qid, str) or not qid.startswith("holdout-") or qid in seen:
            raise ValueError(f"Invalid or duplicate holdout query ID: {qid!r}")
        if not isinstance(q, str) or not q.strip():
            raise ValueError(f"{qid}: question is required")
        normalized = normalize(q)
        if normalized in questions or normalized in excluded_text or normalized in item_text:
            raise ValueError(f"{qid}: duplicate question or exact match with an excluded split or corpus item")
        seen.add(qid)
        questions.add(normalized)
        if not isinstance(dataset_version, str) or not dataset_version.strip():
            raise ValueError(f"{qid}: dataset_version is required")
        dataset_versions.add(dataset_version)
        category = row.get("category")
        if not isinstance(category, str) or category not in CATEGORIES:
            raise ValueError(f"{qid}: unknown query category")
        city = row.get("city")
        if city is not None and (not isinstance(city, str) or city not in CITIES):
            raise ValueError(f"{qid}: unknown city")
        if "gold" in row:
            raise ValueError(f"{qid}: use separate note_ids and passage_ids")
        for field in ("reviewer", "rationale"):
            if row.get(field) is not None and not isinstance(row[field], str):
                raise ValueError(f"{qid}: {field} must be text")
        if any(field not in row for field in JUDGMENT_FIELDS) or "evidence_sufficiency" not in row:
            raise ValueError(f"{qid}: both relevance fields and evidence_sufficiency must be explicit")
        judgments = [row[field] for field in JUDGMENT_FIELDS]
        status = row.get("annotation_status")
        sufficiency = row["evidence_sufficiency"]
        if status == "pending":
            if judgments != [None, None] or sufficiency is not None:
                raise ValueError(f"{qid}: pending judgments and sufficiency must be null")
            if require_review:
                raise ValueError(f"{qid}: independent annotation is pending")
            continue
        if status != "reviewed" or not (row.get("reviewer") or "").strip():
            raise ValueError(f"{qid}: completed judgments require reviewed status and a reviewer")
        for (field, kind), labels in zip(JUDGMENT_FIELDS.items(), judgments, strict=True):
            if not isinstance(labels, list) or any(not isinstance(label, str) for label in labels):
                raise ValueError(f"{qid}: {field} must be an explicit list of stable IDs")
            if len(set(labels)) != len(labels):
                raise ValueError(f"{qid}: duplicate labels in {field}")
            for label in labels:
                item = lookup.get(label)
                if item is None or item["kind"] != kind:
                    raise ValueError(f"{qid}: unknown or wrong-kind {kind} ID {label!r}")
                if kind == "passage" and not (
                    item.get("doc_id") in sources and type(item.get("page")) is int and item["page"] > 0
                    and item.get("source") and item.get("url")
                ):
                    raise ValueError(f"{qid}: passage {label!r} lacks traceable source metadata")
        expected = "insufficient" if category == "insufficient" else "sufficient"
        if sufficiency != expected or tuple(map(bool, judgments)) != CATEGORIES[category]:
            raise ValueError(f"{qid}: relevance labels and sufficiency disagree with the query category")
    if len(dataset_versions) != 1:
        raise ValueError("Holdout mixes dataset versions")
    if require_review and {row["category"] for row in rows} != set(CATEGORIES):
        raise ValueError("A complete holdout requires all four query categories")


def item_record(item):
    return {key: item.get(key) for key in (
        "knowledge_id", "kind", "doc_id", "title", "page", "source", "url", "source_type",
        "publisher", "year", "doi", "city", "score",
    )}


def annotation_catalog(items):
    sources = {doc["id"]: doc for doc in corpus.load_sources()}
    for item in sorted(items, key=lambda item: item["knowledge_id"]):
        doc = sources.get(item.get("doc_id"), {})
        yield {**item_record(item), "content": item["content"], "source_files": doc.get("urls", []),
               "page_kind": {"pdf": "one-based physical PDF page", "html": "600-word extraction segment"}.get(doc.get("type"))}


def snapshot(items, server_root):
    model = embedder.get_embedder()
    if model is None:
        raise ValueError("The frozen comparison requires the local embedding model")
    store = retriever._store()
    if not isinstance(store, vector_store.PgVectorStore):
        raise ValueError("The frozen comparison requires the local pgvector store")
    from sqlalchemy import text

    with store.engine.connect() as conn:
        rows = conn.execute(text("SELECT id, kind, embedding::text FROM rag_items ORDER BY id")).all()
        pgvector_version = conn.execute(text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")).scalar_one()
        index_definitions = conn.execute(text(
            "SELECT indexdef FROM pg_indexes WHERE schemaname = current_schema() "
            "AND tablename = 'rag_items' ORDER BY indexname"
        )).scalars().all()
    if {(row[0], row[1]) for row in rows} != {(item["knowledge_id"], item["kind"]) for item in items}:
        raise ValueError("Indexed vector IDs and kinds differ from the active retrieval corpus")
    files = [f"app/services/rag/{name}" for name in
             ("retriever.py", "embedder.py", "vector_store.py", "corpus.py", "corpus_sources.json")]
    files.append("app/core/cities.py")
    model_files = sorted(embedder.MODEL_DIR.glob("**/snapshots/*/model*.onnx"))
    if model.name != "bge-small-en-v1.5" or len(model_files) != 1:
        raise ValueError("Expected a single local BGE v1.5 ONNX snapshot")
    model_path = model_files[0]
    package_versions = {}
    for name in ("fastembed", "onnxruntime", "onnxruntime-gpu", "numpy", "tokenizers"):
        try:
            package_versions[name] = version(name)
        except PackageNotFoundError:
            continue
    bm25 = retriever.BM25([])
    return {
        "corpus_sha256": corpus_fingerprint(items),
        "vectors_sha256": fingerprint([list(row) for row in rows]),
        "counts": {"notes": sum(item["kind"] == "note" for item in items),
                   "passages": sum(item["kind"] == "passage" for item in items),
                   "documents": len({item["doc_id"] for item in items if item["kind"] == "passage"})},
        "git_head": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=server_root, text=True).strip(),
        "retrieval_files_sha256": {name: corpus.sha256(server_root / name) for name in files},
        "embedding": {"model": embedder.BGE_MODEL, "snapshot_revision": model_path.parent.name,
                      "files_sha256": {path.name: corpus.sha256(path) for path in sorted(model_path.parent.iterdir())
                                       if path.is_file()},
                      "dim": model.dim, "min_cos": model.min_cos, "query_prefix": embedder.BGE_QUERY_PREFIX,
                      "packages": package_versions},
        "ranking": {"bm25_k1": bm25.k1, "bm25_b": bm25.b, "dense_candidates": inspect.signature(
            retriever._vector_scores).parameters["k"].default, "rrf_k": retriever.RRF_K,
            "max_per_document": retriever.MAX_PER_DOC, "top_k": 5, "min_score": 0.0, "strict": False,
            "abstention_gate": {"hybrid": "strict keyword and semantic intersection", "min_score": 0.5},
            "dense_notes": "in-memory exact cosine", "dense_documents": "pgvector exact cosine",
            "dense_combined": store.kind, "hnsw_ef_search_at_60": 120, "pgvector_version": pgvector_version,
            "index_definitions": index_definitions},
    }
