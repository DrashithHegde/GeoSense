"""Retrieval quality check for the GeoSense knowledge (notes + document passages).

The development set has 49 note-labeled questions. The reviewed holdout uses exact note and
passage IDs. Document-proxy hits are reported only as legacy exploratory metrics.

Reported per retrieval mode (bm25 / embed / hybrid) and per corpus (notes / documents / both):
  Exact-item Recall@5, Precision@5, MRR@5, and nDCG@5 with query-bootstrap intervals.
  Historical first-hit metrics remain in the JSON for backwards compatibility.
The development run defaults to data/rag/retrieval_eval.json. Other splits require --out.

    python scripts/eval_rag.py
"""
from __future__ import annotations

import json
import argparse
import math
import time
import sys
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

SERVER_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SERVER_ROOT))

from app.services.rag import retriever  # noqa: E402
from scripts import rag_holdout  # noqa: E402

QUESTIONS = SERVER_ROOT / "app" / "services" / "rag" / "eval_questions.jsonl"
PILOT = QUESTIONS.with_name("eval_passage_pilot.jsonl")
OUT = SERVER_ROOT / "data" / "rag" / "retrieval_eval.json"


def _correct(item: dict, gold: list[str]) -> bool:
    return item["knowledge_id"] in gold or any(g in (item.get("supports") or []) for g in gold)


