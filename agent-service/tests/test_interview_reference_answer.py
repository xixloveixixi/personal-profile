import unittest
from unittest.mock import Mock, patch

from pydantic import ValidationError

from app.config import Settings
from app.models.interview_analysis import InterviewReferenceAnswerRequest
from app.services.interview_analyzer import generate_reference_answer
from app.services.notion_retrieval import FixtureNotionRetriever, NotionKnowledgeChunk
from app.services.resume_retrieval import ResumeRetrievalResult


def make_request() -> InterviewReferenceAnswerRequest:
    return InterviewReferenceAnswerRequest.model_validate(
        {
            "ownerId": 1,
            "reviewId": 41,
            "questionId": 501,
            "title": "后端二面复盘",
            "position": "后端开发",
            "question": "如何处理消息幂等？",
            "answer": "通过业务唯一键和失败补偿处理。",
        }
    )


class InterviewReferenceAnswerTests(unittest.TestCase):
    def setUp(self):
        self._settings_patch = patch(
            "app.services.interview_analyzer.get_settings",
            return_value=Settings(
                notion_interview_knowledge_database_id="fixture-private",
                elasticsearch_enabled=False,
            ),
        )
        self._settings_patch.start()
        resume_retriever = Mock()
        resume_retriever.search.return_value = ResumeRetrievalResult.no_match()
        self._resume_patch = patch(
            "app.services.interview_analyzer._default_resume_retriever",
            return_value=resume_retriever,
        )
        self._resume_patch.start()

    def tearDown(self):
        self._resume_patch.stop()
        self._settings_patch.stop()

    def test_generates_allowlisted_answer_and_notion_metadata(self):
        response = generate_reference_answer(
            make_request(),
            retriever=FixtureNotionRetriever(
                [
                    NotionKnowledgeChunk(
                        owner_id=1,
                        notion_database_id="fixture-private",
                        page_id="page-1",
                        title="消息平台重构",
                        url="https://www.notion.so/page-1",
                        last_edited_time="2026-07-18T10:00:00Z",
                        content_hash="page-1-v1",
                        chunk_index=0,
                        content="消息幂等和失败补偿的项目记录",
                    ),
                    NotionKnowledgeChunk(
                        owner_id=2,
                        notion_database_id="fixture-private",
                        page_id="other-owner",
                        title="消息平台重构",
                        url="https://www.notion.so/other-owner",
                        last_edited_time="2026-07-18T10:00:00Z",
                        content_hash="other-owner-v1",
                        chunk_index=0,
                        content="消息幂等和失败补偿的项目记录",
                    ),
                ]
            ),
        )

        self.assertEqual(response.question_id, 501)
        self.assertIn("本次回答中已经确认", response.reference_answer)
        self.assertEqual({citation.source_type for citation in response.citations}, {"answer", "notion"})
        notion = [citation for citation in response.citations if citation.source_type == "notion"]
        self.assertEqual(len(notion), 1)
        self.assertEqual(notion[0].source_title, "消息平台重构")
        self.assertEqual(notion[0].source_url, "https://www.notion.so/page-1")
        self.assertEqual(response.trace.query_version, "fixed-labeled-v1")
        self.assertEqual(response.trace.notion.hit_count, 1)
        self.assertEqual(response.trace.notion.selected_count, 1)
        self.assertEqual(response.trace.resume.no_match_count, 1)

    def test_rejects_unknown_request_fields(self):
        payload = make_request().model_dump(by_alias=True)
        payload["citationKeys"] = ["notion:forged:0"]
        with self.assertRaises(ValidationError):
            InterviewReferenceAnswerRequest.model_validate(payload)

    def test_unavailable_index_returns_explicit_general_source(self):
        response = generate_reference_answer(
            make_request(),
            retriever=FixtureNotionRetriever((), available=False),
        )

        self.assertIn("ai_general", {citation.source_key for citation in response.citations})
        self.assertNotIn("notion", {citation.source_type for citation in response.citations})


if __name__ == "__main__":
    unittest.main()
