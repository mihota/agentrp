from __future__ import annotations

import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from app.cli import AgentCLI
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
        return self.responses.pop(0)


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
        self.assertEqual(stdout.getvalue(), "Hello\n")
        self.assertEqual(len(cli.session.history.iterations), 1)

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
        followup_messages = client.calls[1][0]
        tool_message = next(
            message
            for message in followup_messages
            if isinstance(message, dict) and message.get("role") == "tool"
        )
        self.assertEqual(tool_message["tool_call_id"], "call-2")
        self.assertIn("/workspace", tool_message["content"])
        self.assertEqual(stdout.getvalue(), "Done\n")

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
