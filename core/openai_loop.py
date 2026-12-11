import json
from collections.abc import Callable
from contextlib import AbstractContextManager
from typing import Any, Protocol

from openai import OpenAI

from core.config import OPENAI_API_KEY, OPENAI_API_URL


class StreamViewProtocol(Protocol):
    """Protocol for updating a live streaming response display."""

    def update(self, content: str, reasoning_content: str = "") -> None: ...


class LoopUIProtocol(Protocol):
    """UI callbacks required by the OpenAI client conversation loop."""

    def stream_response(self) -> AbstractContextManager[StreamViewProtocol]: ...

    def show_api_error(self, error: Exception) -> None: ...

    def show_generation_interrupted(self) -> None: ...


class OpenAIClientLoop:
    """Manages the OpenAI client lifecycle, streaming responses, and tool-calling loop."""

    def __init__(
        self,
        ui: LoopUIProtocol,
        api_url: str | None = OPENAI_API_URL,
        api_key: str | None = OPENAI_API_KEY,
    ):
        self.ui = ui
        self.api_url = api_url
        self.api_key = api_key
        self.client = self._create_client()

    def _create_client(self) -> OpenAI:
        return OpenAI(base_url=self.api_url, api_key=self.api_key)

    def reset_client(self) -> None:
        try:
            self.client.close()
        except Exception:
            pass
        self.client = self._create_client()

    def list_models(self) -> list[str]:
        if not hasattr(self.client, "models"):
            return []

        response = self.client.models.list()
        items = (
            response.get("data", [])
            if isinstance(response, dict)
            else getattr(response, "data", response)
        )
        if not items:
            return []

        models: list[str] = []
        for item in items:
            if isinstance(item, dict):
                model_id = item.get("id")
            elif isinstance(item, str):
                model_id = item
            else:
                model_id = getattr(item, "id", None)

            if model_id:
                models.append(model_id)

        return models

    def _build_request_kwargs(
        self,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
    ) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": True,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        return kwargs

    def _consume_stream(self, stream: Any) -> tuple[str, str, list[dict[str, Any]]]:
        full_content = ""
        reasoning_content = ""
        tool_calls_dict: dict[int, dict[str, str]] = {}

        with self.ui.stream_response() as renderer:
            for chunk in stream:
                if not chunk.choices:
                    continue

                delta = chunk.choices[0].delta

                reasoning = getattr(delta, "reasoning_content", None) or getattr(
                    delta, "reasoning", None
                )
                if reasoning:
                    reasoning_content += reasoning
                if delta.content:
                    full_content += delta.content
                if reasoning or delta.content:
                    renderer.update(full_content, reasoning_content)

                if delta.tool_calls:
                    for tc in delta.tool_calls:
                        index = tc.index
                        if index not in tool_calls_dict:
                            tool_calls_dict[index] = {
                                "id": tc.id or "",
                                "name": tc.function.name
                                if tc.function and tc.function.name
                                else "",
                                "arguments": "",
                            }
                        if tc.id:
                            tool_calls_dict[index]["id"] = tc.id
                        if tc.function:
                            if tc.function.name:
                                tool_calls_dict[index]["name"] = tc.function.name
                            if tc.function.arguments:
                                tool_calls_dict[index]["arguments"] += tc.function.arguments

        formatted_tool_calls = [
            {
                "id": tool_calls_dict[index]["id"],
                "type": "function",
                "function": {
                    "name": tool_calls_dict[index]["name"],
                    "arguments": tool_calls_dict[index]["arguments"],
                },
            }
            for index in sorted(tool_calls_dict)
        ]

        return full_content, reasoning_content, formatted_tool_calls

    def _execute_tool_calls(
        self,
        formatted_tool_calls: list[dict[str, Any]],
        tool_executor: Callable[[str, dict[str, Any]], dict[str, Any]],
    ) -> list[dict[str, Any]]:
        tool_messages: list[dict[str, Any]] = []

        for tool_call in formatted_tool_calls:
            tool_id = tool_call["id"]
            function_name = tool_call["function"]["name"]
            raw_args = tool_call["function"]["arguments"]

            try:
                arguments = json.loads(raw_args)
                result = tool_executor(function_name, arguments)
            except json.JSONDecodeError as e:
                result = {
                    "error": f"Failed to parse tool arguments: {e!s}",
                    "type": "JSONDecodeError",
                }
            except Exception as e:
                result = {"error": str(e), "type": type(e).__name__}

            tool_messages.append(
                {
                    "role": "tool",
                    "tool_call_id": tool_id,
                    "content": json.dumps(result, ensure_ascii=False),
                }
            )

        return tool_messages

    def run_turn(
        self,
        *,
        model: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        tool_executor: Callable[[str, dict[str, Any]], dict[str, Any]],
    ) -> None:
        while True:
            kwargs = self._build_request_kwargs(model=model, messages=messages, tools=tools)

            try:
                stream = self.client.chat.completions.create(**kwargs)
            except Exception as api_err:
                self.ui.show_api_error(api_err)
                break

            try:
                full_content, reasoning_content, formatted_tool_calls = self._consume_stream(stream)
            except KeyboardInterrupt:
                try:
                    stream.response.close()
                except Exception:
                    pass
                self.reset_client()
                self.ui.show_generation_interrupted()
                break

            assistant_msg: dict[str, Any] = {
                "role": "assistant",
                "content": full_content or "",
            }
            if reasoning_content:
                assistant_msg["reasoning_content"] = reasoning_content

            if not formatted_tool_calls:
                messages.append(assistant_msg)
                break

            assistant_msg["tool_calls"] = formatted_tool_calls
            messages.append(assistant_msg)

            tool_messages = self._execute_tool_calls(formatted_tool_calls, tool_executor)
            messages.extend(tool_messages)