def load_questions(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def query_metrics(ids: list[str], gold: set[str], k: int) -> dict:
    seen = set()
    relevance = []
    for kid in ids[:k]:
        relevance.append(kid in gold and kid not in seen)
        seen.add(kid)
    dcg = sum(1 / math.log2(i + 2) for i, hit in enumerate(relevance) if hit)
    ideal = sum(1 / math.log2(i + 2) for i in range(min(len(gold), k)))
    return {"hit_rate": float(any(relevance)), "recall": sum(relevance) / len(gold), "precision": sum(relevance) / k,
            "mrr": next((1 / (i + 1) for i, hit in enumerate(relevance) if hit), 0.0),
            "ndcg": dcg / ideal}


def bootstrap(values: list[float], draws: np.ndarray) -> dict:
    a = np.asarray(values, dtype=float)
    lo, hi = np.quantile(a[draws].mean(axis=1), [0.025, 0.975])
    return {"mean": float(a.mean()), "ci95": [float(lo), float(hi)]}


def summarize(metrics: list[dict]) -> dict | None:
    if not metrics:
        return None
    n = len(metrics)
    draws = np.random.default_rng(42).integers(0, n, size=(2000, n))
    return {key: bootstrap([r[key] for r in metrics], draws) for key in metrics[0]}


def slice_metrics(records: list[dict], allowed: set[str], k: int) -> dict:
    judgments = [set(row["indexed_gold"]) & allowed for row in records]
    metrics = [query_metrics(row["retrieved"], gold, k)
               for row, gold in zip(records, judgments, strict=True) if gold]
    return {"questions": len(records), "scored_questions": len(metrics),
            "indexed_relevance_judgments": sum(map(len, judgments)), "exact_item_metrics": summarize(metrics)}


def evaluate(mode: str, k: int = 5, include_passages: bool = False, questions: list[dict] | None = None,
             include_notes: bool = True, *, reviewed_holdout: bool = False) -> dict:
    qs = load_questions(QUESTIONS) if questions is None else questions
    if not qs or k < 1:
        raise ValueError("Evaluation requires questions and k >= 1")
    corpus = "notes + documents" if include_passages and include_notes else "notes only" if include_notes else "documents only"
    lookup = {d["knowledge_id"]: d for d in retriever.load_items()}
    ids = {kid for kid, d in lookup.items()
           if (include_notes and d["kind"] == "note") or (include_passages and d["kind"] == "passage")}
    hits, rr, misses, passage_hits = 0, 0.0, [], 0
    judged = []
    per_query = []
    for q in qs:
        gold = set(q["note_ids"] + q["passage_ids"]) if reviewed_holdout else set(q.get("gold") or [])
        present = gold & ids
        record = {"id": q.get("id"), "question": q["q"], "gold": sorted(gold), "indexed_gold": sorted(present)}
        per_query.append(record)
        trace = {}
        if reviewed_holdout:
            record.update(category=q["category"], evidence_sufficiency=q["evidence_sufficiency"],
                          gold_evidence=[rag_holdout.item_record(lookup[kid]) for kid in sorted(gold)])
            # This is a retrieval-only gate. It makes no inference about a generated answer.
            gated = retriever.retrieve(q["q"], k=k, city=q.get("city"), mode=mode, min_score=0.5,
                                       include_passages=include_passages, include_notes=include_notes, strict=True)
            record.update(abstained=not gated, evidence_gate=[rag_holdout.item_record(item) for item in gated])
            # Export all holdout rankings, including unanswerable and corpus-inapplicable queries.
            started = time.perf_counter()
            got = retriever.retrieve(q["q"], k=k, city=q.get("city"), mode=mode, min_score=0.0,
                                     include_passages=include_passages, include_notes=include_notes, trace=trace)
            record.update(latency_ms=1000 * (time.perf_counter() - started), retrieval=trace)
            record.update(retrieved=[item["knowledge_id"] for item in got],
                          ranked_evidence=[rag_holdout.item_record(item) for item in got])
            if q["evidence_sufficiency"] == "insufficient":
                record["status"] = "insufficient_evidence"
                continue
        if not present:
            record["status"] = ("not_applicable" if reviewed_holdout else
                                "insufficient_evidence" if q.get("review_status") == "no_evidence" else
                                "no_indexed_gold" if gold else "unjudged")
            continue
        if not reviewed_holdout:
            started = time.perf_counter()
            got = retriever.retrieve(q["q"], k=k, city=q.get("city"), mode=mode, min_score=0.0,
                                     include_passages=include_passages, include_notes=include_notes, trace=trace)
            record.update(latency_ms=1000 * (time.perf_counter() - started), retrieval=trace)
        retrieved = [d["knowledge_id"] for d in got]
        metrics = query_metrics(retrieved, present, k)
        judged.append(metrics)
        record.update(status="scored", retrieved=retrieved, metrics=metrics)
        if reviewed_holdout:
            continue
        rank = next((i + 1 for i, d in enumerate(got) if _correct(d, q["gold"])), None)
        if rank:
            hits += 1
            rr += 1.0 / rank
            passage_hits += int(got[rank - 1]["kind"] == "passage")
        else:
            misses.append({"question": q["q"], "expected": q["gold"], "got": [d["knowledge_id"] for d in got[:3]]})
    n = len(judged)
    report = {"mode": mode, "corpus": corpus, "questions": len(qs), "scored_questions": n,
              "no_indexed_gold": sum(r["status"] == "no_indexed_gold" for r in per_query),
              "unjudged_questions": sum(r["status"] == "unjudged" for r in per_query), "per_query": per_query,
              "relevance_judgments": sum(len(r["gold"]) for r in per_query),
              "indexed_relevance_judgments": sum(len(r["indexed_gold"]) for r in per_query)}
    timings = [row["latency_ms"] for row in per_query if "latency_ms" in row]
    report.update(retrieval_requests=len(timings),
                  degraded_requests=sum(bool(row.get("retrieval", {}).get("fallback_reason")) for row in per_query),
                  latency_ms_p50_p95=np.percentile(timings, [50, 95]).tolist() if timings else None)
    if reviewed_holdout:
        report["exact_item_metrics"] = summarize(judged)
        report["query_recall"] = [r["recall"] for r in judged]
        report["by_category"] = {category: slice_metrics([r for r in per_query if r["category"] == category], ids, k)
                                 for category in rag_holdout.CATEGORIES}
        report["by_evidence_type"] = {
            kind: slice_metrics(per_query, {kid for kid in ids if lookup[kid]["kind"] == kind}, k)
            for kind in ("note", "passage")
        }
        negatives = [r for r in per_query if r["status"] == "insufficient_evidence"]
        positives = [r for r in per_query if r["status"] == "scored"]
        report["evidence_gate"] = {
            "insufficient_queries": len(negatives),
            "correct_abstentions": summarize([{"rate": r["abstained"]} for r in negatives]),
            "answerable_applicable_queries": len(positives),
            "answerable_abstentions": summarize([{"rate": r["abstained"]} for r in positives]),
        }
        return report
    if not n:
        return {**report, "exact_item_metrics": None, "query_recall": [], "recall_at_5": None, "mrr": None}
    draws = np.random.default_rng(42).integers(0, n, size=(2000, n))
    by_query = {key: [r[key] for r in judged] for key in judged[0]}
    return {**report,
            "recall_at_5": round(hits / n, 3), "mrr": round(rr / n, 3),
            "legacy_metric_note": "recall_at_5 is the historical hit rate using document-level proxies",
            "first_hit_is_document_passage": passage_hits, "misses": misses,
            "exact_item_metrics": {key: bootstrap(vals, draws) for key, vals in by_query.items()},
            "query_recall": by_query["recall"]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    split = parser.add_mutually_exclusive_group()
    split.add_argument("--holdout", type=Path, help="Independently reviewed JSONL")
    split.add_argument("--prepare", type=Path, help="Validate the annotation draft and export a frozen manifest")
    split.add_argument("--pilot", action="store_true", help="Run the historical exploratory pilot")
    parser.add_argument("--snapshot", type=Path, help="Frozen manifest required for --holdout")
    parser.add_argument("--catalog", type=Path, help="Optional unranked JSONL source catalog for --prepare")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if (args.holdout or args.prepare or args.pilot) and not args.out:
        parser.error("Supply an explicit --out for the holdout, preparation, or pilot")
    if args.holdout and not args.snapshot:
        parser.error("--holdout requires the frozen --snapshot")
    if args.catalog and not args.prepare:
        parser.error("--catalog requires --prepare")
    path = args.holdout or args.prepare or (PILOT if args.pilot else QUESTIONS)
    protected = {p.resolve() for p in (QUESTIONS, PILOT, path, args.snapshot) if p}
    if any(p and p.resolve() in protected for p in (args.out, args.catalog)):
        parser.error("Output files must differ from all evaluation inputs")
    if args.catalog and args.catalog.resolve() == args.out.resolve():
        parser.error("The catalog and snapshot outputs must differ")
    questions = load_questions(path)
    if not questions or any(not isinstance(q, dict) or not isinstance(q.get("q"), str) or not q["q"].strip()
                            for q in questions):
        parser.error("Supply nonempty questions. The annotation template is not an evaluation set.")
    manifest = None
    if args.holdout or args.prepare:
        items = retriever.load_items()
        try:
            rag_holdout.validate(questions, items, load_questions(QUESTIONS) + load_questions(PILOT),
                                 require_review=bool(args.holdout))
            manifest = {
                "snapshot": rag_holdout.snapshot(items, SERVER_ROOT),
                "dataset_version": questions[0]["dataset_version"],
                "query_set_sha256": rag_holdout.fingerprint([{key: q.get(key) for key in ("id", "q", "city")}
                                                             for q in questions]),
            }
            if args.holdout and json.loads(args.snapshot.read_text(encoding="utf-8")) != manifest:
                raise ValueError("The current retrieval snapshot or question set differs from the frozen manifest")
        except ValueError as exc:
            parser.error(str(exc))
    if args.prepare:
        write_json(args.out, manifest)
        if args.catalog:
            args.catalog.parent.mkdir(parents=True, exist_ok=True)
            args.catalog.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n"
                                            for row in rag_holdout.annotation_catalog(items)), encoding="utf-8")
        print(f"Prepared {len(questions)} questions, corpus SHA-256 {manifest['snapshot']['corpus_sha256']}")
        return 0
    modes = ["bm25"] + (["embed", "hybrid"] if retriever.embeddings_available() else [])
    stats = retriever.corpus_stats()
    corpora = [("", False, True)] + ([("+docs", True, True), (":docs-only", True, False)] if stats["passages"] else [])
    results = {f"{m}{suffix}": evaluate(m, include_passages=p, include_notes=notes, questions=questions,
                                        reviewed_holdout=bool(args.holdout))
               for suffix, p, notes in corpora for m in modes}
    paired = {}
    for name, result in results.items():
        if result["mode"] == "bm25":
            continue
        baseline = results["bm25" + name[len(result["mode"]):]]
        n = result["scored_questions"]
        if n:
            draws = np.random.default_rng(42).integers(0, n, size=(2000, n))
            paired[name] = bootstrap(np.subtract(result["query_recall"], baseline["query_recall"]), draws)
    report = {"generated_at": datetime.now(timezone.utc).isoformat(), "retrieval_mode": retriever.retrieval_mode(),
              "knowledge_notes": stats["notes"], "document_passages": stats["passages"],
              "documents": stats["documents"], "store": stats["store"], "results": results,
              "split": "reviewed holdout" if args.holdout else "passage pilot / exploratory" if args.pilot
              else "development / exploratory",
              "primary_metric": "exact-item recall@5", "paired_recall_difference_vs_bm25": paired,
              "limitations": "Query bootstrap treats questions as independent. Exact overlap is checked; "
                             "semantic query and source leakage require review of the supplied judgments."}
    if manifest:
        report.update(manifest, reviewed_dataset_sha256=rag_holdout.fingerprint(questions))
    write_json(args.out or OUT, report)
    print(report["retrieval_mode"])
    for name, r in results.items():
        if r["exact_item_metrics"] is None:
            print(f"{name:18s} unscored (no applicable judged queries)")
            continue
        primary = r["exact_item_metrics"]["recall"]
        lo, hi = primary["ci95"]
        hit_rate = r["exact_item_metrics"]["hit_rate"]["mean"]
        print(f"{name:12s} Hit Rate@5 {hit_rate:.1%}   Exact Recall@5 {primary['mean']:.1%} (95% CI {lo:.1%} to {hi:.1%})")
    return 0


def write_json(path: Path, report: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    raise SystemExit(main())
