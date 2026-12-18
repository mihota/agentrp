from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from app.cli import AgentCLI
from app.model_client import ModelRequestTimeout
from app.model_provider import ModelParameters, ModelProviderConfig
from app.prompt_context import PreparedPrompt
from app.shell_executor import ShellExecutor, ShellResult
from app.tool_calling import TextResponse


class SequenceModelClient:
    def __init__(self, responses: list[object]) -> None:
        self.responses = list(responses)
        self.calls: list[tuple[list[object], list[object] | None]] = []

    def complete(
        self,
        messages: object,
        tools: object = None,
    ) -> object:
        self.calls.append((list(messages), list(tools) if tools else None))
        response = self.responses.pop(0)
        if isinstance(response, BaseException):
            raise response
        return response


class AgentCLITests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.project_root = Path(self.temporary_directory.name)
        instructions = self.project_root / "app" / "AGENTS.md"
        instructions.parent.mkdir()
        instructions.write_text(
            "Project rules",
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def test_default_config_path_is_outside_the_app_directory(self) -> None:
        cli = AgentCLI(project_root=self.project_root)

        self.assertEqual(cli.config_path, self.project_root / "config.yml")

    def test_text_response_is_printed_and_recorded_in_session(self) -> None:
        client = SequenceModelClient([TextResponse("Hello")])
        stdin = io.StringIO("hello\n")
        stdout = io.StringIO()
        cli = AgentCLI(
            project_root=self.project_root,
            stdin=stdin,
            stdout=stdout,
            stderr=io.StringIO(),
            model_client=client,
        )

        self.assertEqual(cli.run(), 0)
        self.assertIn("\n>> ", stdout.getvalue())
        self.assertIn("\nHello\n", stdout.getvalue())
        self.assertEqual(len(cli.session.history.iterations), 1)

    def test_invalid_utf8_input_reports_error_and_reprompts(self) -> None:
        client = SequenceModelClient([TextResponse("Hello")])
        stdin = io.TextIOWrapper(
            io.BytesIO(b"bad:\xc5\nhello\n"),
            encoding="utf-8",
        )
        stdout = io.StringIO()
        stderr = io.StringIO()
        cli = AgentCLI(
            project_root=self.project_root,
            stdin=stdin,
            stdout=stdout,
            stderr=stderr,
            model_client=client,
        )

        self.assertEqual(cli.run(), 0)
        self.assertIn("nie jest poprawnym UTF-8", stderr.getvalue())
        self.assertIn("Wpisz prompt ponownie", stderr.getvalue())
        self.assertIn("Hello\n", stdout.getvalue())
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(len(cli.session.history.iterations), 1)

    def test_model_info_and_prompt_are_printed_at_start_of_session(self) -> None:
        client = SequenceModelClient([TextResponse("Hello")])
        stdout = io.StringIO()
        cli = AgentCLI(
            project_root=self.project_root,
            stdin=io.StringIO("hello\n"),
            stdout=stdout,
            stderr=io.StringIO(),
            model_client=client,
        )
        cli.model_config = ModelProviderConfig(
            provider="openai-compatible",
            model="test-model",
            active=True,
            api_key_env=None,
            endpoint=None,
            parameters=ModelParameters(),
        )

        self.assertEqual(cli.run(), 0)
        output = stdout.getvalue()
        self.assertIn("Dostawca modelu: openai-compatible", output)
        self.assertIn("Model: test-model", output)
        self.assertIn("\n>> ", output)
        self.assertIn("\nHello\n", output)

    def test_clear_is_handled_locally_without_model_request(self) -> None:
        client = SequenceModelClient([])
        stdout = io.StringIO()
        cli = AgentCLI(
            project_root=self.project_root,
            stdin=io.StringIO("/clear\n"),
            stdout=stdout,
            stderr=io.StringIO(),
            model_client=client,
        )

        self.assertEqual(cli.run(), 0)
        self.assertEqual(client.calls, [])
        self.assertIn("wyczyszczona", stdout.getvalue())

    def test_rejected_tool_call_is_not_sent_back_to_model(self) -> None:
        client = SequenceModelClient(
            [
                {
                    "type": "tool_call",
                    "id": "call-1",
                    "name": "run_shell",
                    "arguments": {"command": "pwd"},
                }
            ]
        )
        rejected = ShellResult(
            status="rejected",
            command="pwd",
            exit_code=None,
            stdout="",
            stderr="",
            duration_ms=0,
            timed_out=False,
            error=None,
        )
        shell = Mock(spec=ShellExecutor)
        shell.run.return_value = rejected
        stdout = io.StringIO()
        cli = AgentCLI(
            project_root=self.project_root,
            stdin=io.StringIO("show cwd\n"),
            stdout=stdout,
            stderr=io.StringIO(),
            model_client=client,
            shell_executor=shell,
        )

        self.assertEqual(cli.run(), 0)
        shell.run.assert_called_once_with("pwd", None)
        self.assertEqual(len(client.calls), 1)
        self.assertIn("odrzucone", stdout.getvalue())
        self.assertEqual(len(cli.session.history.iterations), 1)

    def test_approved_tool_result_is_sent_back_with_tool_call_id(self) -> None:
        (self.project_root / "app" / "AGENTS.md").write_text(
            "Project rules. Use run_shell only for explicitly structured tool "
            "calls, never for text containing shell commands. Prefer short, "
            "bounded commands.",
            encoding="utf-8",
        )
        client = SequenceModelClient(
            [
                {
                    "type": "tool_call",
                    "id": "call-2",
                    "name": "run_shell",
                    "arguments": {
                        "command": "pwd",
                        "reason": "Show current directory",
                    },
                },
                TextResponse("Done"),
            ]
        )
        completed = ShellResult(
            status="completed",
            command="pwd",
            exit_code=0,
            stdout="/workspace",
            stderr="",
            duration_ms=2,
            timed_out=False,
            error=None,
        )
        shell = Mock(spec=ShellExecutor)
        shell.run.return_value = completed
        stdout = io.StringIO()
        cli = AgentCLI(
            project_root=self.project_root,
            stdin=io.StringIO("show cwd\n"),
            stdout=stdout,
            stderr=io.StringIO(),
            model_client=client,
            shell_executor=shell,
        )

        self.assertEqual(cli.run(), 0)
        self.assertEqual(len(client.calls), 2)
        system_message = client.calls[0][0][0]
        self.assertIn("explicitly structured tool calls", system_message["content"])
        self.assertIn("bounded commands", system_message["content"])
        followup_messages = client.calls[1][0]
        tool_message = next(
            message
            for message in followup_messages
            if isinstance(message, dict) and message.get("role") == "tool"
        )
        self.assertEqual(tool_message["tool_call_id"], "call-2")
        self.assertIn("/workspace", tool_message["content"])
        self.assertIn("Done\n", stdout.getvalue())

    def test_timeout_retry_after_tool_does_not_repeat_command(self) -> None:
        client = SequenceModelClient(
            [
                {
                    "type": "tool_call",
                    "id": "call-timeout",
                    "name": "run_shell",
                    "arguments": {"command": "pwd"},
                },
                ModelRequestTimeout(3),
                TextResponse("Done"),
            ]
        )
        shell = Mock(spec=ShellExecutor)
        shell.run.return_value = ShellResult(
            status="completed",
            command="pwd",
            exit_code=0,
            stdout="/workspace",
            stderr="",
            duration_ms=2,
            timed_out=False,
            error=None,
        )
        stdout = io.StringIO()
        stderr = io.StringIO()
        cli = AgentCLI(
            project_root=self.project_root,
            stdin=io.StringIO("show cwd\nt\n"),
            stdout=stdout,
            stderr=stderr,
            model_client=client,
            shell_executor=shell,
        )

        self.assertEqual(cli.run(), 0)
        shell.run.assert_called_once_with("pwd", None)
        self.assertEqual(len(client.calls), 3)
        self.assertEqual(client.calls[1][0], client.calls[2][0])
        self.assertIn("Ponowić ostatnie żądanie modelu?", stdout.getvalue())
        self.assertIn("etap: żądanie modelu", stderr.getvalue())
        self.assertEqual(len(cli.session.history.iterations), 1)

    def test_declined_timeout_retry_leaves_iteration_unrecorded(self) -> None:
        client = SequenceModelClient([ModelRequestTimeout(5)])
        stdout = io.StringIO()
        cli = AgentCLI(
            project_root=self.project_root,
            stdin=io.StringIO("hello\nn\n"),
            stdout=stdout,
            stderr=io.StringIO(),
            model_client=client,
        )

        self.assertEqual(cli.run(), 0)
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(len(cli.session.history.iterations), 0)

    def test_timeout_before_first_response_retries_same_request(self) -> None:
        client = SequenceModelClient(
            [ModelRequestTimeout(4), TextResponse("Recovered")]
        )
        cli = AgentCLI(
            project_root=self.project_root,
            stdin=io.StringIO("hello\nt\n"),
            stdout=io.StringIO(),
            stderr=io.StringIO(),
            model_client=client,
        )

        self.assertEqual(cli.run(), 0)
        self.assertEqual(len(client.calls), 2)
        self.assertEqual(client.calls[0][0], client.calls[1][0])
        self.assertEqual(len(cli.session.history.iterations), 1)

    def test_declined_retry_preserves_prior_completed_iteration(self) -> None:
        client = SequenceModelClient(
            [TextResponse("First"), ModelRequestTimeout(2)]
        )
        cli = AgentCLI(
            project_root=self.project_root,
            stdin=io.StringIO("first\nsecond\nn\n"),
            stdout=io.StringIO(),
            stderr=io.StringIO(),
            model_client=client,
        )

        self.assertEqual(cli.run(), 0)
        self.assertEqual(len(cli.session.history.iterations), 1)
        self.assertEqual(len(client.calls), 2)

    def test_missing_project_instructions_prevents_model_request(self) -> None:
        (self.project_root / "app" / "AGENTS.md").unlink()
        client = SequenceModelClient([])
        cli = AgentCLI(
            project_root=self.project_root,
            stdin=io.StringIO("hello\n"),
            stdout=io.StringIO(),
            stderr=io.StringIO(),
            model_client=client,
        )

        self.assertEqual(cli.run(), 0)
        self.assertEqual(client.calls, [])


if __name__ == "__main__":
    unittest.main()
