from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.prompt_directives import (
    PromptContext,
    PromptContextElement,
    PromptDirectivesError,
    PromptDirectivesLoader,
)


class PromptDirectivesLoaderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.project_root = Path(self.temporary_directory.name)
        self.instructions = self.project_root / "app" / "AGENTS.md"
        self.instructions.parent.mkdir()
        self.instructions.write_text("Project rules", encoding="utf-8")
        self.skill_directory = self.project_root / "skills" / "example"
        self.skill_directory.mkdir(parents=True)
        self.skill_file = self.skill_directory / "SKILL.md"
        self.skill_file.write_text("Skill rules", encoding="utf-8")
        self.loader = PromptDirectivesLoader(self.project_root)

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def test_regular_request_loads_project_instructions_without_a_skill(self) -> None:
        result = self.loader.load("Keep this task unchanged. ")

        self.assertEqual(
            result,
            PromptContext(
                elements=(
                    self._element("AGENTS.md", "Project rules", False),
                ),
                user_message="Keep this task unchanged. ",
            ),
        )

    def test_first_skill_command_loads_skill_and_removes_only_command(self) -> None:
        result = self.loader.load("/skill-example summarize this")

        self.assertEqual(result.user_message, "summarize this")
        self.assertEqual(
            [(item.identifier, item.content, item.is_reference) for item in result.elements],
            [
                ("AGENTS.md", "Project rules", False),
                ("skill:example", "Skill rules", False),
            ],
        )

    def test_repeated_directives_are_references_to_the_original_snapshots(self) -> None:
        self.loader.load("/skill-example first task")
        self.instructions.write_text("Changed project rules", encoding="utf-8")
        self.skill_file.write_text("Changed skill rules", encoding="utf-8")

        result = self.loader.load("/skill-example next task")

        self.assertEqual(result.user_message, "next task")
        self.assertEqual(
            [(item.identifier, item.content, item.is_reference) for item in result.elements],
            [
                (
                    "AGENTS.md",
                    "AGENTS.md (załadowany wcześniej w tej sesji)",
                    True,
                ),
                (
                    "skill:example",
                    "skill:example (załadowany wcześniej w tej sesji)",
                    True,
                ),
            ],
        )

    def test_skill_mention_not_at_the_start_does_not_load_a_skill(self) -> None:
        result = self.loader.load("Please explain /skill-example as text.")

        self.assertEqual(result.user_message, "Please explain /skill-example as text.")
        self.assertEqual([item.identifier for item in result.elements], ["AGENTS.md"])

    def test_invalid_path_command_does_not_consume_first_project_snapshot(self) -> None:
        with self.assertRaisesRegex(PromptDirectivesError, "folder name"):
            self.loader.load("/skill-../example task")

        result = self.loader.load("Valid next request")
        self.assertEqual(result.elements[0].content, "Project rules")
        self.assertFalse(result.elements[0].is_reference)

    def test_missing_skill_and_missing_skill_file_are_errors(self) -> None:
        with self.assertRaisesRegex(PromptDirectivesError, "does not exist"):
            self.loader.load("/skill-missing task")

        self.skill_file.unlink()
        with self.assertRaisesRegex(PromptDirectivesError, "Could not read"):
            self.loader.load("/skill-example task")

        result = self.loader.load("Next request")
        self.assertEqual(result.elements[0].content, "Project rules")
        self.assertFalse(result.elements[0].is_reference)

    def test_missing_or_unreadable_project_instructions_are_errors(self) -> None:
        self.instructions.unlink()
        with self.assertRaisesRegex(PromptDirectivesError, "Could not read"):
            self.loader.load("task")

        self.instructions.write_text("Project rules", encoding="utf-8")
        with patch.object(Path, "read_text", side_effect=PermissionError("denied")):
            with self.assertRaisesRegex(PromptDirectivesError, "denied"):
                self.loader.load("task")

    def test_skill_names_are_case_sensitive(self) -> None:
        with self.assertRaisesRegex(PromptDirectivesError, "does not exist"):
            self.loader.load("/skill-Example task")

    def test_each_loader_has_independent_session_snapshots(self) -> None:
        self.loader.load("first session")
        second_session = PromptDirectivesLoader(self.project_root)

        result = second_session.load("second session")

        self.assertEqual(result.elements[0].content, "Project rules")
        self.assertFalse(result.elements[0].is_reference)

    @staticmethod
    def _element(
        identifier: str,
        content: str,
        is_reference: bool,
    ) -> PromptContextElement:
        return PromptContextElement(identifier, content, is_reference)


if __name__ == "__main__":
    unittest.main()
