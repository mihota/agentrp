from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
RUN_SCRIPT = PROJECT_ROOT / "run.sh"


class RunScriptTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.working_directory = Path(self.temporary_directory.name) / "project with spaces"
        self.working_directory.mkdir()
        self.fake_bin = self.working_directory / "fake bin"
        self.fake_bin.mkdir()
        self.log_path = self.working_directory / "calls.log"
        self.python3 = self.fake_bin / "python3"
        self.python3.write_text(
            """#!/usr/bin/env bash
printf 'venv cwd=%s\\n' "$PWD" >> "$RUN_LOG"
printf 'venv arg=%s\\n' "$@" >> "$RUN_LOG"
if [[ "${FAIL_VENV:-}" == "1" ]]; then
    exit 1
fi
mkdir -p .venv/bin
cat > .venv/bin/python <<'PYTHON'
#!/usr/bin/env bash
printf 'venv-python cwd=%s\\n' "$PWD" >> "$RUN_LOG"
printf 'venv-python arg=%s\\n' "$@" >> "$RUN_LOG"
exit "${FAIL_PYTHON:-0}"
PYTHON
chmod +x .venv/bin/python
""",
            encoding="utf-8",
        )
        self.python3.chmod(0o755)
        self.environment = os.environ.copy()
        self.environment["PATH"] = f"{self.fake_bin}{os.pathsep}{self.environment['PATH']}"
        self.environment["RUN_LOG"] = str(self.log_path)

    def tearDown(self) -> None:
        self.temporary_directory.cleanup()

    def run_script(self, *args: str, **environment: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(RUN_SCRIPT), *args],
            cwd=self.working_directory,
            env={**self.environment, **environment},
            capture_output=True,
            text=True,
            check=False,
        )

    def test_creates_environment_installs_requirements_and_preserves_arguments(self) -> None:
        (self.working_directory / "requirements.txt").write_text("", encoding="utf-8")

        result = self.run_script("argument with spaces", "--flag")

        self.assertEqual(result.returncode, 0, result.stderr)
        calls = self.log_path.read_text(encoding="utf-8")
        self.assertIn(f"venv cwd={self.working_directory}\n", calls)
        self.assertIn("venv arg=-m\nvenv arg=venv\nvenv arg=.venv\n", calls)
        self.assertIn("venv-python arg=-m\nvenv-python arg=pip\n", calls)
        self.assertIn("venv-python arg=install\nvenv-python arg=-r\n", calls)
        self.assertIn("venv-python arg=requirements.txt\n", calls)
        self.assertIn("venv-python arg=app\n", calls)
        self.assertIn("venv-python arg=argument with spaces\n", calls)
        self.assertIn("venv-python arg=--flag\n", calls)
        cwd_lines = [line for line in calls.splitlines() if " cwd=" in line]
        self.assertTrue(cwd_lines)
        self.assertTrue(all(line.endswith(str(self.working_directory)) for line in cwd_lines))

    def test_reports_virtual_environment_creation_failure(self) -> None:
        result = self.run_script(FAIL_VENV="1")

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("failed to create .venv", result.stderr)

    def test_installs_project_when_pyproject_is_present(self) -> None:
        (self.working_directory / "pyproject.toml").write_text("", encoding="utf-8")

        result = self.run_script()

        self.assertEqual(result.returncode, 0, result.stderr)
        calls = self.log_path.read_text(encoding="utf-8")
        self.assertIn("venv-python arg=install\nvenv-python arg=.\n", calls)
        self.assertIn("venv-python arg=app\n", calls)

    def test_reports_dependency_installation_failure_without_running_app(self) -> None:
        (self.working_directory / "requirements.txt").write_text("", encoding="utf-8")

        result = self.run_script(FAIL_PYTHON="17")

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("failed to install requirements.txt dependencies", result.stderr)
        self.assertNotIn("venv-python arg=app\n", self.log_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
