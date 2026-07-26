import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.main import app
from app.services import metrics


class MetricsTests(unittest.TestCase):
    def test_metrics_are_low_cardinality_and_redacted(self):
        metrics.observe_retrieval("secret-owner", "unexpected-status", "secret-query-version")
        metrics.observe_retrieval_error("secret-owner", "raw database error with private text")
        metrics.observe_rerank("unexpected-rerank-status")
        metrics.observe_selected_candidates("secret-source", 2)
        with metrics.measure_stage("unknown-stage", "secret-source"):
            pass

        payload = metrics.render_metrics()[0].decode("utf-8")
        self.assertIn("interview_retrieval_requests_total", payload)
        self.assertIn('source="internal"', payload)
        self.assertIn('status="unavailable"', payload)
        self.assertIn('reason="unknown"', payload)
        self.assertNotIn("secret-owner", payload)
        self.assertNotIn("secret-source", payload)
        self.assertNotIn("raw database error", payload)
        self.assertNotIn("sourceKey", payload)
        self.assertNotIn("embedding_json", payload)
        self.assertNotIn("query_vector", payload)
        self.assertNotIn("secret-query-version", payload)
        self.assertNotIn("prompt", payload)

    def test_metrics_expose_expected_pipeline_dimensions(self):
        for stage, source in (
            ("embedding", "internal"),
            ("memory", "memory"),
            ("notion", "notion"),
            ("resume", "resume"),
            ("candidate_selection", "internal"),
            ("rerank", "internal"),
            ("llm", "internal"),
        ):
            with metrics.measure_stage(stage, source):
                pass

        for phase in ("analysis", "reference_answer", "legacy"):
            @metrics.measure_analysis(phase)
            def completed_phase():
                return None

            completed_phase()

        payload = metrics.render_metrics()[0].decode("utf-8")
        for stage in ("embedding", "memory", "notion", "resume", "candidate_selection", "rerank", "llm"):
            self.assertIn(f'stage="{stage}"', payload)
        for phase in ("analysis", "reference_answer", "legacy"):
            self.assertIn(f'phase="{phase}"', payload)

    def test_metrics_failure_does_not_escape_stage(self):
        with patch.object(metrics.RETRIEVAL_STAGE_DURATION, "labels", side_effect=RuntimeError("metrics down")):
            with metrics.measure_stage("notion", "notion"):
                pass
        metrics.observe_retrieval("notion", "hit", "fixed-labeled-v1")

    def test_analysis_timer_records_even_when_wrapped_function_fails(self):
        @metrics.measure_analysis("analysis")
        def failing_analysis():
            raise ValueError("expected test failure")

        with self.assertRaisesRegex(ValueError, "expected test failure"):
            failing_analysis()

    def test_metrics_endpoint_returns_prometheus_text(self):
        response = TestClient(app).get("/metrics")
        self.assertEqual(response.status_code, 200)
        self.assertIn("text/plain", response.headers["content-type"])
        self.assertIn("# TYPE interview_retrieval_requests_total counter", response.text)
        self.assertNotIn("sourceKey", response.text)
        self.assertNotIn("owner_id", response.text)


if __name__ == "__main__":
    unittest.main()
