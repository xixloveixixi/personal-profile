import unittest

from app.models.interview_analysis import InterviewAnalyzeRequest
from app.services.interview_analyzer import analyze_interview_review
from app.services.notion_retrieval import FixtureNotionRetriever


def make_request():
    return InterviewAnalyzeRequest.model_validate(
        {
            "ownerId": 1,
            "reviewId": 41,
            "title": "后端二面复盘",
            "company": "示例公司",
            "position": "后端开发",
            "interviewRound": "二面",
            "questions": [
                {
                    "questionId": 501,
                    "sortOrder": 1,
                    "question": "如何处理消息幂等？",
                    "answer": "通过业务唯一键和失败补偿处理。",
                }
            ],
        }
    )


class InterviewAnalyzerTests(unittest.TestCase):
    def test_analyze_returns_structured_report_with_allowlisted_citations(self):
        response = analyze_interview_review(make_request())

        self.assertTrue(response.run_id.startswith("interview-review-41-"))
        self.assertEqual(response.knowledge_status, "fresh")
        self.assertEqual(response.report.action_suggestion_ids, [])
        self.assertEqual(response.questions[0].analysis.personal_evidence_status, "supported")
        allowed = {citation.source_key for citation in response.citations}
        self.assertTrue(set(response.questions[0].analysis.evidence_citation_keys) <= allowed)
        self.assertFalse(hasattr(response.report, "score"))

    def test_unavailable_private_index_is_explicit(self):
        response = analyze_interview_review(
            make_request(),
            retriever=FixtureNotionRetriever((), available=False),
        )

        self.assertEqual(response.knowledge_status, "unavailable")
        self.assertEqual(response.questions[0].analysis.personal_evidence_status, "missing")
        self.assertIn("ai_general", {citation.source_key for citation in response.citations})


if __name__ == "__main__":
    unittest.main()
