#!/usr/bin/env python3
"""extract_claims.py — извлечение пар «утверждение – источник» из рукописи.

Ищет предложения, содержащие библиографические ссылки:
  Markdown (pandoc): [@key], [@key1; @key2]
  LaTeX:             \\cite{key}, \\cite{key1,key2}

Результат — JSONL: {"id", "file", "line", "claim", "refs": [...]}.

Использование (в корне репозитория):
    python $STAND/sec04/pz42/extract_claims.py paper/ --out review/claims.jsonl
"""
import argparse
import json
import os
import re
import sys

PROG = "extract_claims.py"
CITE_MD = re.compile(r"\[((?:@[\w:.\-]+[; ]*)+)\]")
CITE_TEX = re.compile(r"\\cite\{([^}]+)\}")
SENT_END = re.compile(r"(?<=[.!?])\s+")


def iter_files(paper_dir):
    for root, _dirs, files in os.walk(paper_dir):
        for fn in sorted(files):
            if fn.endswith((".md", ".tex")) and fn != "numbers.tex":
                yield os.path.join(root, fn)


def extract_keys(text):
    keys = []
    for m in CITE_MD.finditer(text):
        keys += re.findall(r"@([\w:.\-]+)", m.group(1))
    for m in CITE_TEX.finditer(text):
        keys += [k.strip() for k in m.group(1).split(",")]
    return list(dict.fromkeys(keys))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("paper", help="каталог рукописи (paper/)")
    ap.add_argument("--out", required=True, help="файл JSONL с парами")
    args = ap.parse_args()
    if not os.path.isdir(args.paper):
        print(f"[{PROG}] ОШИБКА: каталог {args.paper} не найден", file=sys.stderr)
        sys.exit(2)

    claims = []
    n = 0
    for path in iter_files(args.paper):
        rel = os.path.relpath(path, args.paper)
        with open(path, encoding="utf-8") as f:
            text = f.read()
        # нумерация строк: ищем позицию каждого предложения
        for sent in SENT_END.split(re.sub(r"\s+", " ", text)):
            keys = extract_keys(sent)
            if not keys:
                continue
            pos = text.find(sent[:40])
            line = text[:max(pos, 0)].count("\n") + 1
            n += 1
            claims.append({
                "id": f"C{n:03d}",
                "file": rel,
                "line": line,
                "claim": sent.strip(),
                "refs": keys,
            })
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        for c in claims:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    print(f"[{PROG}] извлечено утверждений со ссылками: {len(claims)} -> {args.out}")


if __name__ == "__main__":
    main()
