import unittest
from unittest.mock import patch

from app.config import Settings
from app.models.interview_analysis import (
    InterviewAnalyzeRequest,
    InterviewAnalysisSuggestion,
    InterviewQuestionAnalysisPayload,
    InterviewReportPayload,
)
from app.services.interview_review_llm import (
    InterviewLLMQuestionResult,
    InterviewLLMReviewPayload,
)
from app.services.interview_rerank import RerankScore
from app.services.interview_memory_index import MemoryRetrieveResult, MemorySearchHit
from app.services.interview_analyzer import analyze_interview_review
from app.services.notion_retrieval import (
    FixtureNotionRetriever,
    NotionKnowledgeChunk,
    NotionSearchHit,
    NotionRetrievalResult,
)
from app.services.resume_retrieval import ResumeChunk, ResumeRetrievalResult


class RecordingRetriever:
    def __init__(self, result=None):
        self.queries = []
        self.query_embeddings = []
        self.result = result or NotionRetrievalResult.no_match()

    def search(self, *, owner_id, notion_database_id, query, top_k=5, query_embedding=None):
        self.queries.append(query)
        self.query_embeddings.append(query_embedding)
        return self.result


class RecordingEmbeddingProvider:
    def __init__(self):
        self.calls = []

    def embed(self, texts):
        self.calls.append(tuple(texts))
        return tuple([0.25] * 1536 for _ in texts)


class RecordingResumeRetriever:
    def __init__(self, result=None):
        self.calls = []
        self.result = result or ResumeRetrievalResult.no_match()

    def search(self, *, owner_id, query, top_k=3, query_embedding=None):
        self.calls.append((owner_id, query, top_k, query_embedding))
        return self.result


class RecordingMemoryRetriever:
    def __init__(self, result=None, error=None):
        self.calls = []
        self.result = result or MemoryRetrieveResult(status="no_match")
        self.error = error

    def retrieve(self, *, owner_id, query, top_k=5, query_embedding=None):
        self.calls.append((owner_id, query, top_k, query_embedding))
        if self.error:
            raise self.error
        return self.result


class RecordingReranker:
    def __init__(self, scores=None, error=None):
        self.calls = []
        self.scores = scores
        self.error = error

    def rerank(self, candidates):
        self.calls.append(tuple(candidates))
        if self.error:
            raise self.error
        return tuple(
            RerankScore(candidate_id=candidate.candidate_id, relevance_score=score)
            for candidate, score in zip(candidates, self.scores)
        )


