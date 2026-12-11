#!/usr/bin/env bash

if [[ ! -x ".venv/bin/python" ]]; then
    if ! command -v python3 >/dev/null 2>&1; then
        printf 'run.sh: python3 is required to create .venv\n' >&2
        exit 1
    fi

    if ! python3 -m venv .venv; then
        printf 'run.sh: failed to create .venv\n' >&2
        exit 1
    fi

    if [[ -f "requirements.txt" ]]; then
        if ! ".venv/bin/python" -m pip install -r "requirements.txt"; then
            printf 'run.sh: failed to install requirements.txt dependencies\n' >&2
            exit 1
        fi
    elif [[ -f "pyproject.toml" ]]; then
        if ! ".venv/bin/python" -m pip install .; then
            printf 'run.sh: failed to install pyproject.toml dependencies\n' >&2
            exit 1
        fi
    fi
fi

exec ".venv/bin/python" -m app "$@"
