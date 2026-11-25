#!/usr/bin/env bash
# fix_env.sh — восстановление среды, если post_create.sh не выполнился
# (Codespace создан без .devcontainer или установка завершилась ошибкой).
# Запуск: bash scripts/fix_env.sh
set -uo pipefail

echo "== 1/4. Ollama =="
if command -v ollama >/dev/null 2>&1; then
  echo "  уже установлен: $(ollama --version 2>/dev/null | head -1)"
else
  echo "  установка..."
  curl -fsSL https://ollama.com/install.sh | sh || {
    echo "  [!!] Не удалось установить Ollama. Если нет sudo — установите вручную:"
    echo "       https://ollama.com/download (или используйте внешний сервер, раздел 3.4 руководства)"
  }
fi

echo "== 2/4. Запуск сервера Ollama =="
if curl -s http://127.0.0.1:11434/api/tags >/dev/null 2>&1; then
  echo "  сервер уже отвечает"
else
  (ollama serve > /tmp/ollama.log 2>&1 &)
  sleep 3
  curl -s http://127.0.0.1:11434/api/tags >/dev/null 2>&1 \
    && echo "  сервер запущен" \
    || { echo "  [!!] сервер не поднялся, лог:"; tail -20 /tmp/ollama.log; }
fi

echo "== 3/4. Модель ${LOCAL_MODEL_NAME:-qwen2.5:3b-instruct} =="
MODEL="${LOCAL_MODEL_NAME:-qwen2.5:3b-instruct}"
if curl -s http://127.0.0.1:11434/api/tags 2>/dev/null | grep -q "$MODEL"; then
  echo "  уже загружена"
else
  echo "  загрузка (~2 ГБ, несколько минут)..."
  ollama pull "$MODEL" || echo "  [!!] загрузка не удалась — повторите: ollama pull $MODEL"
fi

echo "== 4/4. OpenCode =="
if command -v opencode >/dev/null 2>&1; then
  echo "  уже установлен"
elif command -v npm >/dev/null 2>&1; then
  npm install -g opencode-ai || {
    echo "  [!!] npm install не удался. Альтернативный установщик:"
    echo "       curl -fsSL https://opencode.ai/install | bash"
  }
else
  echo "  [!!] npm не найден — установите Node.js 22 (в Codespace он ставится"
  echo "       feature'ом devcontainer; локально: https://nodejs.org)"
fi

echo ""
echo "Проверка результата:"
bash "$(dirname "$0")/check_env.sh"
