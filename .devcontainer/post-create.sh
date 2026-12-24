#!/usr/bin/env bash
# Runs once when the codespace is created. Each Python project with dependencies gets its
# own .venv, so the start commands in the root README work as written.
set -euo pipefail
cd "$(dirname "$0")/../projects"

for project in applied-ml visual-inspection transaction-review delivery-eta inventory-forecast nearby-offers; do
  echo "Installing $project"
  python3 -m venv "$project/.venv"
  "$project/.venv/bin/python" -m pip install --disable-pip-version-check --quiet -r "$project/requirements.txt"
done

echo "Installing giving-ops"
(cd giving-ops && npm ci --no-audit --no-fund)

# Dispatch Desk, Harborline Help Desk and Grant Desk need only Python or Node.js.
