#!/usr/bin/env python3
"""check_numbers.py — поиск в рукописи чисел, отсутствующих в файле значений.

Числа, сформированные из файла значений (\\Макрос в LaTeX, {{numbers.ключ}} в
Markdown), пропускаются. Любое другое число должно быть обосновано пометкой
в той же строке:
  LaTeX:    % число обосновано: <основание>     (например: год, номер пункта)
  Markdown: <!-- число обосновано: <основание> -->

Из проверки исключаются: файл значений, journal_rules.md, раздел списка
литературы, библиографические ключи [@key] / \\cite{...}, DOI и URL,
идентификаторы с буквами (qwen2.5:14b, emnlp-main.609 и т.п.).

Использование (в корне репозитория):
    python $STAND/sec04/pz42/check_numbers.py paper/
Код возврата: 0 — необоснованных чисел нет; 1 — есть необоснованные числа.
"""
import os
import re
import sys

PROG = "check_numbers.py"

NUM_RE = re.compile(r"\d+(?:[.,]\d+)?%?")
MACRO_RE = re.compile(r"\\[A-Za-z_]+")
MDNUM_RE = re.compile(r"\{\{\s*numbers\.[A-Za-z0-9_.]+\s*\}\}")
CITE_MD = re.compile(r"\[@[^\]]*\]")
CITE_TEX = re.compile(r"\\cite[a-zA-Z]*\{[^}]*\}")
DOI_URL = re.compile(r"(10\.\d{4,}/\S+|https?://\S+|doi:\s*\S+)", re.I)
IDENT = re.compile(r"[A-Za-zА-Яа-яЁё][\w.:\-]*\d[\w.:\-]*|\d[\w.:\-]*[A-Za-zА-Яа-яЁё][\w.:\-]*")
REFS_HEAD = re.compile(r"^(#+\s*)?(Список литературы|References|Литература)\s*$",
                       re.I)
SKIP_FILES = {"numbers.tex", "numbers.yaml", "journal_rules.md"}
TEX_JUST = "% число обосновано"
MD_JUST = "число обосновано"


def iter_paper_files(paper_dir):
    for root, _dirs, files in os.walk(paper_dir):
        for fn in sorted(files):
            if fn.endswith((".md", ".tex")) and fn not in SKIP_FILES:
                yield os.path.join(root, fn)


def check_line(line, rel, lineno, problems, justified):
    has_just = (TEX_JUST in line) or (MD_JUST in line)
    # из проверяемого текста убираем комментарии
    text = re.split(r"(?<!\\)%|<!--", line)[0]
    for rx in (MDNUM_RE, MACRO_RE, CITE_MD, CITE_TEX, DOI_URL, IDENT):
        text = rx.sub(" ", text)
    for m in NUM_RE.finditer(text):
        token = m.group(0)
        if has_just:
            justified.append((rel, lineno, token))
        else:
            problems.append((rel, lineno, token, line.strip()[:120]))


def main():
    paper_dir = sys.argv[1] if len(sys.argv) > 1 else "paper/"
    if not os.path.isdir(paper_dir):
        print(f"[{PROG}] ОШИБКА: каталог {paper_dir} не найден", file=sys.stderr)
        sys.exit(2)
    problems, justified = [], []
    for path in iter_paper_files(paper_dir):
        rel = os.path.relpath(path, paper_dir)
        in_refs = False
        with open(path, encoding="utf-8") as f:
            for i, line in enumerate(f, 1):
                if REFS_HEAD.match(line.strip()) or line.strip().startswith(
                        ("\\bibliography", "\\printbibliography")):
                    in_refs = True
                if in_refs:
                    continue
                check_line(line, rel, i, problems, justified)
    print(f"[{PROG}] обоснованных чисел с пометкой: {len(justified)}")
    if not problems:
        print(f"[{PROG}] необоснованных чисел не найдено — проверка пройдена.")
        sys.exit(0)
    print(f"[{PROG}] НЕОБОСНОВАННЫЕ ЧИСЛА ({len(problems)}):")
    for rel, lineno, token, ctx in problems:
        print(f"  {rel}:{lineno}: «{token}» — {ctx}")
    print("Каждое число замените ссылкой на файл значений или добавьте в той же строке")
    print("пометку «число обосновано: <основание>» (комментарием).")
    sys.exit(1)


if __name__ == "__main__":
    main()
