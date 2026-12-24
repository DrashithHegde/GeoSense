"""Hybrid retrieval over GeoSense's knowledge: curated notes + passages from source documents.

Items searched
  * 59 curated, cited knowledge notes (knowledge_base.jsonl) — short summaries the rules use.
  * Passages from authoritative documents (CPCB, WHO, NCAP, BMC, NDMA, papers…), ingested by
    scripts/ingest_corpus.py: ~180-word chunks with page numbers, so citations say "p. N".

Two rankers, fused with Reciprocal Rank Fusion (Cormack, Clarke & Büttcher, SIGIR 2009):
  1. BM25 keyword ranking (exact terms: "NDCI", "PM10", place names)
  2. Dense embeddings (bge-small-en-v1.5 via FastEmbed, or spaCy vectors as fallback), searched in
     pgvector (HNSW index, cosine) when the database has it, else in memory.
At most 2 passages per document are returned, so one long report cannot crowd out the rest.
Everything degrades gracefully: no corpus -> notes only; no embedding model -> BM25 only.
"""
from __future__ import annotations

import json
import logging
import math
import re
import unicodedata
from collections import Counter
from functools import lru_cache
from pathlib import Path
from typing import Any

KB_PATH = Path(__file__).parent / "knowledge_base.jsonl"
_TOKEN = re.compile(r"[a-z0-9]+(?:[.\-][a-z0-9]+)*")
_STOP = set("a an and are as at be by for from has have in is it its of on or that the this to was were with which "
            "not no than then there these those their can into over per also only more most what when why how where does do did would could should".split())
# Favour the leading ranks of each list. Selected on the 49-query development set.
RRF_K = 10
MAX_PER_DOC = 2


def tokenize(text: str) -> list[str]:
    text = unicodedata.normalize("NFKC", text).casefold()
    text = re.sub(r"[‐‑‒–—]", "-", text)
    text = re.sub(r"\bsub[- ]?indic(?:es|e)\b|\bsub[- ]?index\b", "subindex", text)
    # Split alphabetic compounds after canonicalizing sub-index. Keep PM2.5, Sentinel-2 and WHO intact.
    text = re.sub(r"(?<=[a-z])-(?=[a-z])", " ", text)
    return [t for t in _TOKEN.findall(text) if t not in _STOP and len(t) > 1]


class BM25:
    def __init__(self, docs: list[dict], k1: float = 1.4, b: float = 0.75):
        self.k1, self.b = k1, b
        self.tf = []
        for d in docs:
            # title + tags weighted x2 (curated keywords / document titles)
            toks = tokenize(d["content"]) + 2 * tokenize(d["title"] + " " + d.get("tags", ""))
            self.tf.append(Counter(toks))
        self.dl = [sum(c.values()) for c in self.tf]
        self.avgdl = sum(self.dl) / max(1, len(self.dl))
        df = Counter(t for c in self.tf for t in c)
        n = len(docs)
        self.idf = {t: math.log(1 + (n - f + 0.5) / (f + 0.5)) for t, f in df.items()}

    def score(self, query_tokens: list[str]) -> list[float]:
        out = []
        for tf, dl in zip(self.tf, self.dl):
            s = 0.0
            for t in query_tokens:
                if t in tf:
                    f = tf[t]
                    s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * dl / self.avgdl))
            out.append(s)
        return out


@lru_cache(maxsize=1)
def load_kb() -> tuple[dict, ...]:
    docs = []
    with KB_PATH.open(encoding="utf-8") as f:
        for line in f:
            if line.strip():
                d = json.loads(line)
                d.setdefault("kind", "note")
                docs.append(d)
    return tuple(docs)


def _passage_item(p: dict) -> dict:
    page = p.get("page")
    return {"knowledge_id": p["id"], "kind": "passage", "doc_id": p["doc_id"], "page": page,
            "title": f"{p['title']}, p. {page}" if page else p["title"], "content": p["text"],
            "source": p["citation"] + (f", p. {page}" if page else ""), "url": p.get("url"),
            "source_type": p.get("source_type"), "supports": p.get("supports", []), "tags": "",
            **{key: p.get(key) for key in ("city", "year", "publisher", "doi")}}


