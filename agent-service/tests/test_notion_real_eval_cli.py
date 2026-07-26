import argparse
import unittest

from evals.run_notion_parent_child_real_eval import (
    _failure_report,
    _V1_EVAL_MAPPING_FIELDS,
    _parser,
    _resolve,
    mapping_ready,
    preflight,
    RealEvalError,
)
from app.services.elasticsearch_notion_index import notion_index_mapping


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError("http error")

    def json(self):
        return self._payload


class FakeClient:
    def __init__(self, *, v2_aliases=None):
        self.v2_aliases = v2_aliases or {}

    def get(self, url, headers):
        if url.endswith("/_alias/private_notion_chunks_current"):
            return FakeResponse({"private_notion_chunks_v2": {"aliases": {"private_notion_chunks_current": {}}}})
        if url.endswith("/private_notion_chunks_v1_eval/_alias"):
            return FakeResponse({"private_notion_chunks_v1_eval": {"aliases": self.v2_aliases}})
        if url.endswith("/private_notion_chunks_v1_eval/_mapping"):
            return FakeResponse({
                "private_notion_chunks_v1_eval": {
                    "mappings": {
                        "dynamic": "strict",
                        "properties": {field: {} for field in _V1_EVAL_MAPPING_FIELDS},
                    }
                }
            })
        if url.endswith("/private_notion_chunks_v2/_mapping"):
            return FakeResponse({"private_notion_chunks_v2": notion_index_mapping()})
        raise AssertionError(url)


class NotionRealEvalCliTests(unittest.TestCase):
    def test_cli_requires_explicit_reset_confirmation(self):
        args = _parser().parse_args(
            ["--mode", "real", "--output", "/private/tmp/eval.json"]
        )
        settings = argparse.Namespace(
            notion_interview_knowledge_database_id="db-private",
            notion_token="token",
            elasticsearch_url="http://localhost:9200",
            elasticsearch_api_key="",
            embedding_provider="local_deterministic",
        )
        with self.assertRaisesRegex(RealEvalError, "reset_v1_eval_confirmation_required"):
            _resolve(args, settings)

    def test_preflight_accepts_v2_alias_and_unaliased_v1_eval(self):
        client = FakeClient()
        preflight(client, base_url="http://es", api_key="")
        self.assertTrue(mapping_ready(client, base_url="http://es", api_key=""))

    def test_preflight_rejects_v1_eval_alias(self):
        client = FakeClient(v2_aliases={"private_notion_chunks_current": {}})
        with self.assertRaisesRegex(RealEvalError, "v1_eval_target_has_alias"):
            preflight(client, base_url="http://es", api_key="")

    def test_failure_report_has_only_safe_aggregate_fields(self):
        report = _failure_report("failed", "real_eval_failed")
        self.assertEqual(report["rolloutEligible"], False)
        self.assertEqual(report["failures"], [{"caseId": "real_eval_failed"}])


if __name__ == "__main__":
    unittest.main()
