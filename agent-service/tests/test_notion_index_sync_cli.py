import io
import json
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

from app.services.notion_index_sync import NotionIndexSyncResult
from scripts import sync_notion_index_v2 as cli


class NotionIndexSyncCliTests(unittest.TestCase):
    def test_interval_is_limited_to_one_or_two_days(self):
        self.assertEqual(cli.validate_interval_hours(24), 24.0)
        self.assertEqual(cli.validate_interval_hours(48), 48.0)
        with self.assertRaisesRegex(ValueError, "24_and_48"):
            cli.validate_interval_hours(23.99)
        with self.assertRaisesRegex(ValueError, "24_and_48"):
            cli.validate_interval_hours(48.01)

    def test_parser_requires_one_execution_mode(self):
        self.assertTrue(cli._parser().parse_args(["--once"]).once)
        self.assertTrue(cli._parser().parse_args(["--loop"]).loop)
        with self.assertRaises(SystemExit):
            cli._parser().parse_args([])

    @patch.object(cli, "verify_private_notion_index_v2", return_value=(4, 7, 4))
    @patch.object(cli, "ElasticsearchNotionIndexWriter")
    @patch.object(cli, "ElasticsearchNotionChunkSnapshotReader")
    @patch.object(
        cli,
        "sync_private_notion_index",
        return_value=NotionIndexSyncResult(
            status="synced",
            indexed_count=9,
            created_page_ids=("created",),
            updated_page_ids=("updated",),
            skipped_page_ids=("stable", "stable-2"),
            deleted_page_ids=("deleted",),
            planned_parent_count=4,
            planned_child_count=7,
        ),
    )
    def test_sync_once_uses_v2_parent_child_and_returns_aggregate(
        self,
        sync_mock,
        snapshot_mock,
        writer_mock,
        verify_mock,
    ):
        summary = cli.sync_once(
            source=object(),
            transport=object(),
            embedding_provider=object(),
            owner_id=1,
            notion_database_id="db-private",
        )

        self.assertEqual(summary.fetched_page_count, 4)
        self.assertEqual(summary.deleted_page_count, 1)
        self.assertEqual(summary.indexed_document_count, 9)
        self.assertEqual(summary.parent_count, 4)
        self.assertEqual(summary.child_count, 7)
        self.assertEqual(
            writer_mock.call_args.kwargs,
            {
                "owner_id": 1,
                "notion_database_id": "db-private",
                "transport": unittest.mock.ANY,
                "index_alias": "private_notion_chunks_v2",
                "index_version": "v2",
            },
        )
        self.assertEqual(
            sync_mock.call_args.kwargs["chunking_version"],
            "parent-child-v1",
        )
        verify_mock.assert_called_once()
        self.assertEqual(snapshot_mock.call_args.kwargs["index_version"], "v2")

    def test_failed_cycle_reports_reason_without_page_identifiers(self):
        output = io.StringIO()
        with patch.object(
            cli,
            "_run_configured_once",
            side_effect=cli.PeriodicNotionSyncError("embedding_unavailable"),
        ), redirect_stdout(output):
            exit_code = cli._run_and_report({}, interval_hours=36.0)

        self.assertEqual(exit_code, 1)
        payload = json.loads(output.getvalue())
        self.assertEqual(payload, {"status": "failed", "reason": "embedding_unavailable"})
        self.assertNotIn("page", output.getvalue().casefold())

    def test_missing_runtime_configuration_fails_before_sync(self):
        settings = SimpleNamespace(
            notion_interview_knowledge_database_id="db-private",
            notion_token="",
            elasticsearch_url="",
            elasticsearch_api_key="",
            embedding_provider="local_deterministic",
        )
        output = io.StringIO()
        with patch.object(cli, "get_settings", return_value=settings), redirect_stdout(output):
            exit_code = cli.main(["--once"])

        self.assertEqual(exit_code, 2)
        self.assertEqual(
            json.loads(output.getvalue()),
            {"status": "failed", "reason": "missing_notion_token"},
        )


if __name__ == "__main__":
    unittest.main()
