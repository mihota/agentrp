"""Print directory entries as an ASCII table."""

from __future__ import annotations

import argparse
import grp
import pwd
import stat
import sys
from collections.abc import Sequence
from pathlib import Path

_HEADERS = ("Rodzaj pliku", "Prawa", "Nazwa", "Właściciel", "Grupa")


def _file_type(mode: int) -> str:
    if stat.S_ISDIR(mode):
        return "directory"
    if stat.S_ISREG(mode):
        return "file"
    if stat.S_ISLNK(mode):
        return "symlink"
    if stat.S_ISFIFO(mode):
        return "fifo"
    if stat.S_ISSOCK(mode):
        return "socket"
    if stat.S_ISCHR(mode):
        return "character device"
    if stat.S_ISBLK(mode):
        return "block device"
    return "unknown"


def _owner_name(identifier: int) -> str:
    try:
        return pwd.getpwuid(identifier).pw_name
    except KeyError:
        return str(identifier)


def _group_name(identifier: int) -> str:
    try:
        return grp.getgrgid(identifier).gr_name
    except KeyError:
        return str(identifier)


def _display_cell(value: str) -> str:
    return "".join(
        character if character.isprintable() else f"\\x{ord(character):02x}"
        for character in value
    )


def _render_table(rows: list[tuple[str, ...]]) -> str:
    safe_rows = [
        tuple(_display_cell(value) for value in row)
        for row in (tuple(_HEADERS), *rows)
    ]
    widths = [
        max(len(row[column]) for row in safe_rows)
        for column in range(len(_HEADERS))
    ]
    border = "+" + "+".join("-" * (width + 2) for width in widths) + "+"
    lines = [border]
    for row_index, row in enumerate(safe_rows):
        lines.append(
            "| "
            + " | ".join(
                value.ljust(widths[column])
                for column, value in enumerate(row)
            )
            + " |"
        )
        if row_index == 0:
            lines.append(border)
    lines.append(border)
    return "\n".join(lines)


def get_directory_listing(directory: Path) -> str:
    """Return a table for the immediate entries in ``directory``."""
    rows: list[tuple[str, ...]] = []
    for entry in sorted(directory.iterdir(), key=lambda item: item.name):
        details = entry.lstat()
        rows.append(
            (
                _file_type(details.st_mode),
                stat.filemode(details.st_mode)[1:],
                entry.name,
                _owner_name(details.st_uid),
                _group_name(details.st_gid),
            )
        )
    return _render_table(rows)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "directory",
        nargs="?",
        type=Path,
        default=Path.cwd(),
        help="directory to list (defaults to the current directory)",
    )
    arguments = parser.parse_args(argv)
    try:
        print(get_directory_listing(arguments.directory))
    except OSError as error:
        print(f"Could not list {arguments.directory}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