class FakeReviewLLM:
    def __init__(self):
        self.contexts = []

    def analyze(self, context):
        self.contexts.append(context)
        question_results = []
        finding_question_ids = []
        finding_citations = []
        strengths = []
        risks = []
        for item in context.questions:
            if item.answer.strip() and not any(signal in item.answer for signal in ("验证", "失败", "补偿", "边界", "测试", "重试", "回滚")):
                finding_question_ids.append(item.question_id)
                finding_citations.extend(item.citation_keys)
            citation_keys = list(item.citation_keys[:2])
            analysis = InterviewQuestionAnalysisPayload.model_validate({
                "score": 0 if not item.answer.strip() else (7 if "失败" in item.answer else 5),
                "scoreRationale": "没有可评估的回答内容，按 0 分处理。" if not item.answer.strip() else "回答理解了主要方向，并给出了部分实现依据。",
                "answerEvidence": [item.answer] if item.answer.strip() else [],
                "understanding": "无法判断理解是否正确。" if not item.answer.strip() else "基本理解问题方向。",
                "strengths": ["能够说明方案方向"],
                "weaknesses": ["验证边界仍可展开"],
                "improvementAdvice": ["补充取舍、验证和结果"],
                "missingKeyPoints": ["量化结果"],
                "summary": "回答已形成可分析的技术思路。",
                "findings": [],
                "improvementFramework": ["背景", "方案", "验证"],
                "keyPoints": ["方案", "边界"],
                "evidenceCitationKeys": citation_keys,
                "personalEvidenceStatus": item.personal_evidence_status,
                "questionType": item.question_type,
                "questionTypeSource": item.question_type_source,
                "retrievalStatus": item.retrieval_status,
                "evidenceUsage": item.evidence_usage,
            })
            question_results.append(InterviewLLMQuestionResult(
                questionId=item.question_id,
                analysis=analysis,
            ))
            personal_keys = [key for key in item.citation_keys if key.startswith(("resume:", "notion:"))]
            if personal_keys:
                strengths.append({
                    "title": "有个人经历依据",
                    "description": "回答可以连接到已有个人材料。",
                    "citationKeys": personal_keys,
                })
            else:
                risks.append({
                    "title": "个人证据不足",
                    "description": "本题没有匹配到私有经历依据。",
                    "citationKeys": citation_keys,
                })

        findings = []
        suggestions = []
        if finding_question_ids:
            finding = {
                "fingerprint": "validation-and-failure-boundary",
                "title": "工程方案验证与失败边界仍不完整",
                "observation": "本次回答缺少验证和失败边界的充分说明。这只是候选待加强项。",
                "evidenceQuestionIds": list(dict.fromkeys(finding_question_ids)),
                "evidenceCitationKeys": list(dict.fromkeys(finding_citations)),
                "status": "candidate",
            }
            findings.append(finding)
            suggestions.append(InterviewAnalysisSuggestion.model_validate({
                "suggestionType": "plan_update",
                "findingFingerprint": finding["fingerprint"],
                "title": "补充工程方案验证与失败边界训练",
                "description": "练习说明验证指标、失败场景和补偿边界。",
                "reason": "本次回答缺少可核验的验证和失败处理说明。",
                "evidenceQuestionIds": finding["evidenceQuestionIds"],
                "evidenceCitationKeys": finding["evidenceCitationKeys"],
                "payload": {"target": "learning_plan"},
            }))

        report = InterviewReportPayload.model_validate({
            "averageScore": 0,
            "overallSummary": "本次复盘已完成结构化分析。",
            "reportMarkdown": "",
            "expressionHabits": ["回答倾向先给出方案方向。"],
            "thinkingStrengths": ["能够围绕问题给出解决方向。"],
            "thinkingWeaknesses": ["需要更稳定地说明边界和验证。"],
            "historicalProgress": ["当前请求没有提供历史复盘基线。"],
            "persistentProblems": ["当前请求没有足够历史数据确认持续问题。"],
            "newFindings": ["建议继续观察验证边界的表达。"],
            "findings": findings,
            "strengths": strengths,
            "risks": risks,
            "actionSuggestionIds": [],
        })
        return InterviewLLMReviewPayload(
            report=report,
            questions=question_results,
            suggestions=suggestions,
        )


def make_request(questions=None):
    return InterviewAnalyzeRequest.model_validate(
        {
            "ownerId": 1,
            "reviewId": 41,
            "title": "后端二面复盘",
            "company": "示例公司",
            "position": "后端开发",
            "interviewRound": "二面",
            "questions": questions or [
                {
                    "questionId": 501,
                    "sortOrder": 1,
                    "question": "如何处理消息幂等？",
                    "answer": "通过业务唯一键和失败补偿处理。",
                    "questionType": "project_experience",
                }
            ],
        }
    )


