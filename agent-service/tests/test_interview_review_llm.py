import copy
import json
import unittest

from app.services.interview_review_llm import (
    DeepSeekInterviewReviewLLM,
    InterviewLLMReviewPayload,
    InterviewReviewLLMContext,
    InterviewReviewMemoryContext,
    InterviewReviewMemoryFactContext,
    InterviewReviewQuestionContext,
)


def make_context():
    return InterviewReviewLLMContext(
        title="二面复盘",
        company="示例公司",
        position="后端开发",
        interview_round="二面",
        interview_date=None,
        jd_summary=None,
        resume_summary=None,
        questions=(InterviewReviewQuestionContext(
            question_id=501,
            question="如何处理幂等？",
            answer="通过唯一键和失败补偿处理。",
            citation_keys=("answer:question:501", "ai_general"),
            evidence=(),
            personal_evidence_status="missing",
            question_type="general_technical",
            question_type_source="model",
            retrieval_status="no_match",
            evidence_usage="discarded",
        ),),
    )


def payload(score=7, citation_keys=None):
    citation_keys = citation_keys or ["answer:question:501"]
    return {
        "report": {
            "averageScore": 0,
            "overallSummary": "回答理解了主要方向。",
            "reportMarkdown": "",
            "expressionHabits": ["先讲方案"],
            "thinkingStrengths": ["能抓住主线"],
            "thinkingWeaknesses": ["边界还可展开"],
            "historicalProgress": ["没有历史基线"],
            "persistentProblems": ["没有足够历史数据"],
            "newFindings": ["需要观察验证边界"],
            "findings": [],
            "strengths": [],
            "risks": [],
            "actionSuggestionIds": [],
        },
        "questions": [{
            "questionId": 501,
            "analysis": {
                "score": score,
                "scoreRationale": "理解了主要方向，但缺少更深入的取舍。",
                "answerEvidence": ["通过唯一键和失败补偿处理。"],
                "understanding": "基本理解问题方向。",
                "strengths": ["抓住主线"],
                "weaknesses": ["边界不足"],
                "improvementAdvice": ["补充验证"],
                "missingKeyPoints": ["量化结果"],
                "summary": "形成了初步思路。",
                "findings": [],
                "improvementFramework": ["背景", "方案", "验证"],
                "keyPoints": ["幂等", "补偿"],
                "evidenceCitationKeys": citation_keys,
                "personalEvidenceStatus": "missing",
                "questionType": "general_technical",
                "questionTypeSource": "model",
                "retrievalStatus": "no_match",
                "evidenceUsage": "discarded",
            },
        }],
        "suggestions": [],
    }


def memory_candidate_payload():
    raw = payload()
    raw["memoryCandidates"] = [{
        "candidateId": "candidate-idempotency",
        "operation": "IMPROVE",
        "subjectType": "topic_mastery",
        "topicKey": "distributed-idempotency",
        "topicLabel": "分布式幂等",
        "canonicalFingerprint": "",
        "title": "分布式幂等掌握度变化",
        "observation": "当前回答提到业务唯一键，但没有展开失败补偿。",
        "aliases": ["幂等"],
        "masteryDelta": 1.25,
        "confidence": 0.72,
        "severity": "none",
        "evidence": [{
            "questionId": 501,
            "citationKey": "answer:question:501",
            "evidenceType": "answer",
            "quote": "通过唯一键和失败补偿处理。",
        }],
        "sourceReviewId": 41,
    }]
    return raw


def legacy_payload():
    return {
        "report": {
            "summary": ["回答方向基本正确。"],
            "newFindings": ["f1"],
            "findings": [
                {
                    "id": "finding-1",
                    "type": "weakness",
                    "description": "失败边界展开不足。",
                    "evidenceCitationKeys": ["answer:question:501"],
                },
            ],
        },
        "questions": [{
            "questionId": 501,
            "analysis": "回答提到了幂等和失败补偿，但展开较浅。",
            "score": 5,
            "evidenceCitationKeys": ["answer:question:501"],
            "personalEvidenceStatus": "missing",
        }],
        "suggestions": [{
            "type": "plan_update",
            "findingId": "finding-1",
            "title": "补充失败边界训练",
            "description": "练习说明失败场景和验证方式。",
            "evidenceCitationKeys": ["answer:question:501"],
            "payload": {
                "target": "learning_plan",
                "updateType": "plan_update",
                "plan": {"title": "补充失败边界训练", "description": "补充训练", "source": "ai_generated", "status": "draft"},
                "tasks": [{"title": "练习失败场景"}],
            },
        }],
    }


