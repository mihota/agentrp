"""Handle normalized model tool calls without bypassing shell approval."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from app.shell_executor import ShellExecutor, ShellResult


class ToolCallError(ValueError):
    """Raised when a normalized model response contains an invalid tool call."""


@dataclass(frozen=True)
class TextResponse:
    text: str

    def as_dict(self) -> dict[str, str]:
        return {"type": "text", "text": self.text}


@dataclass(frozen=True)
class ToolResult:
    tool_call_id: str
    result: ShellResult

    def as_dict(self) -> dict[str, object]:
        return {
            "type": "tool_result",
            "tool_call_id": self.tool_call_id,
            "result": self.result.as_dict(),
        }


def run_shell_tool_definition() -> dict[str, object]:
    """Return the provider-neutral definition of the available shell tool."""
    return {
        "name": "run_shell",
        "description": "Run a shell command after the user approves it.",
        "parameters": {
            "type": "object",
            "properties": {
                "command": {
                    "type": "string",
                    "description": "Non-empty shell command to run.",
                },
                "reason": {
                    "type": "string",
                    "description": "Optional explanation shown to the user.",
                },
            },
            "required": ["command"],
            "additionalProperties": False,
        },
    }


def handle_model_response(
    response: object,
    shell_executor: ShellExecutor,
) -> TextResponse | ToolResult:
    """Return text unchanged or validate and execute one normalized tool call.

    Provider-specific parsing and normalization belong to the model adapter.
    """
    if isinstance(response, TextResponse):
        return response
    if not isinstance(response, Mapping):
        raise ToolCallError("Model response must be a structured object.")

    response_type = response.get("type")
    if response_type == "text":
        text = response.get("text")
        if not isinstance(text, str):
            raise ToolCallError("Text response must contain a string 'text' field.")
        return TextResponse(text)

    if response_type == "tool_call":
        call = response
    elif response_type == "tool_calls":
        calls = response.get("tool_calls")
        if not isinstance(calls, (list, tuple)):
            raise ToolCallError("Model tool_calls must be a list.")
        if len(calls) != 1:
            raise ToolCallError("Exactly one tool call is supported per model response.")
        call = calls[0]
        if not isinstance(call, Mapping):
            raise ToolCallError("Model tool call must be a structured object.")
    else:
        raise ToolCallError(f"Unsupported model response type: {response_type!r}.")

    return _execute_run_shell(call, shell_executor)


def _execute_run_shell(
    call: Mapping[str, object],
    shell_executor: ShellExecutor,
) -> ToolResult:
    call_id = call.get("id")
    if not isinstance(call_id, str) or not call_id.strip():
        raise ToolCallError("Tool call must contain a non-empty string 'id'.")

    name = call.get("name")
    if not isinstance(name, str) or not name:
        raise ToolCallError("Tool call must contain a non-empty string 'name'.")
    if name != "run_shell":
        raise ToolCallError(f"Unknown tool: {name!r}.")

    arguments = call.get("arguments")
    if not isinstance(arguments, Mapping):
        raise ToolCallError("Tool call 'arguments' must be an object.")
    if set(arguments) - {"command", "reason"}:
        raise ToolCallError("run_shell arguments may contain only 'command' and 'reason'.")

    command = arguments.get("command")
    if not isinstance(command, str) or not command.strip():
        raise ToolCallError("'command' must be a non-empty string.")

    reason = arguments.get("reason")
    if "reason" in arguments and not isinstance(reason, str):
        raise ToolCallError("'reason' must be a string when provided.")

    return ToolResult(
        tool_call_id=call_id,
        result=shell_executor.run(command, reason),
    )
