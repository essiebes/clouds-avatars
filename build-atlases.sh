#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
PYTHON="${PYTHON:-python3}"
if ! command -v "$PYTHON" >/dev/null 2>&1; then
  printf 'Python not found: %s. Set PYTHON to a Python 3.11+ executable.\n' "$PYTHON" >&2
  exit 1
fi
if ! "$PYTHON" -I -c 'from PIL import Image' >/dev/null 2>&1; then
  printf 'Pillow is missing. Install requirements.txt in a virtual environment first (see README.md).\n' >&2
  exit 1
fi
exec "$PYTHON" -I "$ROOT/scripts/build_atlases.py" --root "$ROOT" "$@"
