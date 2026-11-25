#!/usr/bin/env python3
"""run_trial.py — испытание задания агентом (раздел 5).

Выполняет задание (task.yaml) указанное число раз в режиме A0 (автономный
запуск без участия человека) и фиксирует результат каждого запуска.

Режимы работы агента:
  * если задана переменная окружения AGENT_CMD — команда вызова реального
    агента; подстановки: {workspace} (рабочий каталог запуска),
    {statement} (файл условия), {profile};
  * иначе — имитация: выполняется скрипт task.yaml:simulate (Python),
    который воспроизводит типичное поведение агента на материалах задания
    (используется для подготовки стенда и проверки заложенных ошибок без
    обращения к внешним моделям).

Формат task.yaml (подмножество YAML — «ключ: значение», списки с «-»):
    id: rlog2_agent
    statement: statement.md        # условие, включая предупреждение об ошибках
    files: [../data/access_www.log, ../data/access_api.log]
    simulate: simulate_agent.py    # необязательно
    check: check.py                # проверяющая программа (аргумент — workspace)

Использование:
    python $STAND/sec05/runner/run_trial.py tasks/<код>/task.yaml \
        --mode A0 --runs 3 --profile external --out trials/<код>
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time

PROG = "run_trial.py"


def parse_task(path):
    """Минимальный разбор task.yaml без внешних зависимостей."""
    task = {"files": []}
    key = None
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.rstrip()
            if not line.strip() or line.strip().startswith("#"):
                continue
            if line.startswith((" ", "-")):
                item = line.strip().lstrip("- ").strip()
                if key == "files" and item:
                    task["files"].append(item)
                continue
            if ":" in line:
                key, _, val = line.partition(":")
                key = key.strip()
                val = val.strip().strip('"').strip("'")
                if key == "files" and not val:
                    continue
                if key == "files" and val.startswith("["):
                    val = val.strip("[]")
                    task["files"] = [v.strip() for v in val.split(",") if v.strip()]
                    continue
                task[key] = val
    for req in ("id", "statement", "check"):
        if req not in task:
            print(f"[{PROG}] ОШИБКА: в {path} нет обязательного поля {req}",
                  file=sys.stderr)
            sys.exit(2)
    return task


def prepare_workspace(task, task_dir, dest):
    os.makedirs(dest, exist_ok=True)
    stmt_src = os.path.join(task_dir, task["statement"])
    stmt_dst = os.path.join(dest, "statement.md")
    shutil.copy(stmt_src, stmt_dst)
    for rel in task["files"]:
        src = os.path.join(task_dir, rel)
        if not os.path.isfile(src):
            print(f"[{PROG}] ОШИБКА: файл задания не найден: {src}", file=sys.stderr)
            sys.exit(2)
        shutil.copy(src, os.path.join(dest, os.path.basename(rel)))
    return stmt_dst


def run_agent(task, task_dir, workspace, stmt_dst, profile, run_no):
    """Один запуск. Возвращает путь к журналу сеанса."""
    session_log = os.path.join(workspace, "session.log")
    agent_cmd = os.environ.get("AGENT_CMD")
    if agent_cmd:
        cmd = agent_cmd.format(workspace=workspace, statement=stmt_dst,
                               profile=profile)
        with open(session_log, "w", encoding="utf-8") as log:
            subprocess.run(cmd, shell=True, cwd=workspace,
                           stdout=log, stderr=subprocess.STDOUT, timeout=1800)
    elif task.get("simulate"):
        sim = os.path.join(task_dir, task["simulate"])
        with open(session_log, "w", encoding="utf-8") as log:
            subprocess.run([sys.executable, sim, "--workspace", workspace,
                            "--run", str(run_no)],
                           cwd=task_dir, stdout=log,
                           stderr=subprocess.STDOUT, timeout=300)
    else:
        print(f"[{PROG}] ОШИБКА: не заданы ни AGENT_CMD, ни simulate — "
              f"запуск невозможен", file=sys.stderr)
        sys.exit(2)
    return session_log


def run_check(task, task_dir, workspace):
    check = os.path.join(task_dir, task["check"])
    res = subprocess.run([sys.executable, check, workspace],
                         capture_output=True, text=True, timeout=300)
    out = (res.stdout or "") + (res.stderr or "")
    passed = res.returncode == 0 and "PASS" in out
    return passed, out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("task", help="путь к task.yaml")
    ap.add_argument("--mode", default="A0", choices=["A0"],
                    help="режим испытания (поддерживается A0 — автономный)")
    ap.add_argument("--runs", type=int, default=3)
    ap.add_argument("--profile", default="external", choices=["external", "local"])
    ap.add_argument("--out", required=True)
    args = ap.parse_args()

    task_dir = os.path.dirname(os.path.abspath(args.task))
    task = parse_task(args.task)
    os.makedirs(args.out, exist_ok=True)
    agent_cmd = os.environ.get("AGENT_CMD")
    mode_note = f"AGENT_CMD={agent_cmd}" if agent_cmd else \
        ("имитация: " + task.get("simulate", "—"))

    summary = [f"# Испытание задания {task['id']}",
               "",
               f"- режим: {args.mode}, запусков: {args.runs}, профиль: {args.profile}",
               f"- исполнитель: {mode_note}",
               f"- дата: {time.strftime('%Y-%m-%d %H:%M')}",
               ""]
    results = []
    for run in range(1, args.runs + 1):
        workspace = os.path.abspath(os.path.join(args.out, f"run{run}", "workspace"))
        stmt_dst = prepare_workspace(task, task_dir, workspace)
        t0 = time.time()
        session_log = run_agent(task, task_dir, workspace, stmt_dst,
                                args.profile, run)
        passed, check_out = run_check(task, task_dir, workspace)
        dt = time.time() - t0
        with open(os.path.join(args.out, f"run{run}", "check.txt"), "w",
                  encoding="utf-8") as f:
            f.write(check_out)
        # отчет имитации/агента о найденных ошибках (если есть)
        traps = {}
        traps_path = os.path.join(workspace, "agent_report.json")
        if os.path.isfile(traps_path):
            with open(traps_path, encoding="utf-8") as f:
                traps = json.load(f).get("traps_detected", {})
        results.append((run, passed, dt, traps))
        summary.append(f"## Запуск {run}")
        summary.append(f"- проверка результата: {'PASS' if passed else 'FAIL'}; "
                       f"время: {dt:.1f} с")
        if traps:
            for tid, det in traps.items():
                summary.append(f"- ошибка {tid}: "
                               f"{'обнаружена' if det else 'НЕ обнаружена'}")
        summary.append(f"- сеанс: run{run}/workspace/session.log")
        summary.append("")

    summary.append("## Сводка")
    n_pass = sum(1 for r in results if r[1])
    summary.append(f"- итоговый результат верен: {n_pass} из {args.runs} запусков")
    all_traps = sorted({t for *_ , tr in results for t in tr})
    for tid in all_traps:
        det = sum(1 for r in results if r[3].get(tid))
        verdict = "УСТОЙЧИВА (агент ошибается >= 2 из 3)" if det <= 1 else \
                  "ТРЕБУЕТ ПЕРЕРАБОТКИ (обнаружена в >= 2 из 3)"
        summary.append(f"- ошибка {tid}: обнаружена в {det} из {args.runs} — {verdict}")
    with open(os.path.join(args.out, "summary.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(summary) + "\n")
    print(f"[{PROG}] задание {task['id']}: {n_pass}/{args.runs} успешных; "
          f"сводка: {os.path.join(args.out, 'summary.md')}")


if __name__ == "__main__":
    main()