@lru_cache(maxsize=1)
def load_items() -> tuple[dict, ...]:
    """Notes + document passages (if the corpus has been ingested)."""
    from app.services.rag.corpus import load_passages, load_sources
    sources = {doc["id"]: doc for doc in load_sources()}
    items = {d["knowledge_id"]: d for d in load_kb()}
    for passage in load_passages():
        if not isinstance(passage, dict) or not all(
            isinstance(passage.get(key), str) and passage[key].strip()
            for key in ("id", "doc_id", "title", "citation", "text")
        ):
            continue
        doc = sources.get(passage["doc_id"], {})
        merged = dict(passage)
        for key in ("publisher", "year", "city"):
            if merged.get(key) is None:
                merged[key] = doc.get(key)
        if doc.get("landing"):
            merged["url"] = doc["landing"]
        item = _passage_item(merged)
        items.setdefault(item["knowledge_id"], item)
    return tuple(items.values())


@lru_cache(maxsize=1)
def _index() -> BM25:
    return BM25(list(load_items()))


@lru_cache(maxsize=2)
def _scoped_index(kind: str) -> tuple[tuple[dict, ...], BM25]:
    items = tuple(item for item in load_items() if item["kind"] == kind)
    return items, BM25(list(items))


@lru_cache(maxsize=1)
def _by_id() -> dict[str, dict]:
    return {d["knowledge_id"]: d for d in load_items()}


# ── embeddings ──────────────────────────────────────────────────────────────

def _embedder():
    from app.services.rag.embedder import get_embedder
    return get_embedder()


def embeddings_available() -> bool:
    return _embedder() is not None


@lru_cache(maxsize=1)
def _store():
    e = _embedder()
    if e is None:
        return None
    from app.services.rag.corpus import CorpusUnavailable
    from app.services.rag.vector_store import get_store
    store = get_store(e.name, e.dim)
    if store is not None:
        from app.services.rag.vector_store import embedding_fingerprint, MemoryStore
        items = load_items()
        meta = store.meta() or {}
        if meta.get("items") != len(items) or (isinstance(store, MemoryStore)
                and set(store.ids) != {item["knowledge_id"] for item in items}):
            raise CorpusUnavailable("vector_inventory_mismatch")
        fingerprint = meta.get("embedding_inputs_sha256")
        if fingerprint and fingerprint != embedding_fingerprint(items):
            raise CorpusUnavailable("stale_embedding_inputs")
        if not fingerprint:
            logging.getLogger(__name__).warning("Legacy vector index has no embedding input fingerprint")
    return store


@lru_cache(maxsize=1)
def _note_matrix():
    """Fallback when no vector store has been built: embed the notes in memory."""
    import numpy as np
    e = _embedder()
    notes = list(load_kb())
    return [d["knowledge_id"] for d in notes], (e.embed_docs([f"{d['title']}. {d.get('tags', '')}. {d['content']}"
                                                              for d in notes]) if notes else np.zeros((0, 1)))


def _vector_scores(query: str, k: int = 60, notes_only: bool = False, passages_only: bool = False) -> dict[str, float]:
    import numpy as np
    from app.core.config import get_settings
    from app.services.rag.corpus import CorpusUnavailable
    from app.services.rag.vector_store import PgVectorStore, valid_query_vector

    if notes_only and passages_only:
        return {}
    e = _embedder()
    if e is None:
        return {}
    q = np.asarray(e.embed_query(query))
    if not valid_query_vector(q, e.dim):
        return {}
    st = None if notes_only else _store()
    required = get_settings().rag_required_passages and not notes_only
    if required and not isinstance(st, PgVectorStore):
        raise CorpusUnavailable("required_vector_store_unavailable")
    if st is not None:
        try:
            if passages_only:
                if isinstance(st, PgVectorStore):
                    return st.search(q, k, kind="passage")
                return st.search(q, len(st.ids))
            return st.search(q, k)
        except Exception as exc:
            getattr(_store, "cache_clear", lambda: None)()
            reason = "pgvector_search_failed" if isinstance(st, PgVectorStore) else "vector_search_failed"
            raise CorpusUnavailable(reason) from exc
    if passages_only or (not notes_only and any(d["kind"] == "passage" for d in load_items())):
        raise CorpusUnavailable("document_vectors_unavailable")
    ids, m = _note_matrix()
    sims = m @ q
    return {ids[i]: float(sims[i]) for i in range(len(ids))}


