import json
from pathlib import Path
import tempfile
import unittest

from app.services.notion_real_eval import (
    NotionEvalQuery,
    NotionRealEvalError,
    RetrievalRun,
    assert_report_safe,
    build_engineering_summary,
    build_synthetic_queries,
    check_current_v2_corpus,
    check_paired_corpus,
    evaluate_retrieval,
    evaluate_rollout_gate,
    load_query_plan,
    metric_delta,
)
from app.services.notion_retrieval import (
    NotionKnowledgeChunk,
    NotionPageRecord,
    NotionSearchHit,
)


def page(page_id="page-1", *, edited="t1", content_hash="page-hash"):
    return NotionPageRecord(
        owner_id=1,
        notion_database_id="db-private",
        page_id=page_id,
        title=f"Page {page_id}",
        url=f"https://private.invalid/{page_id}",
        last_edited_time=edited,
        content="private body",
        content_hash=content_hash,
    )


def chunk(page_id="page-1", *, chunk_index=0, path=("Page", "Section")):
    return NotionKnowledgeChunk(
        owner_id=1,
        notion_database_id="db-private",
        page_id=page_id,
        title=f"Page {page_id}",
        url=f"https://private.invalid/{page_id}",
        last_edited_time="t1",
        content_hash="page-hash",
        chunk_index=chunk_index,
        content="private body",
        heading_path=path,
        heading_path_text=" > ".join(path),
        section_title=path[-1],
        heading_level=2,
        chunking_version="parent-child-v1",
        parent_id=f"interview-notion-parent:1:db-private:{page_id}:0:0",
    )


def hit(page_id="page-1", *, chunk_index=0, path=("Page", "Section"), score=1.0):
    return NotionSearchHit(
        page_id=page_id,
        title=f"Page {page_id}",
        url=f"https://private.invalid/{page_id}",
        last_edited_time="t1",
        content_hash="page-hash",
        chunk_index=chunk_index,
        content="private body",
        score=score,
        heading_path=path,
        heading_path_text=" > ".join(path),
        section_title=path[-1],
        heading_level=2,
        chunking_version="parent-child-v1",
        parent_id="parent-1",
        parent_content="hydrated private body",
    )


