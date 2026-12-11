"""In-memory conversation history for one agent session."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class ToolInteraction:
    """A tool call and its result, kept within the iteration that produced it."""

    call_id: str
    name: str
    arguments: Mapping[str, object]
    result: str


@dataclass(frozen=True)
class SessionIteration:
    """One user request, its tool interactions, and its final model response."""

    user_message: str
    assistant_response: str
    tool_interactions: tuple[ToolInteraction, ...] = ()


class SessionHistory:
    """Store completed iterations in memory; create one instance per session."""

    def __init__(self) -> None:
        self._iterations: list[SessionIteration] = []

    @property
    def iterations(self) -> tuple[SessionIteration, ...]:
        """Return the completed iterations in insertion order."""
        return tuple(self._iterations)

    def add_iteration(
        self,
        user_message: str,
        assistant_response: str,
        tool_interactions: Sequence[ToolInteraction] = (),
    ) -> None:
        """Append one completed iteration without storing prompt directives."""
        self._iterations.append(
            SessionIteration(
                user_message=user_message,
                assistant_response=assistant_response,
                tool_interactions=tuple(tool_interactions),
            )
        )

    def clear(self) -> None:
        """Remove every completed iteration from this session."""
        self._iterations.clear()
