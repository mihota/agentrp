from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
_SCRIPT = _PROJECT_ROOT / "skills" / "list-directory" / "list_directory.py"


class ListDirectorySkillTests(unittest.TestCase):
    def test_script_renders_directory_columns_and_entry(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            (directory / "sample.txt").write_text("content", encoding="utf-8")

            result = subprocess.run(
                [sys.executable, str(_SCRIPT), str(directory)],
                check=False,
                capture_output=True,
                text=True,
            )

        self.assertEqual(result.returncode, 0, result.stderr)
        for header in ("Rodzaj pliku", "Prawa", "Nazwa", "Właściciel", "Grupa"):
            self.assertIn(header, result.stdout)
        self.assertIn("sample.txt", result.stdout)
        self.assertIn("+", result.stdout)

    def test_script_reports_listing_errors_with_nonzero_exit_status(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            missing_directory = Path(temporary_directory) / "missing"

            result = subprocess.run(
                [sys.executable, str(_SCRIPT), str(missing_directory)],
                check=False,
                capture_output=True,
                text=True,
            )

        self.assertEqual(result.returncode, 1)
        self.assertIn("Could not list", result.stderr)
        self.assertEqual(result.stdout, "")


if __name__ == "__main__":
    unittest.main()
