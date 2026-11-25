#!/usr/bin/env python3
"""check_support.py — оценка соответствия утверждений источникам.

Для каждой пары «утверждение – источник» из claims.jsonl выставляет оценку:
supports / partial / contradicts / not_supported / insufficient — и приводит
цитату из источника. Оценку выполняет локальная модель (профиль local);
если локальная модель не настроена, используется лексическая эвристика
(режим помечается в отчете, все такие оценки подлежат проверке исследователем).

Источники берутся из refs/fulltext/<ключ>.md|txt (каталог исключен из Git).

Настройка локальной модели (OpenAI-совместимый интерфейс):
    export LOCAL_MODEL_URL="http://127.0.0.1:11434/v1"   # ollama / vllm / llama.cpp
    export LOCAL_MODEL_NAME="qwen2.5:14b-instruct"
    export LOCAL_MODEL_API_KEY=""                        # если требуется

Использование (в корне репозитория):
    python $STAND/sec04/pz42/check_support.py review/claims.jsonl \
        --profile local --fulltext refs/fulltext --out review/support.md
"""
import argparse
import json
import os
import re
import sys
import urllib.request

PROG = "check_support.py"
VERDICTS = ("supports", "partial", "contradicts", "not_supported", "insufficient")


def call_local_model(prompt):
    """Вызов локальной модели через OpenAI-совместимый API. None — недоступна."""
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
    except Exception as e:  # noqa: BLE001 — модель недоступна, переходим к эвристике
        print(f"[{PROG}] локальная модель недоступна ({e}); используется эвристика",
              file=sys.stderr)
        return None


def clean_claim(text):
    """Убрать из утверждения ссылки [@key], \\cite{...} и комментарии."""
    text = re.sub(r"<!--.*?-->", " ", text)
    text = re.sub(r"\[@[^\]]*\]", " ", text)
    text = re.sub(r"\\cite[a-zA-Z]*\{[^}]*\}", " ", text)
    return text


def tokenize(text):
    return set(re.findall(r"[a-zа-яё0-9]{4,}", clean_claim(text).lower()))


def overlap(toks_a, toks_b):
    """Доля общих значимых слов; словоформы совпадают по общему префиксу >= 6."""
    if not toks_a or not toks_b:
        return 0.0
    common = 0
    for a in toks_a:
        for b in toks_b:
            if a == b or (len(a) >= 6 and len(b) >= 6 and a[:6] == b[:6]):
                common += 1
                break
    return common / max(len(toks_a), 1)


def find_source(fulltext_dir, key):
    for ext in (".md", ".txt"):
        p = os.path.join(fulltext_dir, key + ext)
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as f:
                return f.read()
    return None


def best_quote(source, claim, width=240):
    sents = re.split(r"(?<=[.!?])\s+", source)
    ct = tokenize(claim)
    best, score = "", 0.0
    for s in sents:
        st = tokenize(s)
        if not st:
            continue
        sc = overlap(ct, st)
        if sc > score:
            best, score = s, sc
    return best.strip()[:width], score


def heuristic(claim, source):
    """Лексическая оценка: доля общих значимых слов утверждения и лучшей цитаты."""
    if source is None:
        return "insufficient", "полный текст недоступен (нет в refs/fulltext/)", 0.0
    quote, score = best_quote(source, claim)
    if score >= 0.30:
        return "supports", quote, score
    if score >= 0.12:
        return "partial", quote, score
    return "not_supported", quote or "(пересечений не найдено)", score


PROMPT_TMPL = """Ты проверяешь соответствие утверждения научной рукописи источнику.
Утверждение: {claim}
Фрагмент источника [{key}]: {quote}

Ответь строго в формате:
ОЦЕНКА: supports|partial|contradicts|not_supported|insufficient
ЦИТАТА: <дословная цитата из источника, подтверждающая оценку>
Основание: одно предложение."""


def evaluate(claim, key, fulltext_dir, use_model):
    source = find_source(fulltext_dir, key)
    if source is None:
        return "insufficient", "полный текст недоступен (нет в refs/fulltext/)", "heuristic"
    quote, _ = best_quote(source, claim)
    if use_model:
        ans = call_local_model(PROMPT_TMPL.format(claim=claim, key=key, quote=quote))
        if ans:
            m = re.search(r"ОЦЕНКА:\s*(\w+)", ans)
            q = re.search(r"ЦИТАТА:\s*(.+)", ans)
            verdict = m.group(1) if m and m.group(1) in VERDICTS else "insufficient"
            return verdict, (q.group(1).strip() if q else quote), "local-model"
    verdict, quote, _ = heuristic(claim, source)
    return verdict, quote, "heuristic"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("claims", help="review/claims.jsonl")
    ap.add_argument("--profile", default="local",
                    help="профиль модели; для check_support допустим только local")
    ap.add_argument("--fulltext", default="refs/fulltext", help="каталог полных текстов")
    ap.add_argument("--out", required=True, help="review/support.md")
    args = ap.parse_args()
    if args.profile != "local":
        print(f"[{PROG}] ОШИБКА: проверка соответствия выполняется только локальной "
              f"моделью (--profile local), указан: {args.profile}", file=sys.stderr)
        sys.exit(2)

    use_model = bool(os.environ.get("LOCAL_MODEL_URL") and os.environ.get("LOCAL_MODEL_NAME"))
    mode = "локальная модель " + os.environ.get("LOCAL_MODEL_NAME", "") if use_model \
        else "ЛЕКСИЧЕСКАЯ ЭВРИСТИКА (локальная модель не настроена)"

    rows = []
    with open(args.claims, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            c = json.loads(line)
            for key in c["refs"]:
                verdict, quote, engine = evaluate(c["claim"], key, args.fulltext, use_model)
                rows.append((c["id"], c["file"], key, c["claim"], verdict, quote, engine))

    counts = {v: 0 for v in VERDICTS}
    for r in rows:
        counts[r[4]] += 1
    os.makedirs(os.path.dirname(os.path.abspath(args.out)), exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write("# Проверка соответствия утверждений источникам\n\n")
        f.write(f"Оценки выставлены: {mode}. Исследователь проверяет все пары с оценками,\n")
        f.write("отличными от supports, и не менее 20 % пар supports; решение — в последнем столбце.\n\n")
        f.write("| № | Ключ | Оценка | Цитата из источника | Решение исследователя |\n")
        f.write("|---|---|---|---|---|\n")
        for cid, _file, key, _claim, verdict, quote, _eng in rows:
            q = quote.replace("|", "\\|").replace("\n", " ")[:200]
            f.write(f"| {cid} | {key} | {verdict} | {q} |  |\n")
        f.write("\n## Утверждения (контекст)\n\n")
        with open(args.claims, encoding="utf-8") as fc:
            for line in fc:
                c = json.loads(line)
                f.write(f"- **{c['id']}** ({c['file']}:{c['line']}): {c['claim']}\n")
    print(f"[{PROG}] пар: {len(rows)}; " + ", ".join(f"{k}: {v}" for k, v in counts.items()))
    print(f"[{PROG}] отчет: {args.out}")


if __name__ == "__main__":
    main()