def retrieval_mode() -> str:
    e = _embedder()
    n_pass = sum(1 for d in load_items() if d["kind"] == "passage")
    docs = len({d["doc_id"] for d in load_items() if d["kind"] == "passage"})
    corpus = f"{len(load_kb())} notes" + (f" + {n_pass} passages from {docs} documents" if n_pass else "")
    if e is None:
        return f"BM25 keyword only over {corpus}"
    try:
        st = _store()
    except Exception:
        return f"BM25 keyword only (vector index unavailable) over {corpus}"
    if n_pass and st is None:
        return f"BM25 keyword only (document vectors unavailable) over {corpus}"
    where = st.kind if st is not None else "in memory (notes only; corpus not ingested yet)"
    return f"hybrid BM25 + {e.name} embeddings ({where}), fused with RRF, over {corpus}"


def _ranks(scores: dict[str, float]) -> dict[str, int]:
    return {kid: i + 1 for i, kid in enumerate(sorted(scores, key=lambda kid: (-scores[kid], kid)))}


def retrieve(query: str, k: int = 6, city: str | None = None, must_include: list[str] | None = None,
             min_score: float = 0.5, mode: str = "auto", include_passages: bool = True,
             include_notes: bool = True, strict: bool = False, trace: dict | None = None) -> list[dict[str, Any]]:
    """Top-k knowledge items. mode: "auto" | "hybrid" | "bm25" | "embed" (the last three for the evaluation).
    strict=True keeps only items that match on keywords AND meaning (used for evidence shown to users)."""
    if k < 1 or not tokenize(query) or not (include_notes or include_passages):
        return []
    items = [d for d in load_items() if (include_passages or d["kind"] == "note") and (include_notes or d["kind"] != "note")]
    allowed = {d["knowledge_id"] for d in items}
    from app.services.rag.corpus import CorpusUnavailable
    try:
        all_items, index = (load_items(), _index()) if include_notes and include_passages else _scoped_index(
            "note" if include_notes else "passage")
        bm = {d["knowledge_id"]: s for d, s in zip(all_items, index.score(tokenize(query)))
              if d["knowledge_id"] in allowed and s > 0} if mode != "embed" else {}
    except Exception as exc:
        if trace is not None:
            trace.update(retrieval_error="bm25_search_failed")
        raise CorpusUnavailable("bm25_search_failed") from exc
    cos, model = {}, None
    if mode in ("auto", "hybrid", "embed") and items:
        try:
            if not embeddings_available():
                raise CorpusUnavailable("embedding_model_unavailable")
            model = _embedder()
            dense_scores = (_vector_scores(query, passages_only=True) if not include_notes else
                            _vector_scores(query) if include_passages else _vector_scores(query, notes_only=True))
            cos = dict(sorted(((kid, c) for kid, c in dense_scores.items() if kid in allowed),
                              key=lambda entry: (-entry[1], entry[0]))[:60])
            if len(cos) < min(60, len(allowed)) or not all(math.isfinite(c) for c in cos.values()):
                raise CorpusUnavailable("dense_results_incomplete")
        except Exception as exc:
            reason = str(exc) if isinstance(exc, CorpusUnavailable) else "dense_search_failed"
            if reason not in {"embedding_model_unavailable", "dense_results_incomplete", "vector_inventory_mismatch",
                              "stale_embedding_inputs", "document_vectors_unavailable", "required_vector_store_unavailable",
                              "pgvector_search_failed", "vector_search_failed"}:
                reason = "dense_search_failed"
            if trace is not None:
                trace.update(fallback_reason=reason, retrieval_mode="unavailable" if mode == "embed" else "bm25")
            logging.getLogger(__name__).warning("Dense retrieval unavailable (%s), mode=%s",
                                                reason, "unavailable" if mode == "embed" or strict else "bm25")
            if mode == "embed" or strict:
                if trace is not None:
                    trace.update(retrieval_mode="unavailable")
                return []
            cos, model = {}, None
    use_emb = model is not None
    min_cos = model.min_cos if use_emb else 1.0

    if mode == "bm25" or not use_emb:
        fused = {kid: s for kid, s in bm.items() if s >= min_score}
    elif mode == "embed":
        fused = {kid: c for kid, c in cos.items() if c >= min_cos}
    else:
        rb, rc = _ranks(bm), _ranks(cos)
        kw = {kid for kid, s in bm.items() if s >= min_score}
        sem = {kid for kid, c in cos.items() if c >= min_cos}
        # strict (used for evidence shown to the user): must match on keywords AND meaning
        cand = (kw & sem) if strict else (kw | sem)
        fused = {kid: (1.0 / (RRF_K + rb[kid]) if kid in rb else 0.0) + (1.0 / (RRF_K + rc[kid]) if kid in rc else 0.0)
                 for kid in cand}

    by_id = _by_id()
    own, others = _city_places(city)
    ranked = []
    for kid, s in fused.items():
        doc = by_id[kid]
        dcity = (doc.get("city") or "").lower()
        if dcity and city:
            if dcity in others:
                continue        # another study city's local context never explains this city
            if dcity not in own:
                s *= 0.6        # other places only if very relevant
        ranked.append((s, doc))
    ranked.sort(key=lambda x: (-x[0], x[1]["knowledge_id"]))
    chosen, per_doc = [], Counter()
    for s, d in ranked:
        if d["kind"] == "passage":
            if per_doc[d["doc_id"]] >= MAX_PER_DOC:
                continue
            per_doc[d["doc_id"]] += 1
        chosen.append((s, d))
        if len(chosen) >= k:
            break
    ids = {d["knowledge_id"] for _, d in chosen}
    for kid in must_include or []:
        if kid not in ids and kid in by_id:
            chosen.append((0.0, by_id[kid]))
            ids.add(kid)
    if trace is not None:
        candidates = bm.keys() | cos.keys()
        trace.update(bm25=len(bm), dense=len(cos), notes=sum(by_id[kid]["kind"] == "note" for kid in candidates),
                     passages=sum(by_id[kid]["kind"] == "passage" for kid in candidates),
                     embedding_model=model.name if use_emb else None,
                     retrieval_mode="hybrid" if use_emb and mode in ("auto", "hybrid") else mode if use_emb else "bm25")
    return [{**d, "score": round(float(s), 4)} for s, d in chosen]


def _city_places(city: str | None) -> tuple[set[str], set[str]]:
    """(place names of `city`, place names of the other study cities), lower-case. `city` may be a
    city id ("delhi") or a place name ("Thane")."""
    if not city:
        return set(), set()
    from app.core.cities import CITIES
    c = city.lower()
    mine = next((x for x in CITIES.values()
                 if c == x.id or c in {p.lower() for p in x.knowledge_places}), None)
    if mine is None:
        return {c}, set()
    own = {p.lower() for p in mine.knowledge_places}
    others = {p.lower() for x in CITIES.values() if x.id != mine.id for p in x.knowledge_places} - own
    return own, others


def get(knowledge_id: str) -> dict | None:
    return _by_id().get(knowledge_id)


def corpus_stats() -> dict[str, Any]:
    from app.services.rag.vector_store import META
    items = load_items()
    meta = json.loads(META.read_text()) if META.exists() else None
    return {"notes": sum(1 for d in items if d["kind"] == "note"),
            "passages": sum(1 for d in items if d["kind"] == "passage"),
            "documents": len({d["doc_id"] for d in items if d["kind"] == "passage"}),
            "store": meta}
