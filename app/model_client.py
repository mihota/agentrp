"""Shared model client with provider-specific request formatting."""

from __future__ import annotations

import json
import math
import re
import time
import uuid
from collections.abc import Mapping, Sequence
from typing import Final, Literal, TypedDict
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app.model_provider import (
    ModelConfigurationError,
    ModelProviderConfig,
    get_api_key,
)
from app.debug_logging import ModelDebugLog
from app.tool_calling import TextResponse


DEFAULT_OPENAI_ENDPOINT: Final[str] = "https://api.openai.com/v1"
DEFAULT_OLLAMA_ENDPOINT: Final[str] = "http://localhost:11434"
DEFAULT_TIMEOUT_SECONDS: Final[float] = 60.0
_OLLAMA_NUMERIC_PARAMETERS: Final[tuple[str, ...]] = ("temperature", "top_p")
_BEARER_SECRET: Final[re.Pattern[str]] = re.compile(
    r"(?i)\bBearer\s+[A-Za-z0-9._~+/-]+=*"
)
_NAMED_SECRET: Final[re.Pattern[str]] = re.compile(
    r"(?i)(\b(?:password|[A-Za-z0-9_-]*token|api[_-]?key)\b\s*[\"']?\s*[:=]\s*[\"']?)([^\"',\s}\]]+)"
)
_API_KEY_SECRET: Final[re.Pattern[str]] = re.compile(
    r"\b(?:sk|rk|pk)[-_][A-Za-z0-9_-]{8,}\b"
)


class ToolCallResponse(TypedDict):
    """Normalized single tool call, matching the internal 0005 contract."""

    type: Literal["tool_call"]
    id: str
    name: str
    arguments: dict[str, object]


ModelResponse = TextResponse | ToolCallResponse


