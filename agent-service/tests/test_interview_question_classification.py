import unittest

from pydantic import ValidationError

from app.models.interview_analysis import InterviewAnalyzeQuestionInput
from app.models.schemas import InterviewLLMQuestion, InterviewQuestion


class InterviewQuestionClassificationTests(unittest.TestCase):
    def test_parse_question_defaults_to_general_technical(self):
        question = InterviewQuestion(question="什么是幂等？", answer="避免重复副作用。", sortOrder=1)
        self.assertEqual(question.questionType, "general_technical")
        self.assertEqual(question.questionTypeSource, "model")

    def test_llm_question_accepts_classification(self):
        question = InterviewLLMQuestion.model_validate({
            "sortOrder": 1,
            "question": "你在项目中如何处理重复消费？",
            "answer": "使用业务唯一键。",
            "questionType": "project_experience",
        })
        self.assertEqual(question.question_type, "project_experience")

    def test_invalid_classification_is_rejected(self):
        with self.assertRaises(ValidationError):
            InterviewLLMQuestion.model_validate({
                "sortOrder": 1,
                "question": "问题",
                "answer": "回答",
                "questionType": "personal_guess",
            })

    def test_analyze_input_defaults_and_accepts_user_override(self):
        default = InterviewAnalyzeQuestionInput.model_validate({
            "questionId": 1,
            "sortOrder": 1,
            "question": "什么是幂等？",
            "answer": "避免重复副作用。",
        })
        self.assertEqual(default.question_type, "general_technical")
        overridden = InterviewAnalyzeQuestionInput.model_validate({
            "questionId": 2,
            "sortOrder": 1,
            "question": "你在项目中如何处理重复消费？",
            "answer": "使用业务唯一键。",
            "questionType": "project_experience",
            "questionTypeSource": "user",
        })
        self.assertEqual(overridden.question_type_source, "user")


if __name__ == "__main__":
    unittest.main()
