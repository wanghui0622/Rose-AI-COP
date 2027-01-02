from __future__ import annotations

import json
from typing import Any, List, Optional

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from app.modeling.fallback import FallbackModeler


class DemoChatModel(BaseChatModel):
    """无密钥时的 LangChain 演示聊天模型，按业务关键词返回结构化 IR。"""

    @property
    def _llm_type(self) -> str:
        return "rose-demo-chat"

    def _generate(
        self,
        messages: List[BaseMessage],
        stop: Optional[List[str]] = None,
        run_manager: Optional[CallbackManagerForLLMRun] = None,
        **kwargs: Any,
    ) -> ChatResult:
        problem_text = _last_human_text(messages)
        draft = FallbackModeler().build(problem_text)
        payload = {
            "ir": draft.ir,
            "notes": draft.notes,
        }
        message = AIMessage(content=json.dumps(payload, ensure_ascii=False))
        return ChatResult(generations=[ChatGeneration(message=message)])


def _last_human_text(messages: List[BaseMessage]) -> str:
    for message in reversed(messages):
        if message.type == "human":
            content = message.content
            return content if isinstance(content, str) else str(content)
    if messages:
        content = messages[-1].content
        return content if isinstance(content, str) else str(content)
    return ""
