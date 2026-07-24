import json
import unittest

from app.services.interview_rerank import (
    DeepSeekInterviewReranker,
    RerankCandidate,
    RerankScore,
    parse_rerank_response,
    select_candidates,
)


class FakeReranker:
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


class FakeLLM:
    def __init__(self, content):
        self.content = content
        self.messages = []

    def invoke(self, messages):
        self.messages.append(messages)
        return type("Response", (), {"content": self.content})()


def candidate(candidate_id, source_type="notion", score=0.5, text=None):
    return RerankCandidate(
        candidate_id=candidate_id,
        source_type=source_type,
        evidence_text=text or f"证据 {candidate_id}",
        deterministic_score=score,
        citation_key=f"{source_type}:{candidate_id}:0",
        original=object(),
    )


class InterviewRerankTests(unittest.TestCase):
    def test_single_high_confidence_candidate_does_not_call_model(self):
        reranker = FakeReranker([0.99])

        result = select_candidates((candidate("c01", score=0.9),), reranker=reranker)

        self.assertEqual(result.status, "not_needed")
        self.assertEqual([item.candidate_id for item in result.selected], ["c01"])
        self.assertEqual(reranker.calls, [])

    def test_ambiguous_candidates_call_model_once_and_use_rerank_threshold_and_top3(self):
        reranker = FakeReranker([0.65, 0.64, 0.91, 0.66])
        candidates = tuple(candidate(f"c{index:02d}", score=0.5 - index * 0.01) for index in range(1, 5))

        result = select_candidates(candidates, reranker=reranker, deterministic_threshold=0.45)

        self.assertEqual(result.status, "used")
        self.assertEqual([item.candidate_id for item in result.selected], ["c03", "c04", "c01"])
        self.assertEqual(len(reranker.calls), 1)

    def test_payload_is_opaque_and_bounded(self):
        llm = FakeLLM('[{"candidateId":"c01","relevanceScore":0.8}]')
        reranker = DeepSeekInterviewReranker(llm=llm)
        evidence = "回答正文 question answer source_key embedding prompt " + "证据" * 500 + " https://private.example/page"

        reranker.rerank((candidate("c01", text=evidence),))

        payload = json.loads(llm.messages[0][1].content)
        self.assertEqual(set(payload), {"candidates"})
        self.assertEqual(set(payload["candidates"][0]), {"candidateId", "source", "type", "evidenceText"})
        encoded = json.dumps(payload, ensure_ascii=False)
        self.assertNotIn("source_key", encoded)
        self.assertNotIn("embedding", encoded)
        self.assertNotIn("prompt", encoded)
        self.assertNotIn("https://", encoded)
        self.assertLessEqual(len(payload["candidates"][0]["evidenceText"]), 320)

    def test_invalid_responses_are_rejected_strictly(self):
        invalid_responses = (
            '[{"candidateId":"unknown","relevanceScore":0.8}]',
            '[{"candidateId":"c01","relevanceScore":0.8},{"candidateId":"c01","relevanceScore":0.7}]',
            '[{"candidateId":"c01","relevanceScore":1.1}]',
            '[{"candidateId":"c01","relevanceScore":"0.8"}]',
            '[{"candidateId":"c01","relevanceScore":true}]',
            '[{"candidateId":"c01","relevanceScore":NaN}]',
            '[{"candidateId":"c01","relevanceScore":0.8,"extra":1}]',
        )
        for content in invalid_responses:
            with self.subTest(content=content):
                with self.assertRaises(ValueError):
                    parse_rerank_response(content, ("c01", "c02"))

    def test_provider_failure_falls_back_without_bypassing_deterministic_threshold(self):
        reranker = FakeReranker(error=TimeoutError("timeout"))
        candidates = (candidate("c01", score=0.50), candidate("c02", score=0.44))

        result = select_candidates(candidates, reranker=reranker, deterministic_threshold=0.45)

        self.assertEqual(result.status, "fallback_deterministic")
        self.assertEqual([item.candidate_id for item in result.selected], ["c01"])
        self.assertEqual(len(reranker.calls), 1)

    def test_invalid_provider_json_uses_deterministic_fallback(self):
        class InvalidReranker:
            def rerank(self, candidates):
                parse_rerank_response('[{"candidateId":"bad","relevanceScore":0.9}]', [item.candidate_id for item in candidates])

        result = select_candidates(
            (candidate("c01", score=0.49), candidate("c02", score=0.20)),
            reranker=InvalidReranker(),
        )

        self.assertEqual(result.status, "fallback_deterministic")
        self.assertEqual([item.candidate_id for item in result.selected], ["c01"])


if __name__ == "__main__":
    unittest.main()
