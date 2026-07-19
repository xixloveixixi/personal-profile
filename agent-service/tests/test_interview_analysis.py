import unittest

from pydantic import ValidationError

from app.models.interview_analysis import (
    InterviewAnalyzeRequest,
    InterviewAnalyzeResponse,
)


class InterviewAnalysisModelTests(unittest.TestCase):
    def test_accepts_camel_case_analysis_contract(self):
        request = InterviewAnalyzeRequest.model_validate(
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
                        "question": "如何处理重复消费？",
                        "answer": "通过业务唯一键做幂等。",
                    }
                ],
            }
        )

        self.assertEqual(request.questions[0].question_id, 501)
        self.assertEqual(request.model_dump(by_alias=True)["reviewId"], 41)

    def test_rejects_numeric_score_fields(self):
        with self.assertRaises(ValidationError):
            InterviewAnalyzeResponse.model_validate(
                {
                    "runId": "run-1",
                    "knowledgeStatus": "fresh",
                    "analysisVersion": "interview-review-v1",
                    "report": {
                        "overallSummary": "表达清楚",
                        "strengths": [],
                        "risks": [],
                        "actionSuggestionIds": [],
                        "score": 80,
                    },
                    "questions": [],
                }
            )

    def test_rejects_invalid_personal_evidence_status(self):
        with self.assertRaises(ValidationError):
            InterviewAnalyzeResponse.model_validate(
                {
                    "runId": "run-1",
                    "knowledgeStatus": "fresh",
                    "analysisVersion": "interview-review-v1",
                    "report": {
                        "overallSummary": "表达清楚",
                        "strengths": [],
                        "risks": [],
                        "actionSuggestionIds": [],
                    },
                    "questions": [
                        {
                            "questionId": 501,
                            "analysis": {
                                "summary": "缺少边界",
                                "findings": [],
                                "improvementFramework": [],
                                "keyPoints": [],
                                "evidenceCitationKeys": [],
                                "personalEvidenceStatus": "invented",
                            },
                        }
                    ],
                }
            )


if __name__ == "__main__":
    unittest.main()
