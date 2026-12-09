from __future__ import annotations

import io
import os
import shlex
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from app.shell_executor import ShellExecutor


def python_command(code: str) -> str:
    return f"{shlex.quote(sys.executable)} -c {shlex.quote(code)}"


class ShellExecutorTests(unittest.TestCase):
    def setUp(self) -> None:
        self.cwd = Path.cwd()

    def run_with_input(
        self,
        command: str,
        user_input: str,
        reason: str | None = None,
        *,
        timeout_seconds: float = 120,
    ):
        output = io.StringIO()
        result = ShellExecutor(self.cwd, timeout_seconds).run(
            command,
            reason,
            stdin=io.StringIO(user_input),
            stdout=output,
        )
        return result, output.getvalue()

    def test_empty_command_is_an_input_error_without_prompt_or_execution(self) -> None:
        result, output = self.run_with_input(" \t", "a\n")

        self.assertEqual(result.status, "error")
        self.assertEqual(result.command, "")
        self.assertIsNone(result.exit_code)
        self.assertIn("non-empty", result.error or "")
        self.assertEqual(output, "")

    def test_acceptance_shows_full_command_and_reason_and_captures_output(self) -> None:
        command = python_command("print('out'); print('err', file=__import__('sys').stderr)")
        result, output = self.run_with_input(command, "a\n", "test reason")

        self.assertIn(command, output)
        self.assertIn("test reason", output)
        self.assertEqual(result.status, "completed")
        self.assertEqual(result.command, command)
        self.assertEqual(result.exit_code, 0)
        self.assertEqual(result.stdout, "out\n")
        self.assertEqual(result.stderr, "err\n")
        self.assertFalse(result.timed_out)
        self.assertIsNone(result.error)

    def test_rejection_does_not_execute_command(self) -> None:
        command = "exit 17"
        result, _ = self.run_with_input(command, "o\n")

        self.assertEqual(result.status, "rejected")
        self.assertEqual(result.command, command)
        self.assertIsNone(result.exit_code)
        self.assertEqual(result.stdout, "")

    def test_eof_during_approval_is_rejection(self) -> None:
        result, _ = self.run_with_input("exit 17", "")

        self.assertEqual(result.status, "rejected")
        self.assertIsNone(result.exit_code)

    def test_interrupted_approval_is_rejection(self) -> None:
        class InterruptedInput(io.StringIO):
            def readline(self, size: int = -1) -> str:
                raise KeyboardInterrupt

        result = ShellExecutor(self.cwd).run(
            "exit 17",
            stdin=InterruptedInput(),
            stdout=io.StringIO(),
        )

        self.assertEqual(result.status, "rejected")
        self.assertIsNone(result.exit_code)

    def test_edit_is_shown_again_and_requires_separate_acceptance(self) -> None:
        original = "printf original"
        edited = "printf edited"
        result, output = self.run_with_input(original, f"e\n{edited}\na\n")

        self.assertEqual(output.count("Komenda do zatwierdzenia:"), 2)
        self.assertIn(original, output)
        self.assertIn(edited, output)
        self.assertEqual(result.command, edited)
        self.assertEqual(result.stdout, "edited")

    def test_eof_after_edit_does_not_execute_edited_command(self) -> None:
        result, _ = self.run_with_input("printf original", "e\nprintf edited\n")

        self.assertEqual(result.status, "rejected")
        self.assertEqual(result.command, "printf edited")
        self.assertIsNone(result.exit_code)

    def test_nonzero_exit_code_is_a_completed_execution(self) -> None:
        result, _ = self.run_with_input("printf failure >&2; exit 7", "a\n")

        self.assertEqual(result.status, "completed")
        self.assertEqual(result.exit_code, 7)
        self.assertEqual(result.stderr, "failure")

    def test_timeout_terminates_command_without_retry(self) -> None:
        result, _ = self.run_with_input(
            "sleep 5",
            "a\n",
            timeout_seconds=0.1,
        )

        self.assertEqual(result.status, "completed")
        self.assertTrue(result.timed_out)
        self.assertIsNotNone(result.exit_code)
        self.assertLess(result.duration_ms, 2000)

    def test_process_start_failure_is_reported(self) -> None:
        with patch("app.shell_executor.subprocess.Popen", side_effect=OSError("no shell")):
            result, _ = self.run_with_input("printf ok", "a\n")

        self.assertEqual(result.status, "error")
        self.assertIsNone(result.exit_code)
        self.assertIn("no shell", result.error or "")

    @unittest.skipUnless(os.name == "posix", "uses POSIX shell redirection")
    def test_each_output_stream_is_bounded_and_marked_when_truncated(self) -> None:
        command = python_command(
            "import os; os.write(1, b'o' * 70000); os.write(2, b'e' * 70000)"
        )
        result, _ = self.run_with_input(command, "a\n")

        self.assertLessEqual(len(result.stdout.encode()), 64 * 1024)
        self.assertLessEqual(len(result.stderr.encode()), 64 * 1024)
        self.assertTrue(result.stdout.endswith("[output truncated]"))
        self.assertTrue(result.stderr.endswith("[output truncated]"))

    def test_result_mapping_contains_the_stable_fields(self) -> None:
        result, _ = self.run_with_input("printf ok", "a\n")

        self.assertEqual(
            set(result.as_dict()),
            {
                "status",
                "command",
                "exit_code",
                "stdout",
                "stderr",
                "duration_ms",
                "timed_out",
                "error",
            },
        )


if __name__ == "__main__":
    unittest.main()
