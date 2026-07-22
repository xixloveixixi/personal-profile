import unittest

from pydantic import ValidationError

from app.models.interview_analysis import (
    InterviewAnalyzeRequest,
    InterviewAnalyzeResponse,
    InterviewAnalysisSuggestion,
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

    def test_accepts_candidate_finding_and_supported_suggestion_types(self):
        response = InterviewAnalyzeResponse.model_validate(
            {
                "runId": "run-1",
                "knowledgeStatus": "fresh",
                "analysisVersion": "interview-review-v1",
                "report": {
                    "overallSummary": "需要补充验证边界",
                    "findings": [
                        {
                            "fingerprint": "validation-and-failure-boundary",
                            "title": "工程方案验证与失败边界仍不完整",
                            "observation": "本次回答缺少验证证据。",
                            "evidenceQuestionIds": [501],
                            "evidenceCitationKeys": ["answer:question:501"],
                            "status": "candidate",
                        }
                    ],
                    "strengths": [],
                    "risks": [],
                    "actionSuggestionIds": [],
                },
                "questions": [],
                "citations": [
                    {
                        "sourceKey": "answer:question:501",
                        "sourceType": "answer",
                        "sourceTitle": "本次回答",
                    }
                ],
                "suggestions": [
                    {
                        "suggestionType": "goal_update",
                        "findingFingerprint": "validation-and-failure-boundary",
                        "title": "补充后端工程能力训练目标",
                        "description": "确认后创建学习目标。",
                        "reason": "本次复盘证据不足。",
                        "evidenceQuestionIds": [501],
                        "evidenceCitationKeys": ["answer:question:501"],
                        "payload": {"target": "learning_goal"},
                    }
                ],
            }
        )

        self.assertEqual(response.report.findings[0].status, "candidate")
        self.assertEqual(response.suggestions[0].suggestion_type, "goal_update")

    def test_rejects_weakness_suggestion_type(self):
        with self.assertRaises(ValidationError):
            InterviewAnalysisSuggestion.model_validate(
                {
                    "suggestionType": "weakness",
                    "title": "自动确认的 weakness",
                    "description": "不应作为 Stage 13 复盘行动输出。",
                }
            )

    def test_rejects_unknown_fields_in_findings_and_suggestions(self):
        with self.assertRaises(ValidationError):
            InterviewAnalyzeResponse.model_validate(
                {
                    "runId": "run-1",
                    "knowledgeStatus": "fresh",
                    "analysisVersion": "interview-review-v1",
                    "report": {
                        "overallSummary": "候选观察",
                        "findings": [
                            {
                                "fingerprint": "candidate",
                                "title": "待加强项",
                                "observation": "带证据的候选观察。",
                                "unexpected": True,
                            }
                        ],
                        "strengths": [],
                        "risks": [],
                        "actionSuggestionIds": [],
                    },
                    "questions": [],
                }
            )

        with self.assertRaises(ValidationError):
            InterviewAnalyzeResponse.model_validate(
                {
                    "runId": "run-1",
                    "knowledgeStatus": "fresh",
                    "analysisVersion": "interview-review-v1",
                    "report": {
                        "overallSummary": "候选观察",
                        "strengths": [],
                        "risks": [],
                        "actionSuggestionIds": [],
                    },
                    "questions": [],
                    "suggestions": [
                        {
                            "suggestionType": "plan_update",
                            "title": "训练建议",
                            "description": "待用户确认。",
                            "unexpected": True,
                        }
                    ],
                }
            )

    def test_rejects_citation_reference_outside_server_response_allowlist(self):
        with self.assertRaises(ValidationError):
            InterviewAnalyzeResponse.model_validate(
                {
                    "runId": "run-1",
                    "knowledgeStatus": "fresh",
                    "analysisVersion": "interview-review-v1",
                    "report": {
                        "overallSummary": "候选观察",
                        "findings": [
                            {
                                "fingerprint": "candidate",
                                "title": "待加强项",
                                "observation": "带证据的候选观察。",
                                "evidenceCitationKeys": ["notion:invented:0"],
                            }
                        ],
                        "strengths": [],
                        "risks": [],
                        "actionSuggestionIds": [],
                    },
                    "questions": [],
                    "citations": [],
                }
            )

    def test_rejects_duplicate_server_citations(self):
        with self.assertRaises(ValidationError):
            InterviewAnalyzeResponse.model_validate(
                {
                    "runId": "run-1",
                    "knowledgeStatus": "fresh",
                    "analysisVersion": "interview-review-v1",
                    "report": {
                        "overallSummary": "没有引用的报告",
                        "strengths": [],
                        "risks": [],
                        "actionSuggestionIds": [],
                    },
                    "questions": [],
                    "citations": [
                        {
                            "sourceKey": "answer:question:501",
                            "sourceType": "answer",
                            "sourceTitle": "本次回答",
                        },
                        {
                            "sourceKey": "answer:question:501",
                            "sourceType": "answer",
                            "sourceTitle": "本次回答",
                        },
                    ],
                }
            )


if __name__ == "__main__":
    unittest.main()
