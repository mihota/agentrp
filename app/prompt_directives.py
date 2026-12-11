"""Load project instructions and explicitly selected skills for a prompt."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

_SKILL_PREFIX = "/skill-"
_SKILL_COMMAND = re.compile(r"^(\S+)(?:\s+(.*))?$", re.DOTALL)


class PromptDirectivesError(RuntimeError):
    """Raised when required project or skill instructions cannot be loaded."""


@dataclass(frozen=True)
class PromptContextElement:
    """One full instruction snapshot or a reference to a prior snapshot."""

    identifier: str
    content: str
    is_reference: bool


@dataclass(frozen=True)
class PromptContext:
    """Instructions to include and the user task after removing a skill command."""

    elements: tuple[PromptContextElement, ...]
    user_message: str


class PromptDirectivesLoader:
    """Load directives for one session; use a separate loader per session."""

    def __init__(self, project_root: Path) -> None:
        self._project_root = project_root
        self._project_instructions: str | None = None
        self._loaded_skills: dict[str, str] = {}

    def load(self, user_message: str) -> PromptContext:
        """Return the project directive and any explicitly requested skill.

        Full file contents are returned only the first time they are loaded by
        this instance. Later uses return stable references to those snapshots.
        """
        skill_name, task = self._parse_skill_command(user_message)

        project_instructions = self._project_instructions
        if project_instructions is None:
            project_instructions = self._read_file(
                self._project_root / "app" / "AGENTS.md",
                "project instructions",
            )

        elements = [
            PromptContextElement(
                identifier="AGENTS.md",
                content=(
                    project_instructions
                    if self._project_instructions is None
                    else "AGENTS.md (załadowany wcześniej w tej sesji)"
                ),
                is_reference=self._project_instructions is not None,
            )
        ]

        skill_contents: str | None = None
        if skill_name is not None:
            skill_contents = self._loaded_skills.get(skill_name)
            if skill_contents is None:
                skill_directory = self._project_root / "skills" / skill_name
                if not skill_directory.is_dir():
                    raise PromptDirectivesError(
                        f"Skill {skill_name!r} does not exist in "
                        f"{self._project_root / 'skills'}."
                    )
                skill_contents = self._read_file(
                    skill_directory / "SKILL.md",
                    f"instructions for skill {skill_name!r}",
                )
                elements.append(
                    PromptContextElement(
                        identifier=f"skill:{skill_name}",
                        content=skill_contents,
                        is_reference=False,
                    )
                )
            else:
                elements.append(
                    PromptContextElement(
                        identifier=f"skill:{skill_name}",
                        content=(
                            f"skill:{skill_name} "
                            "(załadowany wcześniej w tej sesji)"
                        ),
                        is_reference=True,
                    )
                )

        # Commit snapshots only after every required file has been read.
        if self._project_instructions is None:
            self._project_instructions = project_instructions
        if skill_name is not None and skill_contents is not None:
            self._loaded_skills.setdefault(skill_name, skill_contents)

        return PromptContext(elements=tuple(elements), user_message=task)

    @staticmethod
    def _parse_skill_command(user_message: str) -> tuple[str | None, str]:
        if not user_message.startswith(_SKILL_PREFIX):
            return None, user_message

        match = _SKILL_COMMAND.match(user_message)
        if match is None:
            raise PromptDirectivesError("Malformed skill command.")

        command, task = match.groups()
        skill_name = command[len(_SKILL_PREFIX) :]
        if (
            not skill_name
            or skill_name in {".", ".."}
            or "/" in skill_name
            or "\\" in skill_name
            or "\x00" in skill_name
        ):
            raise PromptDirectivesError(
                "Skill command must contain a single folder name, not a path."
            )

        return skill_name, task or ""

    @staticmethod
    def _read_file(path: Path, description: str) -> str:
        try:
            return path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as error:
            raise PromptDirectivesError(
                f"Could not read {description} at {path}: {error}"
            ) from error
