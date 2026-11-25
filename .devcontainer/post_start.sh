#!/usr/bin/env bash
# post_start.sh — выполняется при каждом запуске Codespace:
# поднимает локальный сервер Ollama, если он не запущен.
set -euo pipefail

if command -v ollama >/dev/null 2>&1; then
  if ! curl -s http://127.0.0.1:11434/api/tags >/dev/null 2>&1; then
    (ollama serve >/tmp/ollama.log 2>&1 &)
    sleep 2
  fi
fi
echo "Ollama: $(curl -s http://127.0.0.1:11434/api/tags >/dev/null 2>&1 && echo 'запущен' || echo 'не запущен — см. руководство, раздел 2')"