class InterviewAnalyzerTests(unittest.TestCase):
    def setUp(self):
        self._settings_patch = patch(
            "app.services.interview_analyzer.get_settings",
            return_value=Settings(
                notion_interview_knowledge_database_id="fixture-private",
                elasticsearch_enabled=False,
            ),
        )
        self._settings_patch.start()
        self._retriever_factory_patch = patch(
            "app.services.interview_analyzer.build_notion_retriever",
            side_effect=lambda fallback: fallback,
        )
        self._retriever_factory_patch.start()
        self.review_llm = FakeReviewLLM()
        self._llm_patch = patch(
            "app.services.interview_analyzer.build_interview_review_llm",
            return_value=self.review_llm,
        )
        self._llm_patch.start()
        self._resume_patch = patch(
            "app.services.interview_analyzer._default_resume_retriever",
            return_value=RecordingResumeRetriever(),
        )
        self._resume_patch.start()

    def tearDown(self):
        self._resume_patch.stop()
        self._llm_patch.stop()
        self._settings_patch.stop()
        self._retriever_factory_patch.stop()

    def test_analyze_passes_query_embedding_to_retriever(self):
        retriever = RecordingRetriever()
        embedder = RecordingEmbeddingProvider()
        resume_retriever = RecordingResumeRetriever()

        analyze_interview_review(
            make_request(),
            retriever=retriever,
            embedding_provider=embedder,
            resume_retriever=resume_retriever,
        )

        self.assertEqual(len(embedder.calls), 1)
        self.assertEqual(len(retriever.query_embeddings), 1)
        self.assertEqual(len(retriever.query_embeddings[0]), 1536)
        self.assertEqual(len(resume_retriever.calls), 1)
        self.assertEqual(resume_retriever.calls[0][3], retriever.query_embeddings[0])

    def test_analyze_uses_fixed_labeled_retrieval_query(self):
        retriever = RecordingRetriever()

        analyze_interview_review(
            make_request(),
            retriever=retriever,
            embedding_provider=RecordingEmbeddingProvider(),
            resume_retriever=RecordingResumeRetriever(),
        )

        self.assertEqual(
            retriever.queries[0],
            "question: 如何处理消息幂等？\n"
            "answer: 通过业务唯一键和失败补偿处理。\n"
            "position: 后端开发\n"
            "jdSummary: \n"
            "questionType: project_experience",
        )

    def test_memory_hit_is_scoped_and_injected_as_history(self):
        memory = RecordingMemoryRetriever(MemoryRetrieveResult(
            status="hit",
            source="mysql_fallback",
            hits=(MemorySearchHit(
                document_id="memory:1:12:0",
                owner_id=1,
                event_id=12,
                fact_index=0,
                subject_type="finding",
                canonical_fingerprint="retry-boundary",
                topic_key="distributed-systems",
                title="重试边界",
                observation="历史复盘中缺少幂等和重试边界说明。",
                status="active",
                created_at="2026-07-23T00:00:00Z",
                score=1.25,
            ),),
        ))
        response = analyze_interview_review(
            make_request(),
            retriever=RecordingRetriever(),
            embedding_provider=RecordingEmbeddingProvider(),
            resume_retriever=RecordingResumeRetriever(),
            memory_retriever=memory,
        )

        self.assertEqual(len(memory.calls), 1)
        self.assertEqual(memory.calls[0][0], 1)
        self.assertEqual(memory.calls[0][2], 5)
        history = self.review_llm.contexts[0].memory_context
        self.assertEqual(history.status, "hit")
        self.assertEqual(history.source, "mysql_fallback")
        self.assertEqual(history.facts[0].topic_key, "distributed-systems")
        self.assertEqual(history.facts[0].score, 1.25)
        self.assertEqual(response.questions[0].analysis.evidence_usage, "not_applicable")

    def test_memory_no_match_does_not_add_history_facts(self):
        memory = RecordingMemoryRetriever(MemoryRetrieveResult(status="no_match"))

        analyze_interview_review(
            make_request(),
            retriever=RecordingRetriever(),
            embedding_provider=RecordingEmbeddingProvider(),
            resume_retriever=RecordingResumeRetriever(),
            memory_retriever=memory,
        )

        history = self.review_llm.contexts[0].memory_context
        self.assertEqual(history.status, "no_match")
        self.assertEqual(history.facts, ())

    def test_memory_failure_keeps_current_review_available(self):
        memory = RecordingMemoryRetriever(error=TimeoutError("memory timeout"))

        response = analyze_interview_review(
            make_request(),
            retriever=RecordingRetriever(),
            embedding_provider=RecordingEmbeddingProvider(),
            resume_retriever=RecordingResumeRetriever(),
            memory_retriever=memory,
        )

        self.assertEqual(response.questions[0].analysis.score, 7)
        self.assertEqual(self.review_llm.contexts[0].memory_context.status, "unavailable")

    def test_analyze_caps_each_source_and_deduplicates_notion_pages(self):
        notion_hits = tuple(
            NotionSearchHit(
                page_id=page_id,
                title=page_id,
                url=f"https://notion.test/{page_id}",
                last_edited_time="2026-07-24T00:00:00Z",
                content_hash=f"hash-{page_id}-{chunk_index}",
                chunk_index=chunk_index,
                content=f"证据 {page_id} {chunk_index}",
                score=1.0 - (index * 0.1),
            )
            for index, (page_id, chunk_index) in enumerate(
                (("page-1", 0), ("page-1", 1), ("page-2", 0), ("page-3", 0), ("page-4", 0))
            )
        )
        resume_chunks = tuple(
            ResumeChunk(
                owner_id=1,
                source_id=f"resume-{index}",
                chunk_index=index,
                content=f"简历证据 {index}",
                embedding=(0.25,) * 1536,
                metadata={"sourceKey": f"resume:resume-{index}:{index}"},
                score=1.0 - (index * 0.1),
            )
            for index in range(5)
        )

        response = analyze_interview_review(
            make_request(),
            retriever=RecordingRetriever(NotionRetrievalResult.hit(notion_hits)),
            embedding_provider=RecordingEmbeddingProvider(),
            resume_retriever=RecordingResumeRetriever(ResumeRetrievalResult.hit(resume_chunks)),
        )

        source_keys = {citation.source_key for citation in response.citations}
        self.assertEqual(
            {key for key in source_keys if key.startswith("notion:")},
            {"notion:page-1:0", "notion:page-2:0", "notion:page-3:0"},
        )
        self.assertEqual(
            {key for key in source_keys if key.startswith("resume:")},
            {"resume:resume-0:0", "resume:resume-1:1", "resume:resume-2:2"},
        )

    def test_trace_collects_redacted_source_statistics(self):
        notion_hits = (
            NotionSearchHit(
                page_id="page-1",
                title="page-1",
                url="https://notion.test/page-1",
                last_edited_time="2026-07-24T00:00:00Z",
                content_hash="hash-page-1",
                chunk_index=0,
                content="私有证据正文不应进入 trace",
                score=1.0,
            ),
            NotionSearchHit(
                page_id="page-2",
                title="page-2",
                url="https://notion.test/page-2",
                last_edited_time="2026-07-24T00:00:00Z",
                content_hash="hash-page-2",
                chunk_index=0,
                content="另一条私有证据正文",
                score=0.9,
            ),
        )
        resume_chunk = ResumeChunk(
            owner_id=1,
            source_id="resume-v1",
            chunk_index=0,
            content="简历正文不应进入 trace",
            embedding=(0.25,) * 1536,
            metadata={"sourceKey": "resume:resume-v1:0"},
            score=0.8,
        )

        response = analyze_interview_review(
            make_request(),
            retriever=RecordingRetriever(NotionRetrievalResult.hit(notion_hits)),
            embedding_provider=RecordingEmbeddingProvider(),
            resume_retriever=RecordingResumeRetriever(ResumeRetrievalResult.hit((resume_chunk,))),
        )

        self.assertEqual(response.trace.query_version, "fixed-labeled-v1")
        self.assertEqual(response.trace.notion.hit_count, 1)
        self.assertEqual(response.trace.notion.selected_count, 2)
        self.assertEqual(response.trace.resume.hit_count, 1)
        self.assertEqual(response.trace.resume.selected_count, 1)
        trace_payload = response.trace.model_dump(by_alias=True)
        self.assertNotIn("content", trace_payload)
        self.assertNotIn("sourceKey", trace_payload)

    def test_analyze_returns_structured_report_with_allowlisted_citations(self):
        response = analyze_interview_review(make_request())

        self.assertTrue(response.run_id.startswith("interview-review-41-"))
        self.assertEqual(response.knowledge_status, "fresh")
        self.assertEqual(response.report.action_suggestion_ids, [])
        self.assertEqual(response.report.findings, [])
        self.assertEqual(response.suggestions, [])
        self.assertEqual(response.questions[0].analysis.personal_evidence_status, "supported")
        allowed = {citation.source_key for citation in response.citations}
        self.assertTrue(set(response.questions[0].analysis.evidence_citation_keys) <= allowed)
        self.assertFalse(hasattr(response.report, "score"))
        self.assertGreaterEqual(response.questions[0].analysis.score, 0)
        self.assertLessEqual(response.questions[0].analysis.score, 10)
        self.assertTrue(response.questions[0].analysis.score_rationale)
        self.assertEqual(response.questions[0].analysis.answer_evidence, ["通过业务唯一键和失败补偿处理。"])
        self.assertEqual(response.report.average_score, response.questions[0].analysis.score)
        self.assertEqual(response.memory_candidates, [])

    def test_score_uses_frozen_anchor_for_empty_answer(self):
        response = analyze_interview_review(
            make_request([
                {
                    "questionId": 501,
                    "sortOrder": 1,
                    "question": "如何处理消息幂等？",
                    "answer": "",
                }
            ]),
            retriever=FixtureNotionRetriever(()),
            resume_retriever=RecordingResumeRetriever(),
        )

        analysis = response.questions[0].analysis
        self.assertEqual(analysis.score, 0)
        self.assertIn("0 分", analysis.score_rationale)
        self.assertEqual(response.report.average_score, 0)

    def test_resume_hits_are_used_as_personal_evidence(self):
        from app.services.resume_retrieval import ResumeChunk

        chunk = ResumeChunk(
            owner_id=1,
            source_id="resume-v2",
            chunk_index=0,
            content="负责消息平台幂等和失败补偿。",
            embedding=(0.25,) * 1536,
            metadata={"sourceKey": "resume:resume-v2:0"},
            score=0.9,
        )
        response = analyze_interview_review(
            make_request(),
            retriever=FixtureNotionRetriever(()),
            resume_retriever=RecordingResumeRetriever(ResumeRetrievalResult.hit((chunk,))),
        )

        self.assertEqual(response.questions[0].analysis.personal_evidence_status, "supported")
        self.assertIn("resume:resume-v2:0", response.questions[0].analysis.evidence_citation_keys)
        resume_citations = [citation for citation in response.citations if citation.source_type == "resume"]
        self.assertEqual(len(resume_citations), 1)
        self.assertEqual(resume_citations[0].source_title, "简历片段 1")

    def test_analyze_emits_one_candidate_finding_and_plan_action(self):
        response = analyze_interview_review(
            make_request(
                [
                    {
                        "questionId": 501,
                        "sortOrder": 1,
                        "question": "如何处理消息幂等？",
                        "answer": "通过业务唯一键处理重复消费。",
                    },
                    {
                        "questionId": 504,
                        "sortOrder": 2,
                        "question": "如何处理消息幂等？",
                        "answer": "通过业务唯一键处理重复消费。",
                    },
                ]
            )
        )

        self.assertEqual(len(response.report.findings), 1)
        finding = response.report.findings[0]
        self.assertEqual(finding.fingerprint, "validation-and-failure-boundary")
        self.assertEqual(finding.status, "candidate")
        self.assertEqual(finding.evidence_question_ids, [501, 504])
        self.assertIn("候选待加强项", finding.observation)
        self.assertNotIn("weakness", finding.observation.casefold())

        self.assertEqual(len(response.suggestions), 1)
        suggestion = response.suggestions[0]
        self.assertEqual(suggestion.suggestion_type, "plan_update")
        self.assertIn(suggestion.suggestion_type, {"goal_update", "plan_update"})
        self.assertEqual(suggestion.finding_fingerprint, finding.fingerprint)
        self.assertEqual(suggestion.evidence_question_ids, finding.evidence_question_ids)
        self.assertEqual(suggestion.payload["target"], "learning_plan")

    def test_findings_and_suggestions_are_deterministic_and_deduplicated(self):
        request = make_request(
            [
                {
                    "questionId": 501,
                    "sortOrder": 1,
                    "question": "如何处理消息幂等？",
                    "answer": "通过业务唯一键处理重复消费。",
                },
                {
                    "questionId": 504,
                    "sortOrder": 2,
                    "question": "如何处理消息幂等？",
                    "answer": "通过业务唯一键处理重复消费。",
                },
            ]
        )
        first = analyze_interview_review(request)
        second = analyze_interview_review(request)

        self.assertEqual(first.report.model_dump(), second.report.model_dump())
        self.assertEqual(
            [suggestion.model_dump() for suggestion in first.suggestions],
            [suggestion.model_dump() for suggestion in second.suggestions],
        )
        self.assertEqual(len(first.report.findings), 1)
        self.assertEqual(len(first.suggestions), 1)

        finding = first.report.findings[0]
        self.assertEqual(len(finding.evidence_question_ids), len(set(finding.evidence_question_ids)))
        self.assertEqual(len(finding.evidence_citation_keys), len(set(finding.evidence_citation_keys)))
        suggestion = first.suggestions[0]
        self.assertEqual(len(suggestion.evidence_question_ids), len(set(suggestion.evidence_question_ids)))
        self.assertEqual(len(suggestion.evidence_citation_keys), len(set(suggestion.evidence_citation_keys)))

    def test_all_output_citations_are_allowlisted_and_unique(self):
        response = analyze_interview_review(
            make_request(
                [
                    {
                        "questionId": 501,
                        "sortOrder": 1,
                        "question": "如何处理消息幂等？",
                        "answer": "通过业务唯一键处理重复消费。",
                    },
                    {
                        "questionId": 504,
                        "sortOrder": 2,
                        "question": "如何处理消息幂等？",
                        "answer": "通过业务唯一键处理重复消费。",
                    },
                ]
            )
        )

        allowed = {citation.source_key for citation in response.citations}
        self.assertEqual(len(response.citations), len(allowed))
        citation_lists = [
            question.analysis.evidence_citation_keys for question in response.questions
        ]
        citation_lists.extend(bullet.citation_keys for bullet in response.report.strengths)
        citation_lists.extend(bullet.citation_keys for bullet in response.report.risks)
        citation_lists.extend(finding.evidence_citation_keys for finding in response.report.findings)
        citation_lists.extend(
            suggestion.evidence_citation_keys for suggestion in response.suggestions
        )
        for citation_keys in citation_lists:
            self.assertEqual(len(citation_keys), len(set(citation_keys)))
            self.assertTrue(set(citation_keys) <= allowed)

    def test_unavailable_private_index_is_explicit(self):
        response = analyze_interview_review(
            make_request(),
            retriever=FixtureNotionRetriever((), available=False),
        )

        self.assertEqual(response.knowledge_status, "unavailable")
        self.assertEqual(response.questions[0].analysis.personal_evidence_status, "missing")
        self.assertIn("ai_general", {citation.source_key for citation in response.citations})

    def test_no_private_evidence_keeps_missing_status_and_general_citation(self):
        response = analyze_interview_review(
            make_request(
                [
                    {
                        "questionId": 501,
                        "sortOrder": 1,
                        "question": "如何处理一个陌生系统？",
                        "answer": "我会先梳理主要模块和调用关系。",
                    }
                ]
            ),
            retriever=FixtureNotionRetriever(()),
        )

        self.assertEqual(response.questions[0].analysis.personal_evidence_status, "missing")
        self.assertEqual(len(response.report.findings), 1)
        self.assertIn("answer:question:501", response.report.findings[0].evidence_citation_keys)
        self.assertIn("ai_general", response.report.findings[0].evidence_citation_keys)
        self.assertNotIn("notion", {citation.source_type for citation in response.citations})

    def test_general_technical_discards_personal_hits_after_retrieval(self):
        from app.services.resume_retrieval import ResumeChunk

        chunk = ResumeChunk(
            owner_id=1,
            source_id="resume-v2",
            chunk_index=0,
            content="负责消息平台幂等和失败补偿。",
            embedding=(0.25,) * 1536,
            metadata={"sourceKey": "resume:resume-v2:0"},
            score=0.9,
        )
        request = make_request([{
            "questionId": 501,
            "sortOrder": 1,
            "question": "什么是幂等？",
            "answer": "通过唯一键避免重复副作用。",
            "questionType": "general_technical",
            "questionTypeSource": "user",
        }])
        response = analyze_interview_review(
            request,
            retriever=FixtureNotionRetriever((NotionKnowledgeChunk(
                owner_id=1,
                notion_database_id="fixture-private",
                page_id="page-1",
                title="项目经历",
                url="https://notion.local/page-1",
                last_edited_time="2026-07-20T00:00:00Z",
                content_hash="hash-1",
                chunk_index=0,
                content="项目中负责消息平台幂等。",
            ),)),
            resume_retriever=RecordingResumeRetriever(ResumeRetrievalResult.hit((chunk,))),
        )

        analysis = response.questions[0].analysis
        self.assertEqual(analysis.question_type, "general_technical")
        self.assertEqual(analysis.question_type_source, "user")
        self.assertEqual(analysis.retrieval_status, "hit")
        self.assertEqual(analysis.evidence_usage, "discarded")
        self.assertEqual(analysis.personal_evidence_status, "missing")
        self.assertFalse(any(key.startswith(("resume:", "notion:")) for key in analysis.evidence_citation_keys))
        self.assertFalse(any(citation.source_type in {"resume", "notion"} for citation in response.citations))

    def test_project_experience_keeps_personal_hits(self):
        from app.services.resume_retrieval import ResumeChunk

        chunk = ResumeChunk(
            owner_id=1,
            source_id="resume-v2",
            chunk_index=0,
            content="负责消息平台幂等和失败补偿。",
            embedding=(0.25,) * 1536,
            metadata={"sourceKey": "resume:resume-v2:0"},
            score=0.9,
        )
        response = analyze_interview_review(
            make_request(),
            retriever=FixtureNotionRetriever(()),
            resume_retriever=RecordingResumeRetriever(ResumeRetrievalResult.hit((chunk,))),
        )
        analysis = response.questions[0].analysis
        self.assertEqual(analysis.evidence_usage, "used")
        self.assertEqual(analysis.personal_evidence_status, "supported")
        self.assertIn("resume:resume-v2:0", analysis.evidence_citation_keys)

    def test_rerank_success_uses_065_threshold_and_three_candidates(self):
        hits = tuple(
            NotionSearchHit(
                page_id=f"page-{index}",
                title=f"页面 {index}",
                url=f"https://notion.test/page-{index}",
                last_edited_time="2026-07-24T00:00:00Z",
                content_hash=f"hash-{index}",
                chunk_index=0,
                content=f"证据 {index}",
                score=0.50,
            )
            for index in range(1, 4)
        )
        resume_chunks = tuple(
            ResumeChunk(
                owner_id=1,
                source_id=f"resume-{index}",
                chunk_index=0,
                content=f"简历证据 {index}",
                embedding=(0.25,) * 1536,
                metadata={},
                score=0.50,
            )
            for index in range(1, 4)
        )
        reranker = RecordingReranker([0.65, 0.64, 0.91, 0.66, 0.70, 0.80])

        response = analyze_interview_review(
            make_request(),
            retriever=RecordingRetriever(NotionRetrievalResult.hit(hits)),
            embedding_provider=RecordingEmbeddingProvider(),
            resume_retriever=RecordingResumeRetriever(ResumeRetrievalResult.hit(resume_chunks)),
            reranker=reranker,
        )

        self.assertEqual(response.trace.rerank_status, "used")
        self.assertEqual(len(reranker.calls), 1)
        self.assertEqual(
            {citation.source_key for citation in response.citations if citation.source_type == "notion"},
            {"notion:page-3:0"},
        )
        self.assertEqual(
            {citation.source_key for citation in response.citations if citation.source_type == "resume"},
            {"resume:resume-2:0", "resume:resume-3:0"},
        )

    def test_rerank_fallback_keeps_only_deterministic_confident_candidates(self):
        hits = (
            NotionSearchHit(
                page_id="page-1",
                title="页面 1",
                url="https://notion.test/page-1",
                last_edited_time="2026-07-24T00:00:00Z",
                content_hash="hash-1",
                chunk_index=0,
                content="高置信证据",
                score=0.50,
            ),
            NotionSearchHit(
                page_id="page-2",
                title="页面 2",
                url="https://notion.test/page-2",
                last_edited_time="2026-07-24T00:00:00Z",
                content_hash="hash-2",
                chunk_index=0,
                content="低置信证据",
                score=0.20,
            ),
        )
        reranker = RecordingReranker(error=TimeoutError("timeout"))

        response = analyze_interview_review(
            make_request(),
            retriever=RecordingRetriever(NotionRetrievalResult.hit(hits)),
            embedding_provider=RecordingEmbeddingProvider(),
            resume_retriever=RecordingResumeRetriever(),
            reranker=reranker,
        )

        self.assertEqual(response.trace.rerank_status, "fallback_deterministic")
        self.assertEqual(len(reranker.calls), 1)
        notion_keys = {citation.source_key for citation in response.citations if citation.source_type == "notion"}
        self.assertEqual(notion_keys, {"notion:page-1:0"})
        self.assertNotIn("notion:page-2:0", response.questions[0].analysis.evidence_citation_keys)

    def test_rerank_is_not_called_for_a_clear_single_candidate(self):
        hit = NotionSearchHit(
            page_id="page-1",
            title="页面 1",
            url="https://notion.test/page-1",
            last_edited_time="2026-07-24T00:00:00Z",
            content_hash="hash-1",
            chunk_index=0,
            content="唯一高置信证据",
            score=0.95,
        )
        reranker = RecordingReranker([0.99])

        response = analyze_interview_review(
            make_request(),
            retriever=RecordingRetriever(NotionRetrievalResult.hit((hit,))),
            embedding_provider=RecordingEmbeddingProvider(),
            resume_retriever=RecordingResumeRetriever(),
            reranker=reranker,
        )

        self.assertEqual(response.trace.rerank_status, "not_needed")
        self.assertEqual(reranker.calls, [])

    def test_each_question_has_at_most_one_rerank_call(self):
        hits = (
            NotionSearchHit(
                page_id="page-1",
                title="页面 1",
                url="https://notion.test/page-1",
                last_edited_time="2026-07-24T00:00:00Z",
                content_hash="hash-1",
                chunk_index=0,
                content="证据 1",
                score=0.50,
            ),
            NotionSearchHit(
                page_id="page-2",
                title="页面 2",
                url="https://notion.test/page-2",
                last_edited_time="2026-07-24T00:00:00Z",
                content_hash="hash-2",
                chunk_index=0,
                content="证据 2",
                score=0.20,
            ),
        )
        reranker = RecordingReranker([0.8, 0.7])
        response = analyze_interview_review(
            make_request([
                {"questionId": 501, "sortOrder": 1, "question": "问题一", "answer": "回答一", "questionType": "project_experience"},
                {"questionId": 502, "sortOrder": 2, "question": "问题二", "answer": "回答二", "questionType": "project_experience"},
            ]),
            retriever=RecordingRetriever(NotionRetrievalResult.hit(hits)),
            embedding_provider=RecordingEmbeddingProvider(),
            resume_retriever=RecordingResumeRetriever(),
            reranker=reranker,
        )

        self.assertEqual(len(response.questions), 2)
        self.assertEqual(len(reranker.calls), 2)
        self.assertEqual(response.trace.rerank_status, "used")


if __name__ == "__main__":
    unittest.main()
