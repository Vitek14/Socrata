#!/usr/bin/env bash
# Start a local llama.cpp server with the OpenAI-compatible API for Socrata.
#
# Usage:
#   ./scripts/start-llama-server.sh /path/to/model.gguf [port] [ctx_size]
#
# The server exposes the OpenAI-compatible endpoints Socrata expects at
# http://127.0.0.1:8080/v1
set -euo pipefail

MODEL="${1:?usage: start-llama-server.sh <model.gguf> [port] [ctx_size]}"
PORT="${2:-8080}"
CTX="${3:-16384}"
SERVER_DIR="${LLAMA_CPP_DIR:-/path/to/llama.cpp/build/bin}"
SERVER="${SERVER_DIR}/llama-server"

if [ ! -x "$SERVER" ]; then
  echo "llama-server not found at '$SERVER'." >&2
  echo "Set LLM_CPP_DIR to your llama.cpp build directory." >&2
  exit 1
fi

echo "Starting llama-server"
echo "  model : $MODEL"
echo "  api   : http://127.0.0.1:${PORT}/v1"
echo

exec "$SERVER" -m "$MODEL" --host 127.0.0.1 --port "$PORT" -c "$CTX"
