#!/usr/bin/env python3
"""zenodo_upload.py — загрузка архива исследования в Zenodo Sandbox.

Формирует архив репозитория по метке (git archive), проверяет метаданные
.zenodo.json и создает/обновляет черновик записи через REST API тестовой среды
sandbox.zenodo.org (DOI тестовой среды имеет префикс 10.5072).

Токен задается только переменной окружения ZENODO_SANDBOX_TOKEN и не пишется
в файлы. Для проверки стенда без сети используйте --dry-run: формируется архив,
проверяются метаданные, печатается план действий — запись не создается.

Использование (в корне репозитория):
    python $STAND/sec04/pz43/zenodo_upload.py --sandbox --tag draft-v2 \
        --metadata .zenodo.json [--publish] [--dry-run] [--out archive.zip]
"""
import argparse
import json
import os
import re
import subprocess
import sys
import urllib.request

PROG = "zenodo_upload.py"
SANDBOX_API = "https://sandbox.zenodo.org/api"
REQUIRED_META = ("title", "upload_type", "description", "creators")
SECRET_RE = re.compile(
    r"(api[_-]?key|secret|bearer|sk-[a-z0-9]{16,}|zenodo.*token)", re.I | re.S)


def api(method, url, token, data=None, raw=None):
    req = urllib.request.Request(url, method=method)
    req.add_header("Authorization", f"Bearer {token}")
    if data is not None:
        body = json.dumps(data).encode("utf-8")
        req.add_header("Content-Type", "application/json")
    elif raw is not None:
        body = raw
    else:
        body = None
    with urllib.request.urlopen(req, data=body, timeout=120) as r:
        return json.loads(r.read()) if r.length != 0 else {}


def make_archive(tag, out):
    """Архив репозитория по метке. refs/fulltext/ исключается (лицензии)."""
    try:
        subprocess.run(["git", "rev-parse", "--verify", tag],
                       check=True, capture_output=True)
    except (subprocess.CalledProcessError, FileNotFoundError):
        print(f"[{PROG}] ОШИБКА: метка {tag} не найдена или каталог не является "
              f"git-репозиторием", file=sys.stderr)
        sys.exit(2)
    with open(out, "wb") as f:
        subprocess.run(
            ["git", "archive", "--format=zip",
             "--prefix=research-%s/" % tag.replace("/", "_"), tag,
             "--", ".", ":(exclude)refs/fulltext"],
            check=True, stdout=f)
    return out


def scan_archive_listing(tag):
    """Поиск потенциальных секретов в файлах метки (контент через git show)."""
    files = subprocess.run(["git", "ls-tree", "-r", "--name-only", tag],
                           check=True, capture_output=True, text=True).stdout.splitlines()
    hits = []
    for fn in files:
        if fn.startswith("refs/fulltext/"):
            continue
        try:
            content = subprocess.run(["git", "show", f"{tag}:{fn}"],
                                     capture_output=True, timeout=30).stdout
            text = content.decode("utf-8", errors="ignore")
        except Exception:  # noqa: BLE001
            continue
        for i, line in enumerate(text.splitlines(), 1):
            if SECRET_RE.search(line):
                hits.append((fn, i, line.strip()[:100]))
    return hits


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sandbox", action="store_true",
                    help="работать с тестовой средой sandbox.zenodo.org (единственный "
                         "режим занятия; без этого флага запуск запрещен)")
    ap.add_argument("--tag", required=True, help="метка версии архива (draft-v2)")
    ap.add_argument("--metadata", default=".zenodo.json", help="файл метаданных записи")
    ap.add_argument("--publish", action="store_true", help="опубликовать запись")
    ap.add_argument("--dry-run", action="store_true",
                    help="проверка без сети: архив и метаданные, запись не создается")
    ap.add_argument("--out", default="zenodo_archive.zip")
    args = ap.parse_args()

    if not args.sandbox:
        print(f"[{PROG}] ОШИБКА: на занятии записи создаются только в тестовой среде; "
              f"добавьте --sandbox", file=sys.stderr)
        sys.exit(2)

    # 1. метаданные
    if not os.path.isfile(args.metadata):
        print(f"[{PROG}] ОШИБКА: {args.metadata} не найден", file=sys.stderr)
        sys.exit(2)
    with open(args.metadata, encoding="utf-8") as f:
        meta = json.load(f)
    missing = [k for k in REQUIRED_META if k not in meta]
    if missing:
        print(f"[{PROG}] ОШИБКА: в метаданных нет полей: {', '.join(missing)}",
              file=sys.stderr)
        sys.exit(2)

    # 2. архив по метке + проверка секретов
    archive = make_archive(args.tag, args.out)
    size = os.path.getsize(archive)
    hits = scan_archive_listing(args.tag)
    print(f"[{PROG}] архив: {archive} ({size} байт), метка {args.tag}")
    if hits:
        print(f"[{PROG}] ПРЕДУПРЕЖДЕНИЕ: возможные секреты в архиве:")
        for fn, ln, line in hits:
            print(f"  {fn}:{ln}: {line}")
        print(f"[{PROG}] загрузка отменена — устраните и повторите.")
        sys.exit(1)
    print(f"[{PROG}] проверка на секреты: чисто.")

    plan = [
        f"POST {SANDBOX_API}/deposit/depositions — создание черновика",
        f"PUT <bucket>/{os.path.basename(archive)} — загрузка архива",
        f"PUT /api/deposit/depositions/<id> — метаданные из {args.metadata}",
    ]
    if args.publish:
        plan.append("POST /api/deposit/depositions/<id>/actions/publish — публикация")

    if args.dry_run:
        print(f"[{PROG}] DRY-RUN: запись не создается. План действий:")
        for p in plan:
            print("  " + p)
        print(f"[{PROG}] метаданные: {json.dumps(meta, ensure_ascii=False)[:400]}")
        return

    token = os.environ.get("ZENODO_SANDBOX_TOKEN")
    if not token:
        print(f"[{PROG}] ОШИБКА: задайте токен в ZENODO_SANDBOX_TOKEN", file=sys.stderr)
        sys.exit(2)

    dep = api("POST", f"{SANDBOX_API}/deposit/depositions", token, data={})
    dep_id = dep["id"]
    bucket = dep["links"]["bucket"]
    print(f"[{PROG}] черновик создан: id={dep_id}")
    with open(archive, "rb") as f:
        api("PUT", f"{bucket}/{os.path.basename(archive)}", token, raw=f.read())
    print(f"[{PROG}] файл загружен")
    api("PUT", f"{SANDBOX_API}/deposit/depositions/{dep_id}", token,
        data={"metadata": meta})
    print(f"[{PROG}] метаданные установлены")
    if args.publish:
        api("POST", f"{SANDBOX_API}/deposit/depositions/{dep_id}/actions/publish", token)
        print(f"[{PROG}] запись опубликована")
    links = dep.get("links", {})
    print(f"[{PROG}] черновик: {links.get('html', 'https://sandbox.zenodo.org')}")
    print(f"[{PROG}] зарезервированный DOI: "
          f"{dep.get('metadata', {}).get('prereserve_doi', {}).get('doi', '—')}")


if __name__ == "__main__":
    main()
