"""Client for chat-completions APIs compatible with the OpenAI protocol."""

from __future__ import annotations

import json
import math
from collections.abc import Mapping, Sequence
from typing import Final, Literal, TypedDict
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app.model_provider import (
    ModelConfigurationError,
    ModelProviderConfig,
    get_api_key,
)
from app.tool_calling import TextResponse


DEFAULT_OPENAI_ENDPOINT: Final[str] = "https://api.openai.com/v1"
DEFAULT_TIMEOUT_SECONDS: Final[float] = 60.0


class ToolCallResponse(TypedDict):
    """Normalized single tool call, matching the internal 0005 contract."""

    type: Literal["tool_call"]
    id: str
    name: str
    arguments: dict[str, object]


ModelResponse = TextResponse | ToolCallResponse


class ModelRequestError(RuntimeError):
    """Raised when a provider request or its response is invalid."""


class OpenAICompatibleClient:
    """Send chat requests and normalize OpenAI-compatible responses."""

    def __init__(
        self,
        config: ModelProviderConfig,
        api_key: str | None = None,
        timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        if config.provider != "openai-compatible":
            raise ModelConfigurationError(
                f"Unsupported model provider: {config.provider!r}."
            )
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be a positive finite number.")

        self.config = config
        self.api_key = api_key
        self.timeout_seconds = timeout_seconds
        self.endpoint = (config.endpoint or DEFAULT_OPENAI_ENDPOINT).rstrip("/")

    def complete(
        self,
        messages: Sequence[Mapping[str, object]],
        tools: Sequence[Mapping[str, object]] | None = None,
    ) -> ModelResponse:
        """Return text or one normalized tool call from the model."""
        payload: dict[str, object] = {
            "model": self.config.model,
            "messages": [dict(message) for message in messages],
        }
        payload.update(self.config.parameters.as_dict())
        if tools is not None:
            payload["tools"] = [_to_openai_tool(tool) for tool in tools]

        try:
            request_body = json.dumps(payload).encode("utf-8")
        except (TypeError, ValueError) as exc:
            raise ModelRequestError("Model request contains non-JSON data.") from exc

        headers = {"Content-Type": "application/json"}
        if self.api_key is not None:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = Request(
            f"{self.endpoint}/chat/completions",
            data=request_body,
            headers=headers,
            method="POST",
        )
        response_body = self._send(request)
        return _normalize_response(response_body)

    def _send(self, request: Request) -> object:
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                body = response.read()
        except HTTPError as exc:
            raise ModelRequestError(
                f"Model provider returned HTTP {exc.code}."
            ) from exc
        except (URLError, TimeoutError, OSError) as exc:
            raise ModelRequestError(f"Could not connect to model provider: {exc}.") from exc

        try:
            return json.loads(body)
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ModelRequestError("Model provider returned invalid JSON.") from exc


def create_model_client(
    config: ModelProviderConfig,
    environ: Mapping[str, str] | None = None,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
) -> OpenAICompatibleClient:
    """Create the configured provider client or fail without fallback."""
    if config.provider != "openai-compatible":
        raise ModelConfigurationError(
            f"No adapter is available for provider {config.provider!r}."
        )
    return OpenAICompatibleClient(
        config=config,
        api_key=get_api_key(config, environ),
        timeout_seconds=timeout_seconds,
    )


def _to_openai_tool(tool: Mapping[str, object]) -> dict[str, object]:
    name = tool.get("name")
    parameters = tool.get("parameters")
    if not isinstance(name, str) or not name:
        raise ModelRequestError("Tool definition must include a non-empty name.")
    if not isinstance(parameters, Mapping):
        raise ModelRequestError("Tool definition must include an object schema.")

    function: dict[str, object] = {
        "name": name,
        "parameters": dict(parameters),
    }
    description = tool.get("description")
    if description is not None:
        if not isinstance(description, str):
            raise ModelRequestError("Tool description must be a string.")
        function["description"] = description
    return {"type": "function", "function": function}


def _normalize_response(value: object) -> ModelResponse:
    if not isinstance(value, Mapping):
        raise ModelRequestError("Model provider response must be a JSON object.")

    choices = value.get("choices")
    if not isinstance(choices, list) or not choices:
        raise ModelRequestError("Model provider response must contain at least one choice.")
    choice = choices[0]
    if not isinstance(choice, Mapping):
        raise ModelRequestError("Model provider response choice must be an object.")
    message = choice.get("message")
    if not isinstance(message, Mapping):
        raise ModelRequestError("Model provider response must contain a message object.")

    tool_calls = message.get("tool_calls")
    if tool_calls is not None:
        if not isinstance(tool_calls, list):
            raise ModelRequestError("Model tool_calls field must be a list.")
        if len(tool_calls) != 1:
            raise ModelRequestError(
                "Exactly one tool call is supported per model response."
            )
        return _normalize_tool_call(tool_calls[0])

    content = message.get("content")
    if not isinstance(content, str):
        raise ModelRequestError("Model response message must contain string content.")
    return TextResponse(content)


def _normalize_tool_call(value: object) -> ToolCallResponse:
    if not isinstance(value, Mapping):
        raise ModelRequestError("Model tool call must be an object.")
    call_id = value.get("id")
    function = value.get("function")
    if not isinstance(call_id, str) or not call_id.strip():
        raise ModelRequestError("Model tool call must contain a non-empty string id.")
    if not isinstance(function, Mapping):
        raise ModelRequestError("Model tool call must contain a function object.")

    name = function.get("name")
    arguments_json = function.get("arguments")
    if not isinstance(name, str) or not name:
        raise ModelRequestError("Model tool call function must contain a name.")
    if not isinstance(arguments_json, str):
        raise ModelRequestError("Model tool call arguments must be a JSON string.")
    try:
        arguments = json.loads(arguments_json)
    except json.JSONDecodeError as exc:
        raise ModelRequestError("Model tool call arguments contain invalid JSON.") from exc
    if not isinstance(arguments, dict) or not all(
        isinstance(key, str) for key in arguments
    ):
        raise ModelRequestError("Model tool call arguments must decode to an object.")
    return {
        "type": "tool_call",
        "id": call_id,
        "name": name,
        "arguments": arguments,
    }
