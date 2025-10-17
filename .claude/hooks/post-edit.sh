#!/bin/bash
# Auto-lint Python files after editing
# Runs the linting trinity: ruff check, ruff format, ty check

if [[ "$FILE_PATH" == *.py ]]; then
  echo "Running linting trinity on $FILE_PATH..."

  cd bbmc || exit 1

  # Ruff check with auto-fix
  echo "→ ruff check --fix"
  uv run ruff check --fix "$FILE_PATH" 2>&1 | head -20

  # Ruff format
  echo "→ ruff format"
  uv run ruff format "$FILE_PATH" 2>&1 | head -5

  # Type check
  echo "→ ty check"
  uv run ty check "$FILE_PATH" 2>&1 | head -20

  echo "Linting complete."
fi