class ModelRequestError(RuntimeError):
    """Raised when a provider request or its response is invalid."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        debug_excerpt: str | None = None,
    ) -> None:
        self.status_code = status_code
        self.debug_excerpt = debug_excerpt
        super().__init__(message)


class ModelRequestTimeout(ModelRequestError):
    """Raised when a model request exceeds its configured timeout."""

    def __init__(self, timeout_seconds: float) -> None:
        self.timeout_seconds = timeout_seconds
        super().__init__(
            f"Model request timed out after {timeout_seconds:g} seconds."
        )


class ModelProviderClient:
    """Send model requests using one shared transport and provider formatters."""

    def __init__(
        self,
        config: ModelProviderConfig,
        api_key: str | None = None,
        timeout_seconds: float | None = None,
    ) -> None:
        if config.provider not in {"openai-compatible", "ollama"}:
            raise ModelConfigurationError(
                f"Unsupported model provider: {config.provider!r}."
            )
        effective_timeout = (
            config.model_timeout_seconds
            if timeout_seconds is None
            else timeout_seconds
        )
        if not math.isfinite(effective_timeout) or effective_timeout <= 0:
            raise ValueError("timeout_seconds must be a positive finite number.")

        self.config = config
        self.api_key = api_key
        self.timeout_seconds = effective_timeout
        default_endpoint = (
            DEFAULT_OLLAMA_ENDPOINT
            if config.provider == "ollama"
            else DEFAULT_OPENAI_ENDPOINT
        )
        self.endpoint = (config.endpoint or default_endpoint).rstrip("/")
        self._debug_log: ModelDebugLog | None = None
        if config.debug_logging:
            try:
                self._debug_log = ModelDebugLog(
                    config.debug_log_file,
                    config.debug_log_max_bytes,
                    config.debug_log_backup_count,
                )
            except OSError as exc:
                raise ModelConfigurationError(
                    f"Could not initialize debug log at "
                    f"{config.debug_log_file}: {exc}."
                ) from exc

    def complete(
        self,
        messages: Sequence[Mapping[str, object]],
        tools: Sequence[Mapping[str, object]] | None = None,
    ) -> ModelResponse:
        """Return text or one normalized tool call from the configured provider."""
        request_id = uuid.uuid4().hex
        started = time.monotonic()
        try:
            response = self._complete_request(messages, tools)
        except Exception as error:
            self._write_debug_event(
                request_id,
                started,
                error=error,
            )
            raise
        self._write_debug_event(request_id, started, response=response)
        return response

    def _complete_request(
        self,
        messages: Sequence[Mapping[str, object]],
        tools: Sequence[Mapping[str, object]] | None,
    ) -> ModelResponse:
        payload, path = _format_request(self.config, messages, tools)
        try:
            request_body = json.dumps(payload).encode("utf-8")
        except (TypeError, ValueError) as exc:
            raise ModelRequestError("Model request contains non-JSON data.") from exc

        headers = {"Content-Type": "application/json"}
        if self.api_key is not None:
            headers["Authorization"] = f"Bearer {self.api_key}"
        request = Request(
            f"{self.endpoint}{path}",
            data=request_body,
            headers=headers,
            method="POST",
        )
        response_body = self._send(request)
        if self.config.provider == "ollama":
            return _normalize_ollama_response(_decode_ollama_response(response_body))
        return _normalize_openai_response(_decode_openai_response(response_body))

    def _write_debug_event(
        self,
        request_id: str,
        started: float,
        *,
        response: ModelResponse | None = None,
        error: Exception | None = None,
    ) -> None:
        if self._debug_log is None:
            return
        event: dict[str, object] = {
            "request_id": request_id,
            "stage": "model_request",
            "provider": self.config.provider,
            "model": self.config.model,
            "duration_ms": round((time.monotonic() - started) * 1000, 3),
        }
        if error is not None:
            event["outcome"] = "timeout" if isinstance(error, ModelRequestTimeout) else "error"
            event["exception_type"] = type(error).__name__
            event["http_status"] = getattr(error, "status_code", None)
            excerpt = getattr(error, "debug_excerpt", None)
            if excerpt is None:
                excerpt = str(error)
            if self.config.include_error_excerpt:
                event["excerpt"] = _redact_excerpt(excerpt)
        else:
            event["outcome"] = "success"
            response_type = "text" if isinstance(response, TextResponse) else "tool_call"
            event["response_type"] = response_type
            if (
                response_type == "text"
                and self.config.include_response_excerpt
                and isinstance(response, TextResponse)
            ):
                event["excerpt"] = _redact_excerpt(response.text)
        self._debug_log.write(event)

    def _send(self, request: Request) -> bytes:
        try:
            with urlopen(request, timeout=self.timeout_seconds) as response:
                return response.read()
        except HTTPError as exc:
            try:
                error_excerpt = exc.read(2048).decode("utf-8", errors="replace")
            except OSError:
                error_excerpt = None
            raise ModelRequestError(
                f"Model provider returned HTTP {exc.code}.",
                status_code=exc.code,
                debug_excerpt=error_excerpt,
            ) from exc
        except URLError as exc:
            if isinstance(exc.reason, TimeoutError):
                raise ModelRequestTimeout(self.timeout_seconds) from exc
            raise ModelRequestError(
                f"Could not connect to model provider: {exc}.",
                debug_excerpt=str(exc.reason),
            ) from exc
        except TimeoutError as exc:
            raise ModelRequestTimeout(self.timeout_seconds) from exc
        except OSError as exc:
            raise ModelRequestError(
                f"Could not connect to model provider: {exc}.",
                debug_excerpt=str(exc),
            ) from exc


def _redact_excerpt(value: str) -> str:
    redacted = _BEARER_SECRET.sub("Bearer [REDACTED]", value)
    redacted = _NAMED_SECRET.sub(r"\1[REDACTED]", redacted)
    redacted = _API_KEY_SECRET.sub("[REDACTED]", redacted)
    return redacted[:512]


def create_model_client(
    config: ModelProviderConfig,
    environ: Mapping[str, str] | None = None,
    timeout_seconds: float | None = None,
) -> ModelProviderClient:
    """Create the configured provider client or fail without fallback."""
    if config.provider not in {"openai-compatible", "ollama"}:
        raise ModelConfigurationError(
            f"No adapter is available for provider {config.provider!r}."
        )
    return ModelProviderClient(
        config=config,
        api_key=get_api_key(config, environ),
        timeout_seconds=timeout_seconds,
    )


def _format_request(
    config: ModelProviderConfig,
    messages: Sequence[Mapping[str, object]],
    tools: Sequence[Mapping[str, object]] | None,
) -> tuple[dict[str, object], str]:
    if config.provider == "ollama":
        return _format_ollama_request(config, messages, tools), "/api/chat"
    return _format_openai_request(config, messages, tools), "/chat/completions"


def _format_openai_request(
    config: ModelProviderConfig,
    messages: Sequence[Mapping[str, object]],
    tools: Sequence[Mapping[str, object]] | None,
) -> dict[str, object]:
    if config.parameters.think is not None:
        raise ModelConfigurationError(
            "The openai-compatible provider does not support the 'think' parameter."
        )
    payload: dict[str, object] = {
        "model": config.model,
        "messages": [dict(message) for message in messages],
    }
    payload.update(config.parameters.as_dict())
    if tools is not None:
        payload["tools"] = [_to_function_tool(tool) for tool in tools]
    return payload


def _format_ollama_request(
    config: ModelProviderConfig,
    messages: Sequence[Mapping[str, object]],
    tools: Sequence[Mapping[str, object]] | None,
) -> dict[str, object]:
    payload: dict[str, object] = {
        "model": config.model,
        "messages": [_to_ollama_message(message) for message in messages],
    }
    if config.parameters.stream is not None:
        payload["stream"] = config.parameters.stream
    if config.parameters.think is not None:
        payload["think"] = config.parameters.think

    options: dict[str, float | int] = {}
    for name in _OLLAMA_NUMERIC_PARAMETERS:
        value = getattr(config.parameters, name)
        if value is not None:
            options[name] = value
    if config.parameters.max_tokens is not None:
        options["num_predict"] = config.parameters.max_tokens
    if options:
        payload["options"] = options
    if tools is not None:
        payload["tools"] = [_to_function_tool(tool) for tool in tools]
    return payload


def _to_ollama_message(message: Mapping[str, object]) -> dict[str, object]:
    role = message.get("role")
    if not isinstance(role, str) or role not in {
        "system",
        "user",
        "assistant",
        "tool",
    }:
        raise ModelRequestError("Ollama message must have a supported role.")

    content = message.get("content")
    if content is None:
        content = ""
    if not isinstance(content, str):
        raise ModelRequestError("Ollama message content must be a string.")
    result: dict[str, object] = {"role": role, "content": content}

    tool_calls = message.get("tool_calls")
    if tool_calls is not None:
        if role != "assistant" or not isinstance(tool_calls, list):
            raise ModelRequestError(
                "Ollama tool_calls must be an assistant message list."
            )
        result["tool_calls"] = [
            _to_ollama_message_tool_call(tool_call) for tool_call in tool_calls
        ]
    return result


def _to_ollama_message_tool_call(value: object) -> dict[str, object]:
    if not isinstance(value, Mapping):
        raise ModelRequestError("Ollama message tool call must be an object.")
    function = value.get("function")
    if not isinstance(function, Mapping):
        raise ModelRequestError("Ollama message tool call must contain a function.")

    name = function.get("name")
    arguments = function.get("arguments")
    if isinstance(arguments, str):
        try:
            arguments = json.loads(arguments)
        except json.JSONDecodeError as exc:
            raise ModelRequestError(
                "Ollama message tool call arguments contain invalid JSON."
            ) from exc
    if (
        not isinstance(name, str)
        or not name
        or not isinstance(arguments, Mapping)
        or not all(isinstance(key, str) for key in arguments)
    ):
        raise ModelRequestError(
            "Ollama message tool call must have a name and object arguments."
        )
    return {"function": {"name": name, "arguments": dict(arguments)}}


def _to_function_tool(tool: Mapping[str, object]) -> dict[str, object]:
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


def _decode_openai_response(body: bytes) -> object:
    try:
        return json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        content: list[str] = []
        tool_calls: dict[int, dict[str, object]] = {}
        found_chunk = False
        for line in body.splitlines():
            if not line.startswith(b"data:"):
                continue
            data = line[len(b"data:") :].strip()
            if not data:
                continue
            if data == b"[DONE]":
                break
            try:
                chunk = json.loads(data)
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ModelRequestError(
                    "Model provider returned invalid streaming JSON."
                ) from exc
            if not isinstance(chunk, Mapping):
                raise ModelRequestError(
                    "OpenAI streaming response must contain JSON objects."
                )
            found_chunk = True
            choices = chunk.get("choices")
            if not isinstance(choices, list):
                raise ModelRequestError(
                    "OpenAI streaming response must contain a choices list."
                )
            if not choices:
                continue
            choice = choices[0]
            if not isinstance(choice, Mapping):
                raise ModelRequestError(
                    "OpenAI streaming choice must be an object."
                )
            delta = choice.get("delta", {})
            if not isinstance(delta, Mapping):
                raise ModelRequestError(
                    "OpenAI streaming delta must be an object."
                )
            delta_content = delta.get("content")
            if delta_content is not None:
                if not isinstance(delta_content, str):
                    raise ModelRequestError(
                        "OpenAI streaming content must be a string."
                    )
                content.append(delta_content)
            fragments = delta.get("tool_calls")
            if fragments is not None:
                if not isinstance(fragments, list):
                    raise ModelRequestError(
                        "OpenAI streaming tool_calls must be a list."
                    )
                _append_openai_tool_call_fragments(tool_calls, fragments)

        if not found_chunk:
            raise ModelRequestError("Model provider returned invalid JSON.")
        message: dict[str, object] = {"content": "".join(content)}
        if tool_calls:
            message["tool_calls"] = [
                tool_calls[index] for index in sorted(tool_calls)
            ]
        return {"choices": [{"message": message}]}


def _append_openai_tool_call_fragments(
    accumulated: dict[int, dict[str, object]],
    fragments: list[object],
) -> None:
    for fragment in fragments:
        if not isinstance(fragment, Mapping):
            raise ModelRequestError(
                "OpenAI streaming tool call must be an object."
            )
        index = fragment.get("index", 0)
        if type(index) is not int or index < 0:
            raise ModelRequestError(
                "OpenAI streaming tool call index must be a non-negative integer."
            )
        call = accumulated.setdefault(
            index,
            {"id": "", "type": "function", "function": {"name": "", "arguments": ""}},
        )
        call_id = fragment.get("id")
        if call_id is not None:
            if not isinstance(call_id, str):
                raise ModelRequestError("OpenAI streaming tool call id must be a string.")
            call["id"] = call_id
        function = fragment.get("function")
        if function is None:
            continue
        if not isinstance(function, Mapping):
            raise ModelRequestError(
                "OpenAI streaming tool call function must be an object."
            )
        current_function = call["function"]
        if not isinstance(current_function, dict):
            raise ModelRequestError(
                "OpenAI streaming tool call function state is invalid."
            )
        for field in ("name", "arguments"):
            part = function.get(field)
            if part is None:
                continue
            if not isinstance(part, str):
                raise ModelRequestError(
                    f"OpenAI streaming tool call {field} must be a string."
                )
            current_function[field] = str(current_function[field]) + part


def _decode_ollama_response(body: bytes) -> object:
    try:
        return json.loads(body)
    except (UnicodeDecodeError, json.JSONDecodeError):
        content: list[str] = []
        tool_calls: list[object] = []
        found_chunk = False
        for line in body.splitlines():
            if not line.strip():
                continue
            try:
                chunk = json.loads(line)
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ModelRequestError(
                    "Model provider returned invalid JSON."
                ) from exc
            if not isinstance(chunk, Mapping):
                raise ModelRequestError(
                    "Ollama streaming response must contain JSON objects."
                )
            found_chunk = True
            message = chunk.get("message")
            if not isinstance(message, Mapping):
                raise ModelRequestError(
                    "Ollama streaming response must contain a message object."
                )
            chunk_content = message.get("content", "")
            if not isinstance(chunk_content, str):
                raise ModelRequestError(
                    "Ollama streaming message content must be a string."
                )
            content.append(chunk_content)
            chunk_tool_calls = message.get("tool_calls")
            if chunk_tool_calls is not None:
                if not isinstance(chunk_tool_calls, list):
                    raise ModelRequestError("Ollama tool_calls field must be a list.")
                tool_calls.extend(chunk_tool_calls)

        if not found_chunk:
            raise ModelRequestError("Model provider returned invalid JSON.")
        message_result: dict[str, object] = {"content": "".join(content)}
        if tool_calls:
            message_result["tool_calls"] = tool_calls
        return {"message": message_result}


def _normalize_openai_response(value: object) -> ModelResponse:
    if not isinstance(value, Mapping):
        raise ModelRequestError("Model provider response must be a JSON object.")

    choices = value.get("choices")
    if not isinstance(choices, list) or not choices:
        raise ModelRequestError(
            "Model provider response must contain at least one choice."
        )
    choice = choices[0]
    if not isinstance(choice, Mapping):
        raise ModelRequestError("Model provider response choice must be an object.")
    message = choice.get("message")
    if not isinstance(message, Mapping):
        raise ModelRequestError(
            "Model provider response must contain a message object."
        )

    tool_calls = message.get("tool_calls")
    if tool_calls is not None:
        if not isinstance(tool_calls, list):
            raise ModelRequestError("Model tool_calls field must be a list.")
        if len(tool_calls) != 1:
            raise ModelRequestError(
                "Exactly one tool call is supported per model response."
            )
        return _normalize_openai_tool_call(tool_calls[0])

    content = message.get("content")
    if not isinstance(content, str):
        raise ModelRequestError("Model response message must contain string content.")
    return TextResponse(content)


def _normalize_openai_tool_call(value: object) -> ToolCallResponse:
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
        raise ModelRequestError(
            "Model tool call arguments contain invalid JSON."
        ) from exc
    if not isinstance(arguments, dict) or not all(
        isinstance(key, str) for key in arguments
    ):
        raise ModelRequestError(
            "Model tool call arguments must decode to an object."
        )
    return {
        "type": "tool_call",
        "id": call_id,
        "name": name,
        "arguments": arguments,
    }


def _normalize_ollama_response(value: object) -> ModelResponse:
    if not isinstance(value, Mapping):
        raise ModelRequestError("Model provider response must be a JSON object.")
    message = value.get("message")
    if not isinstance(message, Mapping):
        raise ModelRequestError("Ollama response must contain a message object.")

    tool_calls = message.get("tool_calls")
    if tool_calls is not None:
        if not isinstance(tool_calls, list):
            raise ModelRequestError("Ollama tool_calls field must be a list.")
        if len(tool_calls) != 1:
            raise ModelRequestError(
                "Exactly one tool call is supported per model response."
            )
        return _normalize_ollama_tool_call(tool_calls[0])

    content = message.get("content")
    if not isinstance(content, str):
        raise ModelRequestError(
            "Ollama response message must contain string content."
        )
    return TextResponse(content)


def _normalize_ollama_tool_call(value: object) -> ToolCallResponse:
    if not isinstance(value, Mapping):
        raise ModelRequestError("Ollama tool call must be an object.")
    function = value.get("function")
    if not isinstance(function, Mapping):
        raise ModelRequestError("Ollama tool call must contain a function object.")
    name = function.get("name")
    arguments = function.get("arguments")
    if (
        not isinstance(name, str)
        or not name
        or not isinstance(arguments, Mapping)
        or not all(isinstance(key, str) for key in arguments)
    ):
        raise ModelRequestError(
            "Ollama tool call must contain a name and object arguments."
        )
    return {
        "type": "tool_call",
        "id": f"ollama_{uuid.uuid4().hex}",
        "name": name,
        "arguments": dict(arguments),
    }
