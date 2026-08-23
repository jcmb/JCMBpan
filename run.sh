#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
cd "$ROOT"

if [[ ! -d .venv ]]; then
  python3 -m venv .venv
fi

NEED_WEB=0
for arg in "$@"; do
  if [[ "$arg" == "--web" ]]; then
    NEED_WEB=1
    break
  fi
done

INSTALL_EXTRAS="dev"
if [[ "$NEED_WEB" -eq 1 ]]; then
  INSTALL_EXTRAS="dev,web"
fi

install_package() {
  # Older pip on Linux cannot do pyproject-only editable installs (PEP 660).
  .venv/bin/python -m pip install -U pip setuptools wheel
  if ! .venv/bin/python -m pip install -e ".[${INSTALL_EXTRAS}]"; then
    echo "Editable install failed; trying regular install..." >&2
    .venv/bin/python -m pip install ".[${INSTALL_EXTRAS}]"
  fi
}

# Reinstall if console scripts are missing (e.g. after moving the project).
if [[ ! -x .venv/bin/JCMBpan ]] || [[ ! -x .venv/bin/JCMBpan-probe ]]; then
  install_package
elif [[ "$NEED_WEB" -eq 1 ]] && ! .venv/bin/python -c "import fastapi, uvicorn" 2>/dev/null; then
  INSTALL_EXTRAS="dev,web"
  install_package
fi

exec .venv/bin/python -m JCMBpan "$@"
