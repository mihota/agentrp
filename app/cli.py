"""Thin interactive entry point for the agent CLI."""

from __future__ import annotations

import json
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import IO, Protocol

from app.model_provider import (
    ModelConfigurationError,
    ModelProviderConfig,
    load_model_config,
)
from app.model_client import (
    ModelRequestError,
    ModelRequestTimeout,
    create_model_client,
)
from app.prompt_context import (
    ClearCommandResult,
    PreparedPrompt,
    SessionPromptContext,
)
from app.prompt_directives import PromptDirectivesError
from app.session_history import ToolInteraction
from app.shell_executor import ShellExecutor
from app.tool_calling import (
    TextResponse,
    ToolCallError,
    ToolResult,
    handle_model_response,
    run_shell_tool_definition,
)


class ModelClient(Protocol):
    """Small interface implemented by provider adapters."""

    def complete(
        self,
        messages: Sequence[Mapping[str, object]],
        tools: Sequence[Mapping[str, object]] | None = None,
    ) -> object:
        """Return a text response or normalized tool call."""


class AgentCLI:
    """Coordinate configuration, one session, model calls, and HITL tools."""

    def __init__(
        self,
        *,
        project_root: str | Path | None = None,
        config_path: str | Path | None = None,
        system_instructions: str = "",
        stdin: IO[str] | None = None,
        stdout: IO[str] | None = None,
        stderr: IO[str] | None = None,
        model_client: ModelClient | None = None,
        shell_executor: ShellExecutor | None = None,
    ) -> None:
        self.project_root = (
            Path(project_root)
            if project_root is not None
            else Path(__file__).resolve().parents[1]
        )
        self.config_path = (
            Path(config_path)
            if config_path is not None
            else self.project_root / "config.yml"
        )
        self.stdin = stdin if stdin is not None else sys.stdin
        self.stdout = stdout if stdout is not None else sys.stdout
        self.stderr = stderr if stderr is not None else sys.stderr
        self.model_client = model_client
        self.shell_executor = (
            shell_executor if shell_executor is not None
            else ShellExecutor(cwd=self.project_root)
        )
        self.model_config: ModelProviderConfig | None = None
        if self.model_client is not None:
            config = getattr(self.model_client, "config", None)
            if isinstance(config, ModelProviderConfig):
                self.model_config = config
        self.session = SessionPromptContext(
            self.project_root,
            system_instructions,
        )

    def run(self) -> int:
        """Run the interactive loop and return a process-style exit code."""
        if self.model_client is None:
            try:
                config = load_model_config(self.config_path)
                self.model_config = config
                self.model_client = create_model_client(config)
            except (ModelConfigurationError, ModelRequestError) as error:
                self._print_error(str(error))
                return 1

        self._print_model_info()

        while True:
            self.stdout.write("\n>> ")
            self.stdout.flush()
            try:
                binary_stdin = getattr(self.stdin, "buffer", None)
                raw_line = (
                    binary_stdin.readline()
                    if binary_stdin is not None
                    else self.stdin.readline()
                )
                line = (
                    raw_line.decode("utf-8")
                    if isinstance(raw_line, bytes)
                    else raw_line
                )
            except (EOFError, KeyboardInterrupt):
                return 0
            except UnicodeDecodeError:
                self._print_error(
                    "Wejście nie jest poprawnym UTF-8. Wpisz prompt ponownie."
                )
                continue
            if line == "":
                return 0

            user_message = line.rstrip("\r\n")
            if not user_message:
                continue

            self.stdout.write("\n")
            self.stdout.flush()

            try:
                prompt = self.session.prepare(user_message)
            except PromptDirectivesError as error:
                self._print_error(str(error))
                continue

            if isinstance(prompt, ClearCommandResult):
                self.stdout.write("Sesja wyczyszczona.\n")
                self.stdout.flush()
                continue

            if not isinstance(prompt, PreparedPrompt):
                self._print_error("Could not prepare the model prompt.")
                continue

            self._process_iteration(prompt)

        return 0

    def _process_iteration(self, prompt: PreparedPrompt) -> None:
        interactions: list[ToolInteraction] = []
        messages = list(prompt.messages)

        while True:
            try:
                response = self.model_client.complete(
                    messages,
                    tools=[run_shell_tool_definition()],
                )
            except ModelRequestTimeout as error:
                self._print_error(
                    "Timeout podczas żądania modelu "
                    f"(etap: żądanie modelu, limit: {error.timeout_seconds:g} s)."
                )
                if self._confirm_timeout_retry():
                    continue
                return
            except (ModelRequestError, ModelConfigurationError, OSError) as error:
                self._print_error(str(error))
                return

            try:
                handled = handle_model_response(response, self.shell_executor)
            except ToolCallError as error:
                self._print_error(str(error))
                return

            if isinstance(handled, TextResponse):
                self.stdout.write(handled.text)
                if not handled.text.endswith("\n"):
                    self.stdout.write("\n")
                self.stdout.flush()
                self.session.record_response(
                    prompt,
                    handled.text,
                    tuple(interactions),
                )
                return

            tool_result = handled
            shell_result = tool_result.result
            result_json = json.dumps(
                shell_result.as_dict(),
                ensure_ascii=False,
                sort_keys=True,
            )
            interactions.append(
                ToolInteraction(
                    call_id=tool_result.tool_call_id,
                    name="run_shell",
                    arguments=self._tool_arguments(response),
                    result=result_json,
                )
            )

            if shell_result.status == "rejected":
                self.stdout.write("Wywołanie narzędzia zostało odrzucone.\n")
                self.stdout.flush()
                self.session.record_response(
                    prompt,
                    "Tool call rejected.",
                    tuple(interactions),
                )
                return

            self._append_tool_messages(messages, response, tool_result, result_json)

    @staticmethod
    def _tool_arguments(response: object) -> Mapping[str, object]:
        if isinstance(response, Mapping):
            arguments = response.get("arguments")
            if isinstance(arguments, Mapping):
                return dict(arguments)
        return {}

    @staticmethod
    def _append_tool_messages(
        messages: list[Mapping[str, object]],
        response: object,
        tool_result: ToolResult,
        result_json: str,
    ) -> None:
        call_arguments: Mapping[str, object] = {}
        call_id = tool_result.tool_call_id
        if isinstance(response, Mapping):
            call_arguments = response.get("arguments")
            if not isinstance(call_arguments, Mapping):
                call_arguments = {}

        messages.append(
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": call_id,
                        "type": "function",
                        "function": {
                            "name": "run_shell",
                            "arguments": json.dumps(
                                dict(call_arguments),
                                ensure_ascii=False,
                                sort_keys=True,
                            ),
                        },
                    }
                ],
            }
        )
        messages.append(
            {
                "role": "tool",
                "tool_call_id": call_id,
                "content": result_json,
            }
        )

    def _print_error(self, message: str) -> None:
        self.stderr.write(f"Błąd: {message}\n")
        self.stderr.flush()

    def _confirm_timeout_retry(self) -> bool:
        self.stdout.write("Ponowić ostatnie żądanie modelu? [t/N] ")
        self.stdout.flush()
        try:
            answer = self.stdin.readline()
        except (EOFError, KeyboardInterrupt):
            return False
        if isinstance(answer, bytes):
            try:
                answer = answer.decode("utf-8")
            except UnicodeDecodeError:
                return False
        return answer.strip().lower() in {"t", "tak"}

    def _print_model_info(self) -> None:
        if self.model_config is None:
            return
        self.stdout.write(
            f"Dostawca modelu: {self.model_config.provider}\n"
            f"Model: {self.model_config.model}\n"
        )
        self.stdout.flush()


def run_cli(
    argv: Sequence[str] | None = None,
    *,
    stdin: IO[str] | None = None,
    stdout: IO[str] | None = None,
    stderr: IO[str] | None = None,
) -> int:
    """Create and run the CLI, ignoring arguments for the thin MVP."""
    del argv
    cli = AgentCLI(stdin=stdin, stdout=stdout, stderr=stderr)
    return cli.run()


def main() -> int:
    """Console entry point."""
    return run_cli()


if __name__ == "__main__":
    raise SystemExit(main())
