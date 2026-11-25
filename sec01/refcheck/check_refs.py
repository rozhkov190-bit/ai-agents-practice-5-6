#!/usr/bin/env python3
"""check_refs.py — проверка библиографических ссылок рукописи (раздел 1, refcheck).

Проверяет:
  * все ключи, использованные в рукописи, присутствуют в references.bib (not_found);
  * каждая запись имеет обязательные поля (author, title, year + doi/url);
  * статус проверки записи: verified / manual (с отметкой) / id_mismatch / not_found —
    из файла статусов refs/refs_status.yaml (формируется на этапе проверки раздела 1);
  * при --online — дополнительная сверка DOI с Crossref (api.crossref.org);
    при недоступности сети запись помечается offline_not_checked, а не verified.

Использование (в корне репозитория):
    python $STAND/sec01/refcheck/check_refs.py refs/references.bib \
        --review paper/ --out refs/refcheck/paper
Код возврата: 0 — все ссылки в порядке; 1 — есть проблемы.
"""
import argparse
import json
import os
import re
import sys
import urllib.request

PROG = "check_refs.py"
CITE_MD = re.compile(r"\[((?:@[\w:.\-]+[; ]*)+)\]")
CITE_TEX = re.compile(r"\\cite[a-zA-Z]*\{([^}]+)\}")
ENTRY_RE = re.compile(r"@\w+\s*\{\s*([^,\s]+)\s*,(.*?)(?=\n@|\Z)", re.S)
FIELD_RE = re.compile(r"(\w+)\s*=\s*[\{\"](.+?)[\}\"]\s*,?\s*\n")
OK_STATUSES = ("verified", "manual")


def parse_bib(path):
    with open(path, encoding="utf-8") as f:
        text = f.read()
    entries = {}
    for m in ENTRY_RE.finditer(text):
        key, body = m.group(1).strip(), m.group(2)
        fields = {fm.group(1).lower(): fm.group(2).strip() for fm in FIELD_RE.finditer(body + "\n")}
        entries[key] = fields
    return entries


def used_keys(review_dir):
    keys = {}
    for root, _d, files in os.walk(review_dir):
        for fn in sorted(files):
            if not fn.endswith((".md", ".tex")) or fn == "numbers.tex":
                continue
            p = os.path.join(root, fn)
            with open(p, encoding="utf-8") as f:
                text = f.read()
            found = []
            for m in CITE_MD.finditer(text):
                found += re.findall(r"@([\w:.\-]+)", m.group(1))
            for m in CITE_TEX.finditer(text):
                found += [k.strip() for k in m.group(1).split(",")]
            for k in found:
                keys.setdefault(k, []).append(os.path.relpath(p, review_dir))
    return keys


def load_status(path):
    if not path or not os.path.isfile(path):
        return {}
    status = {}
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.split("#", 1)[0].strip()
            m = re.match(r"([\w:.\-]+)\s*:\s*(\w+)(.*)", line)
            if m:
                status[m.group(1)] = (m.group(2), m.group(3).strip())
    return status


def check_crossref(doi):
    url = f"https://api.crossref.org/works/{doi}"
    try:
        with urllib.request.urlopen(url, timeout=15) as r:
            data = json.loads(r.read())
        title = data["message"].get("title", [""])[0]
        return True, title
    except Exception as e:  # noqa: BLE001
        return False, str(e)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("bib", help="refs/references.bib")
    ap.add_argument("--review", required=True, help="каталог рукописи (paper/)")
    ap.add_argument("--out", required=True, help="каталог отчета, напр. refs/refcheck/paper")
    ap.add_argument("--status", default="refs/refs_status.yaml",
                    help="файл статусов проверки (ключ: статус [отметка])")
    ap.add_argument("--online", action="store_true", help="сверка DOI с Crossref")
    args = ap.parse_args()

    if not os.path.isfile(args.bib):
        print(f"[{PROG}] ОШИБКА: {args.bib} не найден", file=sys.stderr)
        sys.exit(2)
    entries = parse_bib(args.bib)
    keys = used_keys(args.review)
    statuses = load_status(args.status)

    problems = []
    report = ["# Отчет проверки библиографических ссылок", ""]
    report.append(f"Библиография: {args.bib} ({len(entries)} записей); "
                  f"рукопись: {args.review} ({len(keys)} ключей).")
    report.append("")
    report.append("| Ключ | В библиографии | Поля | Статус | Проверка DOI |")
    report.append("|---|---|---|---|---|")
    for key in sorted(keys):
        in_bib = key in entries
        if not in_bib:
            report.append(f"| {key} | not_found | — | — | — |")
            problems.append((key, "not_found", "ключа нет в references.bib"))
            continue
        f = entries[key]
        missing = [x for x in ("author", "title", "year") if x not in f]
        if not ("doi" in f or "url" in f):
            missing.append("doi/url")
        fields_note = "ok" if not missing else "нет: " + ", ".join(missing)
        st, note = statuses.get(key, ("не задан", ""))
        if st not in OK_STATUSES:
            problems.append((key, st, note or "статус не verified/manual"))
        doi_note = "—"
        if args.online and "doi" in f:
            ok, info = check_crossref(f["doi"])
            if ok:
                # грубая сверка заголовка
                t_bib = re.sub(r"\W+", "", f.get("title", "").lower())[:30]
                t_cr = re.sub(r"\W+", "", info.lower())[:30]
                if t_bib and t_bib not in t_cr:
                    doi_note = f"id_mismatch: Crossref: «{info[:60]}»"
                    problems.append((key, "id_mismatch", f"DOI ведет на «{info[:80]}»"))
                else:
                    doi_note = "doi совпадает"
            else:
                doi_note = "offline_not_checked"
        report.append(f"| {key} | ok | {fields_note} | {st} {note} | {doi_note} |")
        if missing:
            problems.append((key, "incomplete", "нет полей: " + ", ".join(missing)))

    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, "report.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(report) + "\n")
    keys_json = {k: v for k, v in sorted(keys.items())}
    with open(os.path.join(args.out, "used_keys.json"), "w", encoding="utf-8") as f:
        json.dump(keys_json, f, ensure_ascii=False, indent=2)

    print(f"[{PROG}] ключей в рукописи: {len(keys)}; отчет: {args.out}/report.md")
    if problems:
        print(f"[{PROG}] ПРОБЛЕМЫ ({len(problems)}):")
        for key, st, note in problems:
            print(f"  {key}: {st} — {note}")
        sys.exit(1)
    print(f"[{PROG}] все ссылки присутствуют и имеют допустимый статус.")


if __name__ == "__main__":
    main()