class NotionRealEvalTests(unittest.TestCase):
    def test_query_plan_is_private_data_free_and_materializes_real_metadata(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "queries.json"
            path.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "datasetVersion": "notion-chunking-v1",
                        "probes": [
                            {"kind": "page_title", "maxQueries": 1},
                            {"kind": "heading_path", "maxQueries": 1},
                            {"kind": "no_match", "maxQueries": 1},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            version, probes = load_query_plan(path)

        queries = build_synthetic_queries([chunk()], probes)
        self.assertEqual(version, "notion-chunking-v1")
        self.assertEqual(len(queries), 3)
        self.assertNotIn("private body", queries[0].text)
        self.assertTrue(queries[-1].no_match)
        self.assertTrue(all(query.query_id.count(":") == 0 for query in queries))

    def test_invalid_query_plan_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "queries.json"
            path.write_text(
                json.dumps({"version": 1, "datasetVersion": "wrong", "probes": []}),
                encoding="utf-8",
            )
            with self.assertRaisesRegex(NotionRealEvalError, "query_plan_dataset_invalid"):
                load_query_plan(path)

    def test_paired_corpus_checks_page_hash_and_edit_time(self):
        pages = [page()]
        self.assertTrue(check_paired_corpus(pages, [chunk()]).matches)
        self.assertFalse(check_paired_corpus([page(edited="t2")], [chunk()]).matches)
        self.assertFalse(check_paired_corpus([page(content_hash="new")], [chunk()]).matches)

    def test_current_v2_corpus_checks_expected_chunk_metadata(self):
        self.assertTrue(check_current_v2_corpus([page()], [chunk()], [chunk()]).matches)
        stale = chunk()
        stale = NotionKnowledgeChunk(
            **{**stale.__dict__, "content_hash": "new-chunk-hash"}
        )
        result = check_current_v2_corpus([page()], [stale], [chunk()])
        self.assertFalse(result.matches)
        self.assertEqual(result.reason, "stale_corpus_v2_metadata")

    def test_metrics_and_delta_capture_rank_improvement(self):
        query = NotionEvalQuery(
            query_id="heading_001",
            text="Section",
            target_page_ids=frozenset({"page-1"}),
            target_heading_paths=frozenset({("Page", "Section")}),
            target_source_keys=frozenset({"notion:page-1:0"}),
        )
        baseline = {
            query.query_id: RetrievalRun(
                status="hit",
                hits=(hit("page-other", score=0.9), hit(score=0.8)),
            )
        }
        optimized = {
            query.query_id: RetrievalRun(status="hit", hits=(hit(score=0.9),))
        }
        baseline_metrics = evaluate_retrieval([query], baseline)
        optimized_metrics = evaluate_retrieval([query], optimized)
        delta = metric_delta(baseline_metrics, optimized_metrics)
        self.assertEqual(baseline_metrics["pageRecallAt5"], 1.0)
        self.assertEqual(optimized_metrics["sectionRecallAt1"], 1.0)
        self.assertGreater(delta["mrrAt5"], 0)
        self.assertGreater(delta["ndcgAt5"], 0)

    def test_gate_passes_only_when_hydration_and_scope_are_safe(self):
        baseline = {
            "pageRecallAt5": 1.0,
            "sectionRecallAt5": 0.0,
            "mrrAt5": 0.5,
            "ndcgAt5": 0.5,
        }
        optimized = {
            "pageRecallAt5": 1.0,
            "sectionRecallAt5": 1.0,
            "mrrAt5": 1.0,
            "ndcgAt5": 1.0,
            "headingPathAccuracy": 1.0,
            "noMatchFalsePositiveRateAt3": 0.0,
        }
        delta = metric_delta(baseline, optimized)
        engineering = {
            "hydrationSuccessRate": 1.0,
            "citationTraceabilityRate": 1.0,
            "childVectorCoverageRate": 1.0,
            "retrievalFailureCount": 0,
        }
        status, eligible, failures = evaluate_rollout_gate(
            baseline,
            optimized,
            delta,
            engineering,
            query_count=10,
            min_query_count=10,
            corpus_matches=True,
            scope_negative_passed=True,
        )
        self.assertEqual(status, "passed")
        self.assertTrue(eligible)
        self.assertEqual(failures, [])

        failed_status, failed_eligible, failed_reasons = evaluate_rollout_gate(
            baseline,
            optimized,
            delta,
            {
                "hydrationSuccessRate": 0.5,
                "citationTraceabilityRate": 1.0,
                "childVectorCoverageRate": 1.0,
                "retrievalFailureCount": 0,
            },
            query_count=10,
            min_query_count=10,
        )
        self.assertEqual(failed_status, "failed")
        self.assertFalse(failed_eligible)
        self.assertIn("parent_hydration_incomplete", failed_reasons)

    def test_engineering_summary_requires_hydrated_parent_and_stable_citation(self):
        runs = {
            "q1": RetrievalRun(status="hit", hits=(hit(),), latency_ms=4.0),
            "q2": RetrievalRun(status="unavailable", reason="transport", latency_ms=8.0),
        }
        summary = build_engineering_summary(runs, query_count=2)
        self.assertEqual(summary["hydrationSuccessRate"], 1.0)
        self.assertEqual(summary["citationTraceabilityRate"], 1.0)
        self.assertEqual(summary["retrievalFailureCount"], 1)
        self.assertEqual(summary["p95LatencyMs"], 8.0)

    def test_report_privacy_scan_rejects_private_fields(self):
        assert_report_safe({"pageCount": 1, "corpusFingerprint": "sha256:abc"})
        with self.assertRaisesRegex(NotionRealEvalError, "report_privacy_scan_failed"):
            assert_report_safe({"content": "private body"})
        with self.assertRaisesRegex(NotionRealEvalError, "report_privacy_scan_failed"):
            assert_report_safe({"sourceUrl": "https://private.invalid/page"})


if __name__ == "__main__":
    unittest.main()
