#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

if [[ ! -d .venv ]]; then
  python3 -m venv .venv
fi

# Reinstall if console scripts are missing (e.g. after moving the project).
if [[ ! -x .venv/bin/JCMBpan ]] || [[ ! -x .venv/bin/JCMBpan-probe ]]; then
  .venv/bin/pip install -e ".[dev]"
fi

exec .venv/bin/python -m JCMBpan "$@"
