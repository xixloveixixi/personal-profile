import unittest

from app.services.citation_allowlist import CitationAllowlist, CitationSource
from app.services.notion_retrieval import NotionSearchHit


class CitationAllowlistTests(unittest.TestCase):
    def setUp(self):
        notion_hit = NotionSearchHit(
            page_id="page-project",
            title="消息平台重构",
            url="https://notion.so/page-project",
            last_edited_time="2026-07-18T10:00:00Z",
            content_hash="hash-project",
            chunk_index=0,
            content="Go 幂等和失败补偿。",
            score=0.8,
        )
        self.allowlist = CitationAllowlist.from_context(
            answer_source_keys=("answer:question:1",),
            resume_source_keys=("resume:summary",),
            notion_hits=(notion_hit,),
        )

    def test_resolves_keys_to_server_owned_metadata(self):
        result = self.allowlist.validate(
            ["answer:question:1", "resume:summary", "notion:page-project:0", "ai_general"]
        )

        self.assertEqual(result.rejected, ())
        self.assertEqual(
            [source.source_type for source in result.accepted],
            ["answer", "resume", "notion", "ai_general"],
        )
        notion = result.accepted[2]
        self.assertEqual(notion.source_title, "消息平台重构")
        self.assertEqual(notion.source_url, "https://notion.so/page-project")
        self.assertEqual(notion.to_dict()["notionPageId"], "page-project")

    def test_rejects_fabricated_key_and_payload(self):
        result = self.allowlist.validate(
            [
                "notion:invented-page:0",
                {"sourceKey": "notion:page-project:0", "sourceUrl": "https://evil.example"},
            ]
        )

        self.assertEqual(
            [rejection.reason for rejection in result.rejected],
            ["source_key_not_in_allowlist", "citation_must_be_source_key"],
        )
        self.assertEqual(result.accepted, ())

    def test_rejects_empty_duplicate_and_unknown_keys(self):
        result = self.allowlist.validate(
            ["", "answer:question:1", "answer:question:1", "notion:unknown"]
        )

        self.assertEqual(result.accepted[0].source_key, "answer:question:1")
        self.assertEqual(
            [rejection.reason for rejection in result.rejected],
            ["empty_source_key", "duplicate_source_key", "source_key_not_in_allowlist"],
        )

    def test_rejects_invalid_source_definition_and_duplicate_source_key(self):
        with self.assertRaises(ValueError):
            CitationSource("custom:1", "custom", "自定义")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            CitationAllowlist(
                [
                    CitationSource("answer:1", "answer", "本次回答"),
                    CitationSource("answer:1", "answer", "本次回答"),
                ]
            )


if __name__ == "__main__":
    unittest.main()
