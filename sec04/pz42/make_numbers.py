#!/usr/bin/env python3
"""make_numbers.py — формирование файла значений рукописи (numbers.tex / numbers.yaml)
из результатов эксперимента (results/) и журнала запусков MLflow (mlruns/).

Методический принцип: числа в текст рукописи не набираются вручную — каждое значение
формируется программой, и для каждого значения известен источник (файл результатов
или идентификатор запуска MLflow). Файл значений вручную не редактируется;
недостающие значения добавляются через конфигурацию (--config).

Использование (в корне исследовательского репозитория):
    python $STAND/sec04/pz42/make_numbers.py --results results/ --mlflow \
        --out paper/numbers.tex
    python $STAND/sec04/pz42/make_numbers.py --results results/ \
        --config numbers_config.yaml --out paper/numbers.yaml

Ожидаемые входные данные (репозиторий разделов 1–3):
    results/results.json        — сводные результаты (см. README стенда);
    mlruns/<exp>/<run_id>/      — файловое хранилище MLflow (metrics/, params/).
"""
import argparse
import datetime
import json
import os
import re
import sys

PROG = "make_numbers.py"


def fail(msg):
    print(f"[{PROG}] ОШИБКА: {msg}", file=sys.stderr)
    sys.exit(2)


def warn(msg):
    print(f"[{PROG}] предупреждение: {msg}", file=sys.stderr)


def sanitize_name(key):
    """Имя макроса LaTeX / ключа YAML: только латиница и цифры, начинается с буквы."""
    name = re.sub(r"[^A-Za-z0-9]", "_", key)
    name = re.sub(r"_+", "_", name).strip("_")
    if not name or not name[0].isalpha():
        name = "V_" + name
    return name


def fmt_value(value, ndigits=4):
    """Единообразное форматирование значения."""
    if isinstance(value, bool):
        return "да" if value else "нет"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return f"{value:.{ndigits}f}".rstrip("0").rstrip(".") if value != int(value) else str(int(value))
    return str(value)


def load_results_json(results_dir):
    path = os.path.join(results_dir, "results.json")
    if not os.path.isfile(path):
        fail(f"не найден {path} — сводные результаты эксперимента обязательны")
    with open(path, encoding="utf-8") as f:
        try:
            return json.load(f)
        except json.JSONDecodeError as e:
            fail(f"{path}: ошибка разбора JSON: {e}")


def flatten(prefix, obj, out):
    """Плоское представление вложенного словаря: dataset.n_train -> value."""
    for k, v in obj.items():
        key = f"{prefix}.{k}" if prefix else str(k)
        if isinstance(v, dict):
            flatten(key, v, out)
        elif isinstance(v, list):
            out[key] = ", ".join(fmt_value(x) for x in v)
        else:
            out[key] = v


def collect_from_results(results_dir):
    """Значения из results/results.json с указанием источника."""
    data = load_results_json(results_dir)
    flat = {}
    flatten("", data, flat)
    src = os.path.join(results_dir, "results.json")
    return [(k, v, src) for k, v in flat.items()]


def collect_from_mlflow(mlruns_dir="mlruns"):
    """Сводные значения из файлового хранилища MLflow: среднее/мин/макс по метрикам."""
    if not os.path.isdir(mlruns_dir):
        warn(f"каталог {mlruns_dir} не найден — значения MLflow пропущены")
        return []
    runs = []
    for exp in sorted(os.listdir(mlruns_dir)):
        exp_dir = os.path.join(mlruns_dir, exp)
        if not os.path.isdir(exp_dir) or exp == "0":
            continue
        for run_id in sorted(os.listdir(exp_dir)):
            metrics_dir = os.path.join(exp_dir, run_id, "metrics")
            if not os.path.isdir(metrics_dir):
                continue
            metrics = {}
            for mfile in sorted(os.listdir(metrics_dir)):
                vals = []
                with open(os.path.join(metrics_dir, mfile), encoding="utf-8") as f:
                    for line in f:
                        parts = line.split()
                        if len(parts) >= 2:
                            try:
                                vals.append(float(parts[1]))
                            except ValueError:
                                pass
                if vals:
                    metrics[mfile] = vals[-1]  # последнее значение метрики
            runs.append((run_id, metrics))
    if not runs:
        warn(f"в {mlruns_dir} не найдено запусков с метриками")
        return []
    # агрегаты по метрикам с одинаковыми именами
    agg = {}
    for _, metrics in runs:
        for name, val in metrics.items():
            agg.setdefault(name, []).append(val)
    out = []
    for name, vals in sorted(agg.items()):
        base = f"mlflow.{name}"
        src = f"MLflow: метрика {name}, запуски: " + ", ".join(r for r, m in runs if name in m)
        out.append((f"{base}.mean", sum(vals) / len(vals), src))
        out.append((f"{base}.min", min(vals), src))
        out.append((f"{base}.max", max(vals), src))
    out.append(("mlflow.n_runs", len(runs),
                "MLflow: число запусков в " + mlruns_dir))
    out.append(("mlflow.run_ids", ", ".join(r for r, _ in runs),
                "MLflow: идентификаторы запусков"))
    return out


