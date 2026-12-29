"""Scripted chat model used by the offline eval smoke mode."""

from __future__ import annotations

from typing import Any

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult


class ScriptedChatModel(BaseChatModel):
    """Returns a fixed sequence of AI messages. Does not call a network API."""

    responses: list[AIMessage]
    cursor: int = 0

    @property
    def _llm_type(self) -> str:
        return "scripted-smoke-model"

    def bind_tools(self, tools: Any, **kwargs: Any) -> "ScriptedChatModel":
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        if self.cursor >= len(self.responses):
            message = AIMessage(content="No scripted response left.")
        else:
            message = self.responses[self.cursor]
            self.cursor += 1
        return ChatResult(generations=[ChatGeneration(message=message)])


def script_for_task(task: dict[str, Any]) -> ScriptedChatModel:
    tool_calls = []
    for index, call in enumerate(task["smoke_calls"], start=1):
        tool_calls.append(
            {
                "name": call["name"],
                "args": call["args"],
                "id": f"{task['id']}-{index}",
                "type": "tool_call",
            }
        )
    first = AIMessage(content="", tool_calls=tool_calls)
    final = AIMessage(content=f"Answer: {task['expected_answer']}")
    return ScriptedChatModel(responses=[first, final])