def actual_deepseek_shape_payload():
    return {
        "report": {
            "overallSummary": "回答有基本概念，但深度不足。",
            "expressionHabits": "回答简洁但过于笼统。",
            "thinkingStrengths": "能够识别关键概念。",
            "thinkingWeaknesses": "缺乏工程细节。",
            "historicalProgress": "没有足够历史基线。",
            "persistentProblems": "没有足够历史数据。",
            "newFindings": ["候选人没有展开验证结果。"],
            "findings": [{
                "fingerprint": "message_platform_depth",
                "title": "工程细节不足",
                "observation": "没有展开验证结果。",
                "newFindings": "候选人没有展开验证结果。",
            }],
        },
        "questions": [{
            "questionId": 501,
            "score": 5,
            "analysis": {
                "correctness": "基本方向正确。",
                "depth": "回答展开较浅。",
                "completeness": "遗漏验证和失败边界。",
                "personalExperience": "没有个人项目证据。",
                "evidenceCitationKeys": ["answer:question:501", "ai_general"],
            },
        }],
        "suggestions": [{
            "goal_update": {
                "target": "learning_goal",
                "updateType": "goal_update",
                "goal": {
                    "title": "补充工程细节训练",
                    "description": "练习验证和失败边界。",
                    "goalType": "technical",
                    "priority": "high",
                    "deadline": "2026-08-21",
                    "status": "active",
                },
            },
            "findingFingerprint": "message_platform_depth",
        }],
    }


def actual_flattened_goal_shape_payload():
    payload = actual_deepseek_shape_payload()
    payload["suggestions"] = [{
        "target": "learning_goal",
        "updateType": "goal_update",
        "goal": {
            "title": "补充工程细节训练",
            "description": "练习验证和失败边界。",
            "goalType": "technical",
            "priority": "high",
            "deadline": "2026-08-21",
            "status": "active",
        },
        "findingFingerprint": "message_platform_depth",
    }]
    return payload


class FakeLLM:
    def __init__(self, responses):
        self.responses = list(responses)
        self.prompts = []

    def invoke(self, messages):
        self.prompts.append(messages)
        return type("Response", (), {"content": self.responses.pop(0)})()


