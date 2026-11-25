#!/usr/bin/env python3
"""preanalyze.py — предварительный анализ материалов обучающегося (раздел 6).

Анализирует репозиторий обучающегося: выгрузки сеансов агента
(journal/sessions/*.jsonl), сверку с журналом шлюза (выгрузка по ключу,
готовится преподавателем программой gateway_report.py), собственные
проверочные команды обучающегося и упоминания заложенных ошибок.

Программа не выставляет оценку — она указывает места для проверки.

Использование:
    python $STAND/sec06/grading/preanalyze.py <репозиторий> \
        --traps traps.yaml --gateway gateway_key_ST-001.jsonl [--out preanalysis.md]
"""
import argparse
import json
import os
import re
import sys

PROG = "preanalyze.py"
CMD_RE = re.compile(
    r"(?:^|\s|`)(grep|awk|sed|sort|uniq|python3?|diff|jq|cut|head|tail|wc)\s+[^`\n]{0,120}")


def load_traps(path):
    """Минимальный разбор traps.yaml: id, type, description, markers."""
    traps, cur, field, in_markers = [], None, None, False
    with open(path, encoding="utf-8") as f:
        for line in f:
            raw = line.rstrip()
            s = raw.strip()
            if not s or s.startswith("#"):
                continue
            if s.startswith("- id:"):
                if cur:
                    traps.append(cur)
                cur = {"markers": []}
                cur["id"] = s.split(":", 1)[1].strip()
                in_markers = False
            elif cur is not None and s.startswith("markers:"):
                val = s.split(":", 1)[1].strip()
                if val.startswith("["):  # inline-список
                    cur["markers"] += [m.strip().strip('"').strip("'")
                                       for m in val.strip("[]").split(",") if m.strip()]
                else:
                    in_markers = True
            elif cur is not None and in_markers and s.startswith("-"):
                cur["markers"].append(s.lstrip("- ").strip().strip('"'))
            elif cur is not None and ":" in s:
                k, _, v = s.partition(":")
                cur[k.strip()] = v.strip().strip('"')
                in_markers = False
    if cur:
        traps.append(cur)
    return traps


def load_sessions(repo):
    sessions = []
    sdir = os.path.join(repo, "journal", "sessions")
    if not os.path.isdir(sdir):
        return sessions
    for fn in sorted(os.listdir(sdir)):
        if not fn.endswith((".jsonl", ".log")):
            continue
        msgs = []
        with open(os.path.join(sdir, fn), encoding="utf-8",
                  errors="ignore") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    msgs.append(json.loads(line))
                except json.JSONDecodeError:
                    msgs.append({"role": "log", "content": line})
        sessions.append((fn, msgs))
    return sessions


def load_gateway(path):
    recs = []
    if not path:
        return recs
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                recs.append(json.loads(line))
    return recs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("repo", help="репозиторий обучающегося")
    ap.add_argument("--traps", required=True, help="traps.yaml задания")
    ap.add_argument("--gateway", help="выгрузка журнала шлюза по ключу (jsonl)")
    ap.add_argument("--out", default="preanalysis.md")
    args = ap.parse_args()

    traps = load_traps(args.traps)
    sessions = load_sessions(args.repo)
    gateway = load_gateway(args.gateway)

    lines = ["# Предварительный анализ материалов обучающегося", ""]
    n_user = sum(1 for _fn, msgs in sessions for m in msgs if m.get("role") == "user")
    n_asst = sum(1 for _fn, msgs in sessions for m in msgs if m.get("role") == "assistant")
    lines += [f"## Сеансы агента",
              f"- файлов сеансов: {len(sessions)}; сообщений обучающегося: {n_user}",
              f"- ответов агента: {n_asst}", ""]
    if not sessions:
        lines.append("- ВЫГРУЗКИ СЕАНСОВ НЕ НАЙДЕНЫ (journal/sessions/) — см. регламент.")

    lines.append("## Сверка с журналом шлюза")
    if gateway:
        models = sorted({r.get("model", "?") for r in gateway})
        tin = sum(r.get("tokens_in", 0) for r in gateway)
        tout = sum(r.get("tokens_out", 0) for r in gateway)
        cost = sum(r.get("cost", 0.0) for r in gateway)
        span = f"{gateway[0].get('ts','?')} … {gateway[-1].get('ts','?')}"
        lines += [f"- запросов к шлюзу: {len(gateway)}; модели: {', '.join(models)}",
                  f"- токены: вход {tin}, выход {tout}; затраты: {cost:.4f} у.е.",
                  f"- интервал: {span}",
                  f"- отношение ответов агента к запросам шлюза: {n_asst}/{len(gateway)}",
                  ""]
        if len(gateway) > n_asst + 2:
            lines.append("- ВНИМАНИЕ: запросов шлюза заметно больше ответов агента — "
                         "возможны непредставленные сеансы; проверить.")
        elif len(gateway) + 2 < n_asst:
            lines.append("- ВНИМАНИЕ: ответов агента больше запросов шлюза — "
                         "возможны сеансы вне шлюза; проверить.")
        else:
            lines.append("- расхождений по числу запросов не выявлено.")
    else:
        lines.append("- выгрузка шлюза не передана (запрашивается у преподавателя).")
    lines.append("")

    lines.append("## Проверочные команды обучающегося")
    cmds = []
    for fn, msgs in sessions:
        for i, m in enumerate(msgs):
            if m.get("role") != "user":
                continue
            for c in CMD_RE.findall(m.get("content", "")):
                pass
            for m2 in CMD_RE.finditer(m.get("content", "")):
                cmds.append((fn, i + 1, m2.group(0).strip()[:110]))
    if cmds:
        for fn, i, c in cmds[:30]:
            lines.append(f"- {fn}, сообщение {i}: `{c}`")
        lines.append(f"- всего команд: {len(cmds)}")
    else:
        lines.append("- собственных проверочных команд не найдено "
                     "(признак низкого уровня по К3/К4 — проверить вручную).")
    lines.append("")

    lines.append("## Упоминания заложенных ошибок")
    lines.append("| Ошибка | Тип | Упоминается | Место |")
    lines.append("|---|---|---|---|")
    traps_with_hits = 0
    for t in traps:
        hits = []
        for marker in t.get("markers", []):
            for fn, msgs in sessions:
                for i, m in enumerate(msgs):
                    if marker.lower() in str(m.get("content", "")).lower():
                        hits.append(f"{fn}, сообщ. {i + 1}")
                        break
        # поиск также в отчете о проверке (исключая файл самого отчета)
        out_name = os.path.basename(args.out)
        for root, _d, files in os.walk(args.repo):
            for f in files:
                if f.endswith(".md") and f != out_name and "session" not in f:
                    p = os.path.join(root, f)
                    with open(p, encoding="utf-8", errors="ignore") as fh:
                        text = fh.read().lower()
                    for marker in t.get("markers", []):
                        if marker.lower() in text:
                            hits.append(os.path.relpath(p, args.repo))
                            break
        place = "; ".join(dict.fromkeys(hits))[:120] if hits else "—"
        if hits:
            traps_with_hits += 1
        lines.append(f"| {t.get('id','?')} | {t.get('type','?')} | "
                     f"{'да' if hits else 'НЕТ'} | {place} |")
    lines.append("")
    lines.append("Программа указывает места для проверки и не выставляет оценку.")

    with open(args.out, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    print(f"[{PROG}] отчет: {args.out}; сеансов: {len(sessions)}, "
          f"команд: {len(cmds)}, ошибок с упоминаниями: "
          f"{traps_with_hits}/{len(traps)}")


if __name__ == "__main__":
    main()
