from __future__ import annotations

import io
import unittest
from unittest.mock import Mock, patch

from app.shell_executor import ShellExecutor, ShellResult
from app.tool_calling import (
    TextResponse,
    ToolCallError,
    ToolResult,
    handle_model_response,
    run_shell_tool_definition,
)


def completed_result(command: str = "") -> ShellResult:
    return ShellResult(
        status="completed",
        command=command,
        exit_code=0,
        stdout="output",
        stderr="",
        duration_ms=1,
        timed_out=False,
        error=None,
    )


class ToolCallingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.shell_executor = Mock()
        self.shell_executor.run.return_value = completed_result()

    def test_text_response_is_returned_without_interpreting_markdown_command(self) -> None:
        text = "Try this:\n```sh\nls -la\n```"

        response = handle_model_response(
            {"type": "text", "text": text},
            self.shell_executor,
        )

        self.assertEqual(response, TextResponse(text))
        self.shell_executor.run.assert_not_called()

    def test_run_shell_is_validated_and_delegated_to_hitl_executor(self) -> None:
        response = handle_model_response(
            {
                "type": "tool_call",
                "id": "call_123",
                "name": "run_shell",
                "arguments": {
                    "command": "ls -la",
                    "reason": "Show the current directory",
                },
            },
            self.shell_executor,
        )

        self.assertIsInstance(response, ToolResult)
        self.assertEqual(response.tool_call_id, "call_123")
        self.assertEqual(response.result.stdout, "output")
        self.shell_executor.run.assert_called_once_with(
            "ls -la",
            "Show the current directory",
        )

    def test_optional_reason_may_be_omitted(self) -> None:
        handle_model_response(
            {
                "type": "tool_call",
                "id": "call_123",
                "name": "run_shell",
                "arguments": {"command": "pwd"},
            },
            self.shell_executor,
        )

        self.shell_executor.run.assert_called_once_with("pwd", None)

    def test_rejection_remains_a_rejected_tool_result(self) -> None:
        rejected = ShellResult(
            status="rejected",
            command="rm file",
            exit_code=None,
            stdout="",
            stderr="",
            duration_ms=0,
            timed_out=False,
            error=None,
        )
        self.shell_executor.run.side_effect = None
        self.shell_executor.run.return_value = rejected

        response = handle_model_response(
            {
                "type": "tool_call",
                "id": "call_456",
                "name": "run_shell",
                "arguments": {"command": "rm file"},
            },
            self.shell_executor,
        )

        self.assertEqual(response.as_dict()["tool_call_id"], "call_456")
        self.assertEqual(response.result.status, "rejected")
        self.shell_executor.run.assert_called_once()

    def test_real_executor_requires_approval_before_running_tool_command(self) -> None:
        output = io.StringIO()
        with (
            patch("sys.stdin", io.StringIO("o\n")),
            patch("sys.stdout", output),
        ):
            response = handle_model_response(
                {
                    "type": "tool_call",
                    "id": "call_rejected",
                    "name": "run_shell",
                    "arguments": {"command": "printf should-not-run"},
                },
                ShellExecutor(),
            )

        self.assertEqual(response.tool_call_id, "call_rejected")
        self.assertEqual(response.result.status, "rejected")
        self.assertEqual(response.result.stdout, "")
        self.assertIn("printf should-not-run", output.getvalue())

    def test_tool_result_keeps_call_id_and_shell_execution_error(self) -> None:
        error_result = ShellResult(
            status="error",
            command="missing",
            exit_code=None,
            stdout="",
            stderr="",
            duration_ms=0,
            timed_out=False,
            error="Could not start command",
        )
        self.shell_executor.run.side_effect = None
        self.shell_executor.run.return_value = error_result

        response = handle_model_response(
            {
                "type": "tool_call",
                "id": "call_error",
                "name": "run_shell",
                "arguments": {"command": "missing"},
            },
            self.shell_executor,
        )

        self.assertEqual(
            response.as_dict(),
            {
                "type": "tool_result",
                "tool_call_id": "call_error",
                "result": error_result.as_dict(),
            },
        )

    def test_multiple_tool_calls_are_rejected_before_any_execution(self) -> None:
        with self.assertRaisesRegex(ToolCallError, "Exactly one"):
            handle_model_response(
                {
                    "type": "tool_calls",
                    "tool_calls": [
                        {"id": "one", "name": "run_shell", "arguments": {"command": "pwd"}},
                        {"id": "two", "name": "run_shell", "arguments": {"command": "ls"}},
                    ],
                },
                self.shell_executor,
            )

        self.shell_executor.run.assert_not_called()

    def test_malformed_call_inputs_are_rejected_without_execution(self) -> None:
        invalid_responses = (
            {"type": "tool_call", "id": "id", "name": "other", "arguments": {}},
            {"type": "tool_call", "id": "id", "name": "run_shell", "arguments": []},
            {
                "type": "tool_call",
                "id": "id",
                "name": "run_shell",
                "arguments": {"command": ""},
            },
            {
                "type": "tool_call",
                "id": "id",
                "name": "run_shell",
                "arguments": {"command": 42},
            },
            {
                "type": "tool_call",
                "id": "id",
                "name": "run_shell",
                "arguments": {"command": "pwd", "reason": None},
            },
            {
                "type": "tool_call",
                "id": "id",
                "name": "run_shell",
                "arguments": {"command": "pwd", "extra": True},
            },
            {
                "type": "tool_call",
                "id": " ",
                "name": "run_shell",
                "arguments": {"command": "pwd"},
            },
        )

        for response in invalid_responses:
            with self.subTest(response=response), self.assertRaises(ToolCallError):
                handle_model_response(response, self.shell_executor)

        self.shell_executor.run.assert_not_called()

    def test_malformed_or_unknown_response_is_not_recovered_from_text(self) -> None:
        text_response = handle_model_response(
            {"type": "text", "text": "run ls"},
            self.shell_executor,
        )
        self.assertEqual(text_response, TextResponse("run ls"))

        for response in (
            {"type": "tool_call", "id": "id", "name": "run_shell"},
            {"type": "unknown", "text": "run ls"},
        ):
            with self.subTest(response=response), self.assertRaises(ToolCallError):
                handle_model_response(response, self.shell_executor)

        self.shell_executor.run.assert_not_called()

    def test_tool_definition_matches_run_shell_contract(self) -> None:
        definition = run_shell_tool_definition()
        parameters = definition["parameters"]

        self.assertIsInstance(parameters, dict)
        if not isinstance(parameters, dict):
            self.fail("Tool parameters must be an object.")
        self.assertEqual(definition["name"], "run_shell")
        self.assertEqual(parameters.get("required"), ["command"])
        self.assertIs(parameters.get("additionalProperties"), False)


if __name__ == "__main__":
    unittest.main()