def load_config(path):
    """Дополнительные значения из конфигурации (YAML-подмножество 'ключ: значение'
    или JSON). Каждое значение должно сопровождаться источником: блок
    'sources: {ключ: где_взято}'."""
    if not path:
        return []
    if not os.path.isfile(path):
        fail(f"конфигурация {path} не найдена")
    with open(path, encoding="utf-8") as f:
        text = f.read()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        data = {}
        section = None
        values, sources = {}, {}
        for line in text.splitlines():
            line = line.split("#", 1)[0].rstrip()
            if not line.strip():
                continue
            if not line.startswith((" ", "\t")) and line.rstrip().endswith(":"):
                section = line.strip()[:-1]
                continue
            m = re.match(r"\s*([A-Za-z0-9_.\-]+)\s*:\s*(.+)$", line)
            if not m:
                continue
            key, val = m.group(1), m.group(2).strip().strip('"').strip("'")
            if section == "sources":
                sources[key] = val
            else:
                values[key] = val
        data = {"values": values, "sources": sources}
    values = data.get("values", data)
    sources = data.get("sources", {})
    out = []
    for k, v in values.items():
        if isinstance(v, (int, float)):
            out.append((k, v, sources.get(k) or f"конфигурация {path} (источник не указан!)"))
        else:
            out.append((k, str(v), sources.get(k) or f"конфигурация {path} (источник не указан!)"))
        if k not in sources:
            warn(f"значение '{k}' из конфигурации не имеет источника — добавьте в раздел sources")
    return out


def write_tex(entries, out_path):
    lines = [
        "% numbers.tex — СФОРМИРОВАН АВТОМАТИЧЕСКИ, вручную не редактируется.",
        f"% Программа: {PROG}; дата: {datetime.date.today().isoformat()}",
        "% Дополнение значений — через конфигурацию make_numbers.py.",
        "",
    ]
    used = set()
    for key, value, src in entries:
        name = sanitize_name(key)
        base = name
        i = 2
        while name in used:
            name = f"{base}{i}"
            i += 1
        used.add(name)
        lines.append(f"% источник: {src}")
        lines.append(f"\\newcommand{{\\{name}}}{{{fmt_value(value)}\\xspace}}")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return len(used)


def write_yaml(entries, out_path):
    lines = [
        "# numbers.yaml — СФОРМИРОВАН АВТОМАТИЧЕСКИ, вручную не редактируется.",
        f"# Программа: {PROG}; дата: {datetime.date.today().isoformat()}",
    ]
    for key, value, src in entries:
        name = sanitize_name(key)
        lines.append(f"{name}:")
        lines.append(f"  value: {json.dumps(fmt_value(value), ensure_ascii=False)}")
        lines.append(f"  source: {json.dumps(src, ensure_ascii=False)}")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return len(entries)


def main():
    ap = argparse.ArgumentParser(description="Формирование файла значений рукописи из results/ и MLflow")
    ap.add_argument("--results", default="results/", help="каталог результатов (default: results/)")
    ap.add_argument("--mlflow", action="store_true", help="добавить агрегаты из mlruns/")
    ap.add_argument("--mlruns", default="mlruns", help="каталог MLflow (default: mlruns)")
    ap.add_argument("--config", help="конфигурация дополнительных значений (YAML/JSON)")
    ap.add_argument("--out", required=True, help="paper/numbers.tex или paper/numbers.yaml")
    args = ap.parse_args()

    entries = collect_from_results(args.results)
    if args.mlflow:
        entries += collect_from_mlflow(args.mlruns)
    entries += load_config(args.config)

    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    if args.out.endswith(".tex"):
        n = write_tex(entries, args.out)
    else:
        n = write_yaml(entries, args.out)
    print(f"[{PROG}] сформировано значений: {n}; файл: {args.out}")


if __name__ == "__main__":
    main()
