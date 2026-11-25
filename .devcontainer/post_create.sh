#!/usr/bin/env bash
# post_create.sh — одноразовая настройка контейнера Codespace при создании.
# Выполняется автоматически; вручную запускать не нужно.
set -euo pipefail

echo "== [1/4] Проверка Python и git =="
python3 --version && git --version

echo "== [2/4] Установка Ollama (локальный OpenAI-совместимый сервер) =="
if ! command -v ollama >/dev/null 2>&1; then
  curl -fsSL https://ollama.com/install.sh | sh
fi
ollama --version

echo "== [3/4] Установка OpenCode (ИИ-агент) =="
if ! command -v opencode >/dev/null 2>&1; then
  npm install -g opencode-ai
fi
opencode --version || true

echo "== [4/4] Загрузка локальной модели (может занять 5-15 минут) =="
MODEL="${LOCAL_MODEL_NAME:-qwen2.5:3b-instruct}"
(ollama serve >/tmp/ollama.log 2>&1 &) || true
sleep 3
ollama pull "$MODEL" || echo "Модель можно скачать позже: ollama pull $MODEL"

echo ""
echo "Готово. Проверка среды: bash scripts/check_env.sh"
