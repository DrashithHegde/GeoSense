"""Read-only validation of a required PostgreSQL document index."""
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app.services.rag.corpus import CorpusUnavailable
from app.services.rag.vector_store import PgVectorStore, valid_query_vector


def verify_document_index(engine, model, expected_passages: int) -> dict:
    try:
        with engine.connect() as conn, conn.begin():
            conn.execute(text("SET TRANSACTION READ ONLY"))
            for name in ("rag_items", "rag_meta"):
                if not conn.execute(text("SELECT to_regclass(:name)"), {"name": name}).scalar():
                    raise CorpusUnavailable(f"missing_{name}")
            if not conn.execute(text("SELECT 1 FROM rag_items WHERE kind = 'passage' LIMIT 1")).scalar():
                raise CorpusUnavailable("empty_document_index")
            metadata = conn.execute(text("SELECT value FROM rag_meta WHERE key = 'store'")).scalar()
            if model is None:
                raise CorpusUnavailable("embedding_model_unavailable")
            if not isinstance(metadata, dict) or (metadata.get("embedder"), metadata.get("dim")) != (model.name, model.dim):
                raise CorpusUnavailable("embedding_metadata_mismatch")
            counts = conn.execute(text("""
                SELECT count(*) AS passages, count(distinct id) AS unique_ids,
                       count(*) FILTER (WHERE id IS NULL OR btrim(id) = '' OR doc_id IS NULL OR btrim(doc_id) = ''
                           OR page IS NULL OR page < 1 OR nullif(btrim(citation), '') IS NULL
                           OR nullif(btrim(title), '') IS NULL OR nullif(btrim(text), '') IS NULL
                           OR url IS NULL OR url !~ '^https?://[^[:space:]]+$') AS invalid_citations,
                       count(*) FILTER (WHERE embedding IS NULL OR vector_dims(embedding) <> :dim
                           OR NOT (vector_norm(embedding) > 0 AND vector_norm(embedding) < 'Infinity'::float8))
                           AS invalid_vectors
                FROM rag_items WHERE kind = 'passage'
            """), {"dim": model.dim}).mappings().one()
            if counts["passages"] != expected_passages or metadata.get("passages") != counts["passages"]:
                raise CorpusUnavailable("unexpected_document_count")
            if counts["unique_ids"] != counts["passages"] or counts["invalid_citations"] or counts["invalid_vectors"]:
                raise CorpusUnavailable("invalid_document_records")
            if metadata.get("items") != conn.execute(text("SELECT count(*) FROM rag_items")).scalar():
                raise CorpusUnavailable("vector_store_count_mismatch")
        probe = model.embed_query("vegetation and land surface temperature")
        if not valid_query_vector(probe, model.dim):
            raise CorpusUnavailable("embedding_probe_invalid")
        store = PgVectorStore(engine)
        if not store.search(probe, 1, kind="passage") or not store.search(probe, 1):
            raise CorpusUnavailable("vector_search_empty")
    except SQLAlchemyError as exc:
        state = getattr(exc.orig, "pgcode", None) or getattr(exc.orig, "sqlstate", None)
        raise CorpusUnavailable("rag_index_access_denied" if state == "42501" else "rag_index_read_failed") from exc
    return {"passages": counts["passages"], "valid_document_vectors": counts["passages"],
            "embedder": model.name, "dim": model.dim}
