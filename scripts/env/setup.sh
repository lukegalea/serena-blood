#!/usr/bin/env bash
# serena-blood environment setup. Sourced by devenv enterShell; idempotent.
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO_ROOT"

# --- Blood toolchain (pinned 0.0.30) -----------------------------------------
export PATH="$HOME/.blood/bin:$PATH"
if [[ ! -x "$HOME/.blood/bin/blood" ]]; then
  echo "[setup] installing Blood 0.0.30 toolchain ..."
  curl -fsSL https://blood-lang.org/install.sh -o /tmp/blood-install.sh
  sh /tmp/blood-install.sh --version 0.0.30
fi

# --- Python package + venv ----------------------------------------------------
if [[ -f pyproject.toml ]]; then
  uv sync
  export PATH="$REPO_ROOT/.venv/bin:$PATH"
fi

# --- Standalone blood-language-server (repo-local cache) ----------------------
export SERENA_BLOOD_HOME="$REPO_ROOT/.serena-blood"
if [[ -f pyproject.toml && -x "$REPO_ROOT/.venv/bin/serena-blood" && ! -x "$SERENA_BLOOD_HOME/blood-language-server-v0.0.30/blood-language-server" ]]; then
  serena-blood install || echo "[setup] WARNING: serena-blood install failed; run it manually" >&2
fi

# --- pi coding agent (pinned 1.12.0) ------------------------------------------
export PATH="$REPO_ROOT/.tools/node_modules/.bin:$PATH"
if [[ ! -x "$REPO_ROOT/.tools/node_modules/.bin/pi" ]]; then
  echo "[setup] installing pi 1.12.0 into .tools ..."
  npm install --prefix "$REPO_ROOT/.tools" @earendil-works/pi-coding-agent@1.12.0
fi

# --- Report -------------------------------------------------------------------
echo "[setup] blood:      $(blood --version 2>/dev/null || echo 'missing')"
if [[ -x "$REPO_ROOT/.venv/bin/serena-blood" ]]; then
  doctor_out="$(serena-blood doctor 2>/dev/null || true)"
  echo "[setup] doctor:     $(echo "$doctor_out" | head -1)"
else
  echo "[setup] doctor:     (package not synced yet)"
fi
echo "[setup] pi:         $(pi --version 2>/dev/null || echo 'missing')"
if [[ -z "${OPENROUTER_API_KEY:-}" ]]; then
  echo "[setup] WARNING: OPENROUTER_API_KEY is not set; benchmark runs will refuse to start." >&2
fi
