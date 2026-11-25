#!/usr/bin/env python3
"""gateway_report.py — выгрузка журнала шлюза по ключу обучающегося.

ДОСТУПНА ТОЛЬКО ПРЕПОДАВАТЕЛЮ. Фильтрует полный журнал шлюза (jsonl) по ключу
обучающегося и формирует: (1) выгрузку для автора задания (передается после
завершения апробации, для preanalyze.py); (2) краткий отчет с агрегатами
и признаками нарушений (модели вне списка, превышение бюджета).

Формат журнала шлюза (jsonl, одна запись на строку):
    {"ts": "...", "key": "ST-001", "model": "...", "tokens_in": 0,
     "tokens_out": 0, "cost": 0.0, "tool": "opencode"}

Использование:
    python $STAND/sec06/grading/gateway_report.py --gateway gateway.jsonl \
        --key ST-001 --budget 2.0 --out-dir gateway_exports/
"""
import argparse
import json
import os
import sys

PROG = "gateway_report.py"
ALLOWED_MODELS = {"gpt-4o-mini", "qwen2.5:14b-instruct", "yandexgpt-lite"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--gateway", required=True, help="полный журнал шлюза (jsonl)")
    ap.add_argument("--key", required=True, help="ключ обучающегося, напр. ST-001")
    ap.add_argument("--budget", type=float, default=None, help="лимит затрат на ключ")
    ap.add_argument("--out-dir", default="gateway_exports")
    args = ap.parse_args()

    recs = []
    with open(args.gateway, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            if r.get("key") == args.key:
                recs.append(r)
    if not recs:
        print(f"[{PROG}] записей по ключу {args.key} не найдено", file=sys.stderr)
        sys.exit(1)

    os.makedirs(args.out_dir, exist_ok=True)
    export_path = os.path.join(args.out_dir, f"gateway_key_{args.key}.jsonl")
    with open(export_path, "w", encoding="utf-8") as f:
        for r in recs:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")

    models = sorted({r.get("model", "?") for r in recs})
    cost = sum(r.get("cost", 0.0) for r in recs)
    tin = sum(r.get("tokens_in", 0) for r in recs)
    tout = sum(r.get("tokens_out", 0) for r in recs)
    flags = []
    bad_models = [m for m in models if m not in ALLOWED_MODELS]
    if bad_models:
        flags = f"модели вне разрешенного списка: {', '.join(bad_models)}"
    else:
        flags = "—"
    if args.budget is not None and cost > args.budget:
        flags = ("" if flags == "—" else flags + "; ") + \
            f"превышен бюджет: {cost:.4f} > {args.budget}"

    report = os.path.join(args.out_dir, f"gateway_key_{args.key}.md")
    with open(report, "w", encoding="utf-8") as f:
        f.write(f"# Журнал шлюза: ключ {args.key}\n\n")
        f.write(f"- запросов: {len(recs)}; модели: {', '.join(models)}\n")
        f.write(f"- токены: вход {tin}, выход {tout}; затраты: {cost:.4f} у.е.")
        if args.budget is not None:
            f.write(f" (лимит {args.budget})")
        f.write("\n")
        f.write(f"- интервал: {recs[0].get('ts','?')} … {recs[-1].get('ts','?')}\n")
        f.write(f"- признаки нарушений: {flags}\n")
    print(f"[{PROG}] ключ {args.key}: {len(recs)} записей; выгрузка: {export_path}; "
          f"отчет: {report}")


if __name__ == "__main__":
    main()
