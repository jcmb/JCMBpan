#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

if [[ ! -d .venv ]]; then
  python3 -m venv .venv
fi

if [[ ! -x .venv/bin/JCMBpan-probe ]]; then
  .venv/bin/python -m pip install -U pip setuptools wheel
  .venv/bin/pip install -e ".[dev]"
fi

export PYTHONPATH="${ROOT}/src${PYTHONPATH:+:$PYTHONPATH}"
exec .venv/bin/python -m JCMBpan.tools.cli_probe "$@"
