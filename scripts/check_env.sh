#!/usr/bin/env bash
# check_env.sh — самопроверка среды стенда. Запускать в корне репозитория:
#   bash scripts/check_env.sh
# Проверяет: STAND, Python, git, Ollama и локальную модель, OpenCode,
# токен Zenodo Sandbox, исполняемость программ стенда.
set -uo pipefail

ok()   { echo "  [OK] $1"; }
warn() { echo "  [!!] $1"; }

echo "1) Переменная STAND"
if [ -n "${STAND:-}" ] && [ -d "$STAND/sec04" ]; then
  ok "STAND=$STAND"
else
  warn "STAND не задана или неверна: export STAND=$(pwd)"
fi

echo "2) Python и git"
python3 --version >/dev/null 2>&1 && ok "python3 $(python3 -V 2>&1 | awk '{print $2}')" || warn "python3 не найден"
git --version >/dev/null 2>&1 && ok "$(git --version)" || warn "git не найден"

echo "3) Локальная модель (Ollama, OpenAI-совместимый API)"
if curl -s http://127.0.0.1:11434/api/tags >/dev/null 2>&1; then
  ok "сервер Ollama отвечает (http://127.0.0.1:11434)"
  if curl -s http://127.0.0.1:11434/api/tags | grep -q "${LOCAL_MODEL_NAME:-qwen2.5:3b-instruct}"; then
    ok "модель ${LOCAL_MODEL_NAME:-qwen2.5:3b-instruct} загружена"
  else
    warn "модель не загружена: ollama pull ${LOCAL_MODEL_NAME:-qwen2.5:3b-instruct}"
  fi
else
  warn "сервер не запущен: ollama serve & (или откройте новый терминал)"
fi

echo "4) OpenCode (ИИ-агент)"
if command -v opencode >/dev/null 2>&1; then
  ok "opencode установлен"
else
  warn "opencode не найден: npm install -g opencode-ai"
fi

echo "5) Zenodo Sandbox"
if [ -n "${ZENODO_SANDBOX_TOKEN:-}" ]; then
  ok "ZENODO_SANDBOX_TOKEN задан"
else
  warn "токен не задан (нужен только в ПЗ 4.3, п. 8; задается через секреты Codespaces)"
fi

echo "6) Программы стенда (синтаксис)"
fail=0
for p in sec01/refcheck/check_refs.py sec04/pz42/make_numbers.py sec04/pz42/check_numbers.py \
         sec04/pz42/extract_claims.py sec04/pz42/check_support.py sec04/pz43/zenodo_upload.py \
         sec05/runner/run_trial.py sec06/grading/preanalyze.py sec06/grading/summarize_session.py \
         sec06/grading/gateway_report.py; do
  if python3 -m py_compile "${STAND:-.}/$p" 2>/dev/null; then
    ok "$p"
  else
    warn "ошибка компиляции: $p"; fail=1
  fi
done

echo ""
[ $fail -eq 0 ] && echo "Среда готова к занятию." || echo "Есть проблемы — см. руководство, раздел 9."