class InterviewReviewLLMTests(unittest.TestCase):
    def test_valid_json_is_parsed(self):
        content = json.dumps(payload(), ensure_ascii=False)
        llm = DeepSeekInterviewReviewLLM(FakeLLM([content]))
        result = llm.analyze(make_context())
        self.assertIsInstance(result, InterviewLLMReviewPayload)
        self.assertEqual(result.questions[0].analysis.score, 7)

    def test_memory_candidates_are_parsed_and_scoped_to_current_citations(self):
        result = DeepSeekInterviewReviewLLM(
            FakeLLM([json.dumps(memory_candidate_payload(), ensure_ascii=False)])
        ).analyze(make_context())
        self.assertEqual(len(result.memory_candidates), 1)
        candidate = result.memory_candidates[0]
        self.assertEqual(candidate.topic_key, "distributed-idempotency")
        self.assertEqual(candidate.evidence[0].citation_key, "answer:question:501")

    def test_history_context_is_serialized_as_bounded_prior(self):
        base = make_context()
        context = InterviewReviewLLMContext(
            title=base.title,
            company=base.company,
            position=base.position,
            interview_round=base.interview_round,
            interview_date=base.interview_date,
            jd_summary=base.jd_summary,
            resume_summary=base.resume_summary,
            questions=base.questions,
            memory_context=InterviewReviewMemoryContext(
                status="hit",
                source="mysql_fallback",
                facts=(InterviewReviewMemoryFactContext(
                    subject_type="finding",
                    topic_key="distributed-idempotency",
                    title="重试边界",
                    observation="历史复盘中缺少幂等和重试边界说明。",
                    status="active",
                    created_at="2026-07-23T00:00:00Z",
                    score=1.25,
                ),),
            ),
        )
        fake = FakeLLM([json.dumps(payload(), ensure_ascii=False)])

        DeepSeekInterviewReviewLLM(fake).analyze(context)

        serialized = fake.prompts[0][1].content
        self.assertIn("mysql_fallback", serialized)
        self.assertIn("历史复盘中缺少幂等和重试边界说明", serialized)
        self.assertNotIn("documentId", serialized)
        self.assertNotIn("eventId", serialized)
        self.assertNotIn("factIndex", serialized)
        self.assertNotIn("canonicalFingerprint", serialized)

    def test_memory_candidates_default_to_empty_for_legacy_fixture(self):
        result = DeepSeekInterviewReviewLLM(FakeLLM([json.dumps(payload(), ensure_ascii=False)])).analyze(make_context())
        self.assertEqual(result.memory_candidates, [])

    def test_memory_candidate_cross_question_citation_is_repaired_once(self):
        first = memory_candidate_payload()
        first["memoryCandidates"][0]["evidence"][0]["citationKey"] = "notion:other:0"
        fake = FakeLLM([
            json.dumps(first, ensure_ascii=False),
            json.dumps(payload(), ensure_ascii=False),
        ])
        result = DeepSeekInterviewReviewLLM(fake).analyze(make_context())
        self.assertEqual(result.memory_candidates, [])
        self.assertEqual(len(fake.prompts), 2)

    def test_json_fence_is_supported(self):
        content = "\x60\x60\x60json\n" + json.dumps(payload(), ensure_ascii=False) + "\n\x60\x60\x60"
        result = DeepSeekInterviewReviewLLM(FakeLLM([content])).analyze(make_context())
        self.assertEqual(result.questions[0].analysis.score, 7)

    def test_known_legacy_shape_is_normalized(self):
        result = DeepSeekInterviewReviewLLM(FakeLLM([json.dumps(legacy_payload(), ensure_ascii=False)])).analyze(make_context())
        self.assertEqual(result.questions[0].analysis.score, 5)
        self.assertEqual(result.report.overall_summary, "回答方向基本正确。")
        self.assertTrue(result.report.findings[0].fingerprint.startswith("finding-"))
        self.assertNotEqual(result.report.findings[0].fingerprint, "finding-1")
        self.assertEqual(result.report.new_findings, ["失败边界展开不足。"])
        self.assertEqual(result.suggestions[0].finding_fingerprint, result.report.findings[0].fingerprint)

    def test_actual_deepseek_shape_is_normalized(self):
        result = DeepSeekInterviewReviewLLM(FakeLLM([json.dumps(actual_deepseek_shape_payload(), ensure_ascii=False)])).analyze(make_context())
        analysis = result.questions[0].analysis
        self.assertEqual(analysis.score, 5)
        self.assertEqual(analysis.understanding, "基本方向正确。")
        self.assertIn("遗漏验证和失败边界。", analysis.missing_key_points)
        self.assertEqual(result.report.expression_habits, ["回答简洁但过于笼统。"])

    def test_object_new_findings_are_rendered_as_readable_text(self):
        raw = payload()
        raw["report"]["newFindings"] = [{
            "fingerprint": "weak-detail",
            "title": "细节不足",
            "observation": "回答没有说明失败边界。",
            "newFindings": "需要补充验证方式。",
        }]
        result = DeepSeekInterviewReviewLLM(FakeLLM([json.dumps(raw, ensure_ascii=False)])).analyze(make_context())
        self.assertEqual(result.report.new_findings, ["需要补充验证方式。"])

    def test_actual_flattened_goal_shape_is_normalized(self):
        result = DeepSeekInterviewReviewLLM(FakeLLM([json.dumps(actual_flattened_goal_shape_payload(), ensure_ascii=False)])).analyze(make_context())
        self.assertEqual(result.suggestions[0].suggestion_type, "goal_update")
        self.assertEqual(result.suggestions[0].payload["target"], "learning_goal")
        self.assertEqual(result.suggestions[0].payload["goal"]["priority"], 1)

    def test_incomplete_action_payload_is_repaired_once(self):
        first = legacy_payload()
        first["suggestions"][0].pop("payload")
        fake = FakeLLM([
            json.dumps(first, ensure_ascii=False),
            json.dumps(payload(), ensure_ascii=False),
        ])
        result = DeepSeekInterviewReviewLLM(fake).analyze(make_context())
        self.assertEqual(result.suggestions, [])
        self.assertEqual(len(fake.prompts), 2)

    def test_placeholder_fingerprint_is_repaired_once(self):
        first = payload()
        first["report"]["findings"] = [{
            "fingerprint": "f1",
            "title": "验证边界不足",
            "observation": "回答没有说明失败场景和验证方式。",
            "evidenceQuestionIds": [501],
            "evidenceCitationKeys": ["answer:question:501"],
            "status": "candidate",
        }]
        fake = FakeLLM([
            json.dumps(first, ensure_ascii=False),
            json.dumps(payload(), ensure_ascii=False),
        ])
        result = DeepSeekInterviewReviewLLM(fake).analyze(make_context())
        self.assertEqual(result.report.findings, [])
        self.assertEqual(len(fake.prompts), 2)

    def test_invalid_first_response_is_repaired_once(self):
        fake = FakeLLM(["not json", json.dumps(payload(score=8), ensure_ascii=False)])
        result = DeepSeekInterviewReviewLLM(fake).analyze(make_context())
        self.assertEqual(result.questions[0].analysis.score, 8)
        self.assertEqual(len(fake.prompts), 2)

    def test_invalid_citation_is_rejected_and_repaired(self):
        fake = FakeLLM([
            json.dumps(payload(citation_keys=["notion:forged:0"]), ensure_ascii=False),
            json.dumps(payload(), ensure_ascii=False),
        ])
        result = DeepSeekInterviewReviewLLM(fake).analyze(make_context())
        self.assertEqual(result.questions[0].analysis.evidence_citation_keys, ["answer:question:501"])
        self.assertEqual(len(fake.prompts), 2)

    def test_identical_improvement_advice_is_repaired(self):
        context = make_context()
        context = InterviewReviewLLMContext(
            title=context.title,
            company=context.company,
            position=context.position,
            interview_round=context.interview_round,
            interview_date=context.interview_date,
            jd_summary=context.jd_summary,
            resume_summary=context.resume_summary,
            questions=(
                context.questions[0],
                InterviewReviewQuestionContext(
                    question_id=502,
                    question="如何设计缓存一致性？",
                    answer="考虑缓存更新和失效策略。",
                    citation_keys=("answer:question:502", "ai_general"),
                    evidence=(),
                    personal_evidence_status="missing",
                    question_type="general_technical",
                    question_type_source="model",
                    retrieval_status="no_match",
                    evidence_usage="discarded",
                ),
            ),
        )
        first = payload()
        second_question = copy.deepcopy(first["questions"][0])
        second_question["questionId"] = 502
        second_question["analysis"]["evidenceCitationKeys"] = ["answer:question:502"]
        first["questions"].append(second_question)
        repaired = copy.deepcopy(first)
        repaired["questions"][1]["analysis"]["improvementAdvice"] = [
            "针对缓存一致性补充失效策略、更新时序和异常回源验证。"
        ]
        fake = FakeLLM([
            json.dumps(first, ensure_ascii=False),
            json.dumps(repaired, ensure_ascii=False),
        ])

        result = DeepSeekInterviewReviewLLM(fake).analyze(context)

        self.assertEqual(len(fake.prompts), 2)
        self.assertNotEqual(
            result.questions[0].analysis.improvement_advice,
            result.questions[1].analysis.improvement_advice,
        )

    def test_second_invalid_response_fails(self):
        fake = FakeLLM(["not json", "still not json"])
        with self.assertRaisesRegex(ValueError, "invalid_response"):
            DeepSeekInterviewReviewLLM(fake).analyze(make_context())
        self.assertEqual(len(fake.prompts), 2)


if __name__ == "__main__":
    unittest.main()
