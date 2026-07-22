"""DeepSeek adapter for the first, free-text interview parsing pass."""

from __future__ import annotations

import json
import logging
from typing import Any, Protocol

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from app.config import get_settings
from app.models.schemas import InterviewLLMParsePayload

logger = logging.getLogger(__name__)

INTERVIEW_PARSE_PROMPT_VERSION = "interview-parse-v1"

_SYSTEM_PROMPT = """你是面试记录结构化专家。
请把用户提供的面试复盘文本整理成问题和回答列表。

规则：
- 识别自然语言中的面试官问题和候选人回答，不要求存在 Q:/A: 标签。
- 连续追问同一个主题时合并为一个问题；被打断后继续的回答合并到同一回答。
- 忽略寒暄、过渡语、没有实际内容的片段。
- 只能整理输入文本中真实出现的内容，不补造问题、回答或个人经历。
- 为每道题判断 questionType，只能使用 project_experience、internship_experience、general_technical、mixed。
- project_experience 表示明确询问候选人的项目、负责内容、项目决策或项目结果；internship_experience 表示明确询问候选人的实习经历、职责或实习项目；mixed 表示通用技术问题同时带有明确的个人项目/实习上下文。
- 没有明确出现“你的项目”“你负责的”“实习期间”“你做过”等个人经历语境时，必须使用 general_technical；无法可靠判断时也使用 general_technical。
- 每个问题和回答都必须是非空字符串。
- 只返回 JSON，不要 Markdown 代码块，不要解释。

返回格式：
{
  "questions": [
    {"sortOrder": 1, "question": "问题", "answer": "回答", "questionType": "general_technical"}
  ]
}
"""


class InterviewLLMParser(Protocol):
    def parse(self, text: str) -> list[dict[str, Any]]:
        ...


def _strip_json_fence(content: str) -> str:
    value = content.strip()
    if value.startswith("```"):
        lines = value.splitlines()
        if lines and lines[0].strip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        value = "\n".join(lines).strip()
    return value


def _parse_response(content: str) -> list[dict[str, Any]]:
    try:
        payload = InterviewLLMParsePayload.model_validate(
            json.loads(_strip_json_fence(content))
        )
    except Exception as exc:
        raise ValueError("llm_interview_parse_invalid_response") from exc

    return [item.model_dump(by_alias=True) for item in payload.questions]


class DeepSeekInterviewLLMParser:
    """Use the configured OpenAI-compatible DeepSeek model for Q&A extraction."""

    def __init__(self, llm: Any | None = None) -> None:
        settings = get_settings()
        self.llm = llm or ChatOpenAI(
            api_key=settings.deepseek_api_key,
            base_url=settings.deepseek_base_url,
            model=settings.deepseek_model,
            temperature=0,
            timeout=30,
            max_retries=0,
        )

    def parse(self, text: str) -> list[dict[str, Any]]:
        if not text.strip():
            raise ValueError("llm_interview_parse_empty_text")

        response = self.llm.invoke([
            SystemMessage(content=_SYSTEM_PROMPT),
            HumanMessage(content=f"## 面试记录\n{text}"),
        ])
        content = getattr(response, "content", response)
        if not isinstance(content, str):
            raise ValueError("llm_interview_parse_invalid_content")
        return _parse_response(content)


def build_interview_llm_parser() -> DeepSeekInterviewLLMParser:
    return DeepSeekInterviewLLMParser()


def try_llm_parse(text: str, parser: InterviewLLMParser | None = None) -> list[dict[str, Any]] | None:
    """Return LLM questions or None, keeping parser failures fail-soft."""

    try:
        return (parser or build_interview_llm_parser()).parse(text)
    except Exception as exc:  # network/provider/JSON failures use deterministic fallback
        logger.warning(
            "interview_llm_parse_failed stage=%s error=%s",
            INTERVIEW_PARSE_PROMPT_VERSION,
            type(exc).__name__,
        )
        return None
