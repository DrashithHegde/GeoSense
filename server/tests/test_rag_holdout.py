import json
from pathlib import Path
from unittest.mock import patch

import pytest

from scripts import eval_rag, rag_holdout


NOTE = {"knowledge_id": "note-example", "kind": "note", "content": "Curated text"}
PASSAGE = {"knowledge_id": "usgs_landsat_c2l2_guide:p9:2", "kind": "passage",
           "doc_id": "usgs_landsat_c2l2_guide", "page": 9, "content": "Test passage",
           "source": "USGS Landsat science product guide", "url": "https://example.org/source"}


def row(category="mixed", **updates):
    return {"id": "holdout-test", "q": "An independent question?", "category": category,
            "dataset_version": "test-v1", "annotation_status": "reviewed", "reviewer": "tester",
            "note_ids": [NOTE["knowledge_id"]], "passage_ids": [PASSAGE["knowledge_id"]],
            "evidence_sufficiency": "sufficient", **updates}


def test_resolves_note_and_passage_labels_by_exact_id():
    rag_holdout.validate([row()], [NOTE, PASSAGE])
    for labels in (["usgs_landsat_c2l2_guide"], [NOTE["knowledge_id"]]):
        with pytest.raises(ValueError, match="unknown or wrong-kind passage ID"):
            rag_holdout.validate([row(passage_ids=labels)], [NOTE, PASSAGE])
    with pytest.raises(ValueError, match="source metadata"):
        rag_holdout.validate([row()], [NOTE, {**PASSAGE, "page": None}])


@pytest.mark.parametrize("updates, error", [
    ({"passage_ids": None}, "explicit list"),
    ({"passage_ids": []}, "disagree"),
    ({"city": "elsewhere"}, "unknown city"),
    ({"reviewer": ""}, "require reviewed status"),
    ({"id": "dev-001"}, "holdout query ID"),
])
def test_annotation_schema(updates, error):
    with pytest.raises(ValueError, match=error):
        rag_holdout.validate([row(**updates)], [NOTE, PASSAGE])


def test_pending_missing_and_reviewed_empty_are_distinct():
    pending = row(annotation_status="pending", reviewer="", note_ids=None, passage_ids=None,
                  evidence_sufficiency=None)
    rag_holdout.validate([pending], [NOTE, PASSAGE])
    with pytest.raises(ValueError, match="pending"):
        rag_holdout.validate([pending], [NOTE, PASSAGE], require_review=True)
    with pytest.raises(ValueError, match="explicit"):
        rag_holdout.validate([{k: v for k, v in pending.items() if k != "note_ids"}], [NOTE, PASSAGE])
    negative = row("insufficient", note_ids=[], passage_ids=[], evidence_sufficiency="insufficient")
    rag_holdout.validate([negative], [NOTE, PASSAGE])
    with pytest.raises(ValueError, match="disagree"):
        rag_holdout.validate([{**negative, "note_ids": [NOTE["knowledge_id"]]}], [NOTE, PASSAGE])


def test_holdout_overlap_with_either_exploratory_set_or_corpus_is_rejected():
    for path in (eval_rag.QUESTIONS, eval_rag.PILOT):
        excluded = eval_rag.load_questions(path)
        with pytest.raises(ValueError, match="exact match"):
            rag_holdout.validate([row(q=" " + excluded[0]["q"].upper() + " ")], [NOTE, PASSAGE], excluded)
    with pytest.raises(ValueError, match="exact match"):
        rag_holdout.validate([row(q=PASSAGE["content"])], [NOTE, PASSAGE])


def test_corpus_fingerprint_is_order_invariant_and_content_sensitive():
    digest = rag_holdout.corpus_fingerprint([NOTE, PASSAGE])
    assert digest == rag_holdout.corpus_fingerprint([PASSAGE, NOTE])
    assert digest != rag_holdout.corpus_fingerprint([NOTE, {**PASSAGE, "page": 8}])


def test_holdout_results_keep_traceable_rankings_and_score_abstention_separately(tmp_path):
    positive = row()
    negative = row("insufficient", id="holdout-negative", q="Unsupported request?", note_ids=[],
                   passage_ids=[], evidence_sufficiency="insufficient")

    def retrieve(q, **kwargs):
        if q == negative["q"] and kwargs.get("strict"):
            return []
        return [PASSAGE, NOTE]

    with patch.object(eval_rag.retriever, "load_items", return_value=(NOTE, PASSAGE)), \
         patch.object(eval_rag.retriever, "retrieve", side_effect=retrieve):
        report = eval_rag.evaluate("hybrid", include_passages=True, questions=[positive, negative],
                                  reviewed_holdout=True)
    assert report["scored_questions"] == 1
    assert report["by_category"]["insufficient"]["exact_item_metrics"] is None
    assert report["by_evidence_type"]["passage"]["indexed_relevance_judgments"] == 1
    assert report["evidence_gate"]["correct_abstentions"]["rate"]["mean"] == 1.0
    assert "metrics" not in report["per_query"][1]
    assert report["per_query"][1]["retrieved"]
    file = tmp_path / "report.json"
    eval_rag.write_json(file, report)
    evidence = json.loads(file.read_text(encoding="utf-8"))["per_query"][0]["ranked_evidence"][0]
    assert {k: evidence[k] for k in ("knowledge_id", "page", "url", "source", "doc_id")} == {
        k: PASSAGE[k] for k in ("knowledge_id", "page", "url", "source", "doc_id")
    }
    catalog_passage = next(x for x in rag_holdout.annotation_catalog([PASSAGE]))
    assert catalog_passage["page_kind"] == "one-based physical PDF page"
    assert catalog_passage["source_files"]


def test_bootstrap_is_seeded():
    metrics = [{"recall": x} for x in (0.0, 0.5, 1.0)]
    first = eval_rag.summarize(metrics)
    assert first == eval_rag.summarize(metrics)
    assert first["recall"] == {"mean": 0.5, "ci95": [0.0, 1.0]}


def test_checked_in_draft_is_unjudged_and_separate():
    draft = eval_rag.load_questions(eval_rag.SERVER_ROOT / "data" / "rag" / "holdout_v1.jsonl")
    excluded = eval_rag.load_questions(eval_rag.QUESTIONS) + eval_rag.load_questions(eval_rag.PILOT)
    rag_holdout.validate(draft, [], excluded)
    assert {cat: sum(q["category"] == cat for q in draft) for cat in rag_holdout.CATEGORIES} == {
        cat: 8 for cat in rag_holdout.CATEGORIES
    }
    assert all(q["annotation_status"] == "pending" for q in draft)
