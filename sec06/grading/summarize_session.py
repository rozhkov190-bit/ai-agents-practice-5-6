#!/usr/bin/env python3
"""summarize_session.py — сводка сеанса агента локальной моделью.

Формирует краткую сводку сеанса обучающегося с указанием мест (сообщений),
относящихся к критериям оценивания из rubric.md. Допускается ТОЛЬКО профиль
local: журналы работы обучающихся во внешние сервисы не передаются.

Если локальная модель не настроена (LOCAL_MODEL_URL, LOCAL_MODEL_NAME),
используется эвристика по ключевым признакам (помечается в отчете).

Программа не выставляет оценку — указывает места для проверки.

Использование:
    python $STAND/sec06/grading/summarize_session.py journal/sessions/session-01.jsonl \
        --rubric rubric.md --profile local [--out summary.md]
"""
import argparse
import json
import os
import re
import sys
import urllib.request

PROG = "summarize_session.py"

# Признаки критериев (таблица 4 МУ раздела 6): ключевые слова -> критерий
CRITERIA_HINTS = {
    "К1": ["задача", "декомпоз", "регламент", "agents.md", "шаг", "контекст",
           "критерий завершения"],
    "К2": ["opencode.json", "права", "разреш", "огранич", "readonly",
           "не изменя", "безопасн"],
    "К3": ["провер", "покажи строку", "основани", "grep", "awk", "diff",
           "убедись", "сверь", "доказат"],
    "К4": ["ошибк", "противореч", "часов", "utc", "msk", "сканер",
           "ротац", "пробел", "внедрен", "user-agent", "ложн"],
    "К5": ["timeline", "итог", "вывод", "результат", "хронологи"],
}


def call_local_model(prompt):
    url = os.environ.get("LOCAL_MODEL_URL")
    name = os.environ.get("LOCAL_MODEL_NAME")
    if not url or not name:
        return None
    body = json.dumps({
        "model": name,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.0,
    }).encode("utf-8")
    req = urllib.request.Request(url.rstrip("/") + "/chat/completions", data=body,
                                 headers={"Content-Type": "application/json"})
    key = os.environ.get("LOCAL_MODEL_API_KEY")
    if key:
        req.add_header("Authorization", f"Bearer {key}")
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            return json.loads(r.read())["choices"][0]["message"]["content"]
    except Exception as e:  # noqa: BLE001
        print(f"[{PROG}] локальная модель недоступна ({e}); эвристика",
              file=sys.stderr)
        return None


def load_session(path):
    msgs = []
    with open(path, encoding="utf-8", errors="ignore") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                msgs.append(json.loads(line))
            except json.JSONDecodeError:
                msgs.append({"role": "log", "content": line})
    return msgs


def load_rubric(path):
    rows = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip().startswith("| К"):
                cells = [c.strip() for c in line.strip().strip("|").split("|")]
                if cells and re.match(r"К\d", cells[0]):
                    rows.append(cells[0])
    return rows or list(CRITERIA_HINTS)


def heuristic_summary(msgs, criteria):
    """Места, относящиеся к критериям, по ключевым признакам."""
    out = {}
    for crit in criteria:
        code = crit.split(".")[0]
        hints = CRITERIA_HINTS.get(code, [])
        hits = []
        for i, m in enumerate(msgs, 1):
            text = str(m.get("content", "")).lower()
            if any(h in text for h in hints):
                snippet = str(m.get("content", "")).replace("\n", " ")[:140]
                hits.append((i, m.get("role", "?"), snippet))
        out[crit] = hits
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("session", help="выгрузка сеанса (jsonl)")
    ap.add_argument("--rubric", required=True, help="критерии оценивания")
    ap.add_argument("--profile", default="local")
    ap.add_argument("--out", default="session_summary.md")
    args = ap.parse_args()
    if args.profile != "local":
        print(f"[{PROG}] ОШИБКА: журналы обучающихся обрабатываются только "
              f"локальной моделью (--profile local), указан: {args.profile}",
              file=sys.stderr)
        sys.exit(2)

    msgs = load_session(args.session)
    criteria = load_rubric(args.rubric)
    use_model = bool(os.environ.get("LOCAL_MODEL_URL") and os.environ.get("LOCAL_MODEL_NAME"))

    lines = ["# Сводка сеанса", ""]
    lines.append(f"- сеанс: {args.session}; сообщений: {len(msgs)}")
    lines.append(f"- критерии: {', '.join(criteria)}")
    if use_model:
        lines.append(f"- сводка: локальная модель {os.environ['LOCAL_MODEL_NAME']}")
    else:
        lines.append("- сводка: ЭВРИСТИКА (локальная модель не настроена) — "
                     "все места проверить вручную")
    lines.append("")

    model_text = None
    if use_model:
        transcript = "\n".join(f"[{i}] {m.get('role','?')}: {str(m.get('content',''))[:400]}"
                               for i, m in enumerate(msgs, 1))[:12000]
        model_text = call_local_model(
            "Сделай краткую сводку сеанса работы обучающегося с ИИ-агентом по "
            f"критериям {', '.join(criteria)}. Для каждого критерия укажи номера "
            "сообщений, на которые опираться оценивающему. Оценку не выставляй.\n\n"
            + transcript)
    if model_text:
        lines += ["## Сводка модели", "", model_text, ""]
    lines.append("## Места, относящиеся к критериям")
    found = heuristic_summary(msgs, criteria)
    for crit, hits in found.items():
        lines.append(f"### {crit}")
        if hits:
            for i, role, snip in hits[:10]:
                lines.append(f"- сообщение {i} ({role}): {snip}")
        else:
            lines.append("- мест не найдено — проверить сеанс целиком")
        lines.append("")
    lines.append("Программа указывает места для проверки и не выставляет оценку.")

    with open(args.out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"[{PROG}] сводка: {args.out}; критериев: {len(criteria)}, "
          f"сообщений: {len(msgs)}")


if __name__ == "__main__":
    main()
