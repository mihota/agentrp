from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from app.prompt_context import (
    ClearCommandResult,
    PreparedPrompt,
    SessionPromptContext,
)
from app.prompt_directives import PromptDirectivesError
from app.session_history import ToolInteraction


class SessionPromptContextTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.project_root = Path(self.temporary_directory.name)
        self.instructions = self.project_root / "app" / "AGENTS.md"
        self.instructions.parent.mkdir()
        self.instructions.write_text("Project rules", encoding="utf-8")
        (self.project_root / "AGENTS.md").write_text(
            "Root rules",
            encoding="utf-8",
        )
        self.skill_directory = self.project_root / "skills" / "example"
        self.skill_directory.mkdir(parents=True)
        (self.skill_directory / "SKILL.md").write_text(
            "Skill rules",
            encoding="utf-8",
        )
        self.session = SessionPromptContext(self.project_root, "System rules")

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def test_project_instructions_are_loaded_from_app_directory(self) -> None:
        prompt = self.session.prepare("task")

        self.assertIsInstance(prompt, PreparedPrompt)
        self.assertEqual(prompt.messages[1]["content"], "Project rules")
        self.assertNotEqual(prompt.messages[1]["content"], "Root rules")

    def test_empty_system_instructions_do_not_add_an_empty_message(self) -> None:
        session = SessionPromptContext(self.project_root, "")

        prompt = session.prepare("task")

        self.assertIsInstance(prompt, PreparedPrompt)
        self.assertEqual(
            [message["content"] for message in prompt.messages],
            ["Project rules", "task"],
        )

    def test_prompt_orders_directives_history_and_current_task(self) -> None:
        first_prompt = self.session.prepare("/skill-example first task")
        self.assertIsInstance(first_prompt, PreparedPrompt)
        self.session.record_response(
            first_prompt,
            "first answer",
            (
                ToolInteraction(
                    call_id="call-1",
                    name="run_shell",
                    arguments={"command": "pwd"},
                    result="/workspace",
                ),
            ),
        )

        second_prompt = self.session.prepare("/skill-example second task")
        self.assertIsInstance(second_prompt, PreparedPrompt)
        messages = second_prompt.messages

        self.assertEqual(
            [message["role"] for message in messages],
            [
                "system",
                "system",
                "system",
                "user",
                "assistant",
                "tool",
                "assistant",
                "user",
            ],
        )
        self.assertEqual(messages[0]["content"], "System rules")
        self.assertEqual(
            messages[1]["content"],
            "AGENTS.md (załadowany wcześniej w tej sesji)",
        )
        self.assertEqual(
            messages[2]["content"],
            "skill:example (załadowany wcześniej w tej sesji)",
        )
        self.assertEqual(messages[3]["content"], "first task")
        self.assertEqual(
            messages[4]["tool_calls"][0]["function"]["arguments"],
            '{"command": "pwd"}',
        )
        self.assertEqual(messages[5]["tool_call_id"], "call-1")
        self.assertEqual(messages[5]["content"], "/workspace")
        self.assertEqual(messages[6]["content"], "first answer")
        self.assertEqual(messages[-1]["content"], "second task")
        self.assertNotIn("Project rules", [message["content"] for message in messages])
        self.assertNotIn("Skill rules", [message["content"] for message in messages])

    def test_clear_is_local_and_reloads_project_and_skill_snapshots(self) -> None:
        prompt = self.session.prepare("/skill-example first task")
        self.assertIsInstance(prompt, PreparedPrompt)
        self.session.record_response(prompt, "first answer")

        result = self.session.prepare("/clear")

        self.assertEqual(result, ClearCommandResult())
        self.assertEqual(self.session.history.iterations, ())

        next_prompt = self.session.prepare("new context")
        self.assertIsInstance(next_prompt, PreparedPrompt)
        self.assertEqual(next_prompt.messages[1]["content"], "Project rules")
        self.assertEqual(next_prompt.messages[-1]["content"], "new context")
        messages = [message["content"] for message in next_prompt.messages]
        self.assertNotIn("first task", messages)
        self.assertNotIn("first answer", messages)

        skill_prompt = self.session.prepare("/skill-example use it again")
        self.assertIsInstance(skill_prompt, PreparedPrompt)
        self.assertEqual(skill_prompt.messages[2]["content"], "Skill rules")

    def test_clear_with_additional_task_text_is_a_normal_request(self) -> None:
        first_prompt = self.session.prepare("first task")
        self.assertIsInstance(first_prompt, PreparedPrompt)
        self.session.record_response(first_prompt, "first answer")

        next_prompt = self.session.prepare("/clear explain this command")

        self.assertIsInstance(next_prompt, PreparedPrompt)
        self.assertEqual(next_prompt.user_message, "/clear explain this command")
        self.assertEqual(next_prompt.messages[-1]["content"], "/clear explain this command")
        self.assertEqual(len(self.session.history.iterations), 1)

    def test_clear_does_not_hide_a_missing_project_instructions_error(self) -> None:
        self.assertEqual(self.session.prepare("/clear"), ClearCommandResult())
        self.instructions.unlink()

        with self.assertRaises(PromptDirectivesError):
            self.session.prepare("must not be sent")

    def test_separate_prompt_contexts_do_not_share_history_or_directive_snapshots(self) -> None:
        first_prompt = self.session.prepare("first session")
        self.assertIsInstance(first_prompt, PreparedPrompt)
        self.session.record_response(first_prompt, "first answer")

        second_session = SessionPromptContext(self.project_root, "System rules")
        second_prompt = second_session.prepare("second session")

        self.assertIsInstance(second_prompt, PreparedPrompt)
        self.assertEqual(second_prompt.messages[1]["content"], "Project rules")
        self.assertEqual(
            [message["content"] for message in second_prompt.messages],
            ["System rules", "Project rules", "second session"],
        )


if __name__ == "__main__":
    unittest.main()
