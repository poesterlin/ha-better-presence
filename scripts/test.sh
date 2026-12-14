#!/usr/bin/env bash
# Run the test suite in a container with the same Python version as CI.
set -euo pipefail
cd "$(dirname "$0")/.."

PYTHON_VERSION="${PYTHON_VERSION:-3.14}"

exec docker run --rm \
  -v "$PWD":/work \
  -v better-presence-pip-cache:/root/.cache/pip \
  -w /work \
  "python:${PYTHON_VERSION}-slim" \
  bash -lc 'pip install -q -r requirements_test.txt && python -m pytest -q "$@"' \
  -- "$@"
