"""Human-approved shell command execution."""

from __future__ import annotations

import math
import os
import signal
import subprocess
import sys
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import IO, Literal


_DEFAULT_TIMEOUT_SECONDS = 120.0
_MAX_OUTPUT_BYTES = 64 * 1024
_TRUNCATION_MARKER = b"\n[output truncated]"


@dataclass(frozen=True)
class ShellResult:
    status: Literal["completed", "rejected", "error"]
    command: str
    exit_code: int | None
    stdout: str
    stderr: str
    duration_ms: int
    timed_out: bool
    error: str | None

    def as_dict(self) -> dict[str, object]:
        """Return the stable result fields in a JSON-serializable mapping."""
        return asdict(self)


class _BoundedCapture:
    def __init__(self, stream_name: str) -> None:
        self.stream_name = stream_name
        self.data = bytearray()
        self.truncated = False
        self.error: str | None = None
        self.done = threading.Event()

    def read_from(self, stream: IO[bytes]) -> None:
        try:
            while chunk := stream.read(8192):
                remaining = _MAX_OUTPUT_BYTES - len(self.data)
                self.data.extend(chunk[:remaining])
                if len(chunk) > remaining:
                    self.truncated = True
        except OSError as exc:
            self.error = str(exc)
        finally:
            self.done.set()

    def text(self) -> str:
        data = bytes(self.data)
        if self.truncated:
            content_limit = _MAX_OUTPUT_BYTES - len(_TRUNCATION_MARKER)
            data = data[:content_limit] + _TRUNCATION_MARKER
        return data.decode("utf-8", errors="replace")


class ShellExecutor:
    """Request user approval before executing one shell command."""

    def __init__(
        self,
        cwd: str | Path | None = None,
        timeout_seconds: float = _DEFAULT_TIMEOUT_SECONDS,
    ) -> None:
        if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be a positive finite number")
        self.cwd = Path(cwd) if cwd is not None else Path.cwd()
        self.timeout_seconds = timeout_seconds

    def run(
        self,
        command: str,
        reason: str | None = None,
        *,
        stdin: IO[str] | None = None,
        stdout: IO[str] | None = None,
    ) -> ShellResult:
        if not isinstance(command, str) or not command.strip():
            return self._error_result("", "Command must be a non-empty string.")
        if reason is not None and not isinstance(reason, str):
            return self._error_result("", "Reason must be a string when provided.")

        input_stream = stdin if stdin is not None else sys.stdin
        output_stream = stdout if stdout is not None else sys.stdout

        while True:
            try:
                self._show_command(command, reason, output_stream)
                output_stream.write("[a]kceptuj / [o]drzuć / [e]dytuj: ")
                output_stream.flush()
                choice = self._read_line(input_stream)
            except (EOFError, KeyboardInterrupt):
                return self._rejected(command)
            except OSError as exc:
                return self._error_result(command, f"Approval prompt failed: {exc}")

            if choice is None:
                return self._rejected(command)

            choice = choice.strip().lower()
            if choice in {"a", "akceptuj"}:
                break
            if choice in {"o", "odrzuc", "odrzuć"}:
                return self._rejected(command)
            if choice in {"e", "edytuj"}:
                try:
                    output_stream.write("Nowa komenda: ")
                    output_stream.flush()
                    edited_command = self._read_line(input_stream)
                except (EOFError, KeyboardInterrupt):
                    return self._rejected(command)
                except OSError as exc:
                    return self._error_result(command, f"Command editing failed: {exc}")
                if edited_command is None:
                    return self._rejected(command)
                command = edited_command
                if not command.strip():
                    return self._error_result("", "Command must be a non-empty string.")

        return self._execute(command)

    @staticmethod
    def _show_command(command: str, reason: str | None, output: IO[str]) -> None:
        output.write("Komenda do zatwierdzenia:\n")
        output.write(command)
        output.write("\n")
        if reason is not None:
            output.write(f"Uzasadnienie: {reason}\n")

    @staticmethod
    def _read_line(input_stream: IO[str]) -> str | None:
        line = input_stream.readline()
        if line == "":
            return None
        if line.endswith("\n"):
            line = line[:-1]
        if line.endswith("\r"):
            line = line[:-1]
        return line

    def _execute(self, command: str) -> ShellResult:
        started = time.monotonic()
        try:
            process = subprocess.Popen(
                command,
                shell=True,
                cwd=self.cwd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                start_new_session=(os.name == "posix"),
            )
        except (OSError, ValueError) as exc:
            return ShellResult(
                status="error",
                command=command,
                exit_code=None,
                stdout="",
                stderr="",
                duration_ms=int((time.monotonic() - started) * 1000),
                timed_out=False,
                error=f"Could not start command: {exc}",
            )

        stdout_capture = _BoundedCapture("stdout")
        stderr_capture = _BoundedCapture("stderr")
        assert process.stdout is not None
        assert process.stderr is not None
        readers = (
            threading.Thread(
                target=stdout_capture.read_from,
                args=(process.stdout,),
                daemon=True,
            ),
            threading.Thread(
                target=stderr_capture.read_from,
                args=(process.stderr,),
                daemon=True,
            ),
        )
        for reader in readers:
            reader.start()

        deadline = started + self.timeout_seconds
        timed_out = False
        while (
            process.poll() is None
            or not stdout_capture.done.is_set()
            or not stderr_capture.done.is_set()
        ):
            if stdout_capture.error is not None or stderr_capture.error is not None:
                self._terminate(process)
                break

            remaining = deadline - time.monotonic()
            if remaining <= 0:
                timed_out = True
                self._terminate(process)
                break

            if process.poll() is None:
                try:
                    process.wait(timeout=min(remaining, 0.05))
                except subprocess.TimeoutExpired:
                    pass
            else:
                time.sleep(min(remaining, 0.01))

        for reader in readers:
            reader.join()
        process.stdout.close()
        process.stderr.close()

        read_errors = [
            f"{capture.stream_name}: {capture.error}"
            for capture in (stdout_capture, stderr_capture)
            if capture.error is not None
        ]
        return_code = process.poll()
        error = f"Could not read process output ({'; '.join(read_errors)})." if read_errors else None
        return ShellResult(
            status="error" if error is not None else "completed",
            command=command,
            exit_code=return_code,
            stdout=stdout_capture.text(),
            stderr=stderr_capture.text(),
            duration_ms=int((time.monotonic() - started) * 1000),
            timed_out=timed_out,
            error=error,
        )

    @staticmethod
    def _terminate(process: subprocess.Popen[bytes]) -> None:
        try:
            if os.name == "posix":
                os.killpg(process.pid, signal.SIGKILL)
            else:
                process.kill()
        except ProcessLookupError:
            pass
        except OSError:
            process.kill()
        process.wait()

    @staticmethod
    def _rejected(command: str) -> ShellResult:
        return ShellResult(
            status="rejected",
            command=command,
            exit_code=None,
            stdout="",
            stderr="",
            duration_ms=0,
            timed_out=False,
            error=None,
        )

    @staticmethod
    def _error_result(command: str, message: str) -> ShellResult:
        return ShellResult(
            status="error",
            command=command,
            exit_code=None,
            stdout="",
            stderr="",
            duration_ms=0,
            timed_out=False,
            error=message,
        )
