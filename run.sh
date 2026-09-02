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

if [[ "$NEED_WEB" -eq 0 ]] && [[ "$(uname -s)" == "Linux" ]]; then
  if [[ -z "${DISPLAY:-}" && -z "${WAYLAND_DISPLAY:-}" ]]; then
    echo "No graphical display detected (DISPLAY/WAYLAND_DISPLAY unset)." >&2
    echo "Use ./run.sh --web for browser access on headless Linux or SSH." >&2
    exit 2
  fi
  qpa="${QT_QPA_PLATFORM:-}"
  if [[ "$qpa" == "offscreen" || "$qpa" == "minimal" || "$qpa" == "minimalegl" ]]; then
    echo "QT_QPA_PLATFORM=$qpa cannot show the desktop GUI." >&2
    echo "Unset QT_QPA_PLATFORM or use ./run.sh --web." >&2
    exit 2
  fi
fi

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

installed_from_source() {
  local pkg_file
  pkg_file="$(env -u PYTHONPATH .venv/bin/python -c "import JCMBpan; print(JCMBpan.__file__)" 2>/dev/null || true)"
  [[ "$pkg_file" == "$ROOT/src/JCMBpan/__init__.py" ]]
}

needs_install=0
if [[ ! -x .venv/bin/JCMBpan ]] || [[ ! -x .venv/bin/JCMBpan-probe ]]; then
  needs_install=1
elif ! installed_from_source; then
  needs_install=1
elif [[ "$NEED_WEB" -eq 1 ]] && ! .venv/bin/python -c "import fastapi, uvicorn" 2>/dev/null; then
  needs_install=1
fi

if [[ "$needs_install" -eq 1 ]]; then
  install_package
fi

export PYTHONPATH="${ROOT}/src${PYTHONPATH:+:$PYTHONPATH}"
exec .venv/bin/python -m JCMBpan "$@"
