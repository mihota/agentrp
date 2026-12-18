"""Build model messages from session directives, history, and the current task."""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, TypeAlias

from app.prompt_directives import PromptContext, PromptDirectivesLoader
from app.session_history import SessionHistory, ToolInteraction

PromptMessage: TypeAlias = dict[str, object]


@dataclass(frozen=True)
class PreparedPrompt:
    """A complete, ordered message sequence ready for the model client."""

    messages: tuple[PromptMessage, ...]
    user_message: str


@dataclass(frozen=True)
class ClearCommandResult:
    """Signals that `/clear` was handled locally and must not reach the model."""

    cleared: Literal[True] = True


PromptPreparation: TypeAlias = PreparedPrompt | ClearCommandResult


class PromptContextBuilder:
    """Assemble model messages in the order required by specification 0003."""

    def build(
        self,
        system_instructions: str,
        directives: PromptContext,
        history: SessionHistory,
    ) -> tuple[PromptMessage, ...]:
        """Return system messages, prior iterations, then the current user task."""
        messages: list[PromptMessage] = []
        if system_instructions.strip():
            messages.append({"role": "system", "content": system_instructions})
        messages.extend(
            {"role": "system", "content": element.content}
            for element in directives.elements
        )

        for iteration in history.iterations:
            messages.append({"role": "user", "content": iteration.user_message})
            for interaction in iteration.tool_interactions:
                messages.extend(self._tool_messages(interaction))
            messages.append(
                {"role": "assistant", "content": iteration.assistant_response}
            )

        messages.append({"role": "user", "content": directives.user_message})
        return tuple(messages)

    @staticmethod
    def _tool_messages(interaction: ToolInteraction) -> tuple[PromptMessage, ...]:
        arguments = json.dumps(
            dict(interaction.arguments),
            ensure_ascii=False,
            sort_keys=True,
        )
        return (
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": interaction.call_id,
                        "type": "function",
                        "function": {
                            "name": interaction.name,
                            "arguments": arguments,
                        },
                    }
                ],
            },
            {
                "role": "tool",
                "tool_call_id": interaction.call_id,
                "content": interaction.result,
            },
        )


class SessionPromptContext:
    """Coordinate directives, history, prompt building, and `/clear` per session."""

    def __init__(self, project_root: Path, system_instructions: str) -> None:
        self._project_root = project_root
        self._system_instructions = system_instructions
        self._history = SessionHistory()
        self._directives = PromptDirectivesLoader(project_root)
        self._builder = PromptContextBuilder()

    @property
    def history(self) -> SessionHistory:
        """Expose this session's history for inspection and focused testing."""
        return self._history

    def prepare(self, user_message: str) -> PromptPreparation:
        """Build a model prompt or handle a standalone `/clear` command locally."""
        if self._is_clear_command(user_message):
            self.clear()
            return ClearCommandResult()

        directives = self._directives.load(user_message)
        messages = self._builder.build(
            self._system_instructions,
            directives,
            self._history,
        )
        return PreparedPrompt(messages=messages, user_message=directives.user_message)

    def record_response(
        self,
        prompt: PreparedPrompt,
        assistant_response: str,
        tool_interactions: Sequence[ToolInteraction] = (),
    ) -> None:
        """Record a successfully completed prompt as one history iteration."""
        self._history.add_iteration(
            prompt.user_message,
            assistant_response,
            tool_interactions,
        )

    def clear(self) -> None:
        """Reset this session's history and all cached directive snapshots."""
        self._history.clear()
        self._directives = PromptDirectivesLoader(self._project_root)

    @staticmethod
    def _is_clear_command(user_message: str) -> bool:
        command = "/clear"
        return user_message.startswith(command) and not user_message[
            len(command) :
        ].strip()
