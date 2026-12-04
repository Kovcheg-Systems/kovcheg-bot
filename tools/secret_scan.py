#!/usr/bin/env python3
"""Простая проверка репозитория на секреты. Без внешних зависимостей, работает локально и в CI.

Что ловит: закрытые ключи, токены GitHub/Telegram/Slack/AWS, присвоения вида password="...", публичные IPv4-адреса
(CLAUDE.md запрещает адреса серверов в коммитах), файлы ключей подписи и .env.
Чего не ловит: секреты в нестандартном виде, зашифрованные и бинарные файлы. Это страховка, а не гарантия.

Запуск:  python3 tools/secret_scan.py            проверить все отслеживаемые git файлы
         python3 tools/secret_scan.py --staged   проверить только то, что добавлено в коммит (git add)
Исключения: файл .secret-scan-allow в корне, строки вида  путь  или  путь:правило  (комментарии с #).
Найденное значение никогда не печатается целиком: только файл, строка и название правила.
Код выхода: 0 чисто, 1 есть находки, 2 ошибка запуска.
"""
from __future__ import annotations

import argparse
import ipaddress
import os
import re
import subprocess
import sys
from typing import Iterable, List, NamedTuple, Set, Tuple

MAX_BYTES = 2_000_000
ALLOW_FILE = ".secret-scan-allow"

LINE_RULES: List[Tuple[str, "re.Pattern[str]"]] = [
    ("private-key", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("github-token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{50,})\b")),
    ("telegram-token", re.compile(r"\b\d{8,10}:[A-Za-z0-9_-]{35}\b")),
    ("slack-token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("aws-key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("password-assignment",
     re.compile(r"""(?i)\b(?:password|passwd|secret|api[_-]?key|token)\b["']?\s*[:=]\s*["'][^"'\s<>{}$%]{8,}["']""")),
]
IPV4 = re.compile(r"(?<![\w.])(\d{1,3}(?:\.\d{1,3}){3})(?![\w])(?!\.\d)")
BAD_NAMES = re.compile(r"(?i)(\.keystore|\.jks|\.p12|\.pfx|(^|/)id_(rsa|ed25519|ecdsa)(\.pub)?|(^|/)\.env(\.[a-z]+)?)$")
SAFE_NAMES = re.compile(r"(?i)(\.env\.example|\.env\.sample)$")


class Finding(NamedTuple):
    path: str
    line: int
    rule: str


def _public_ip(text: str) -> bool:
    try:
        ip = ipaddress.ip_address(text)
    except ValueError:
        return False
    if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_multicast or ip.is_reserved or ip.is_unspecified:
        return False
    for doc in ("192.0.2.0/24", "198.51.100.0/24", "203.0.113.0/24"):   # адреса для документации
        if ip in ipaddress.ip_network(doc):
            return False
    return ip.version == 4


def scan_text(path: str, text: str) -> List[Finding]:
    found: List[Finding] = []
    for number, line in enumerate(text.splitlines(), 1):
        for rule, pattern in LINE_RULES:
            if pattern.search(line):
                found.append(Finding(path, number, rule))
        for match in IPV4.finditer(line):
            if _public_ip(match.group(1)):
                found.append(Finding(path, number, "public-ip"))
    return found


def scan_name(path: str) -> List[Finding]:
    if BAD_NAMES.search(path) and not SAFE_NAMES.search(path):
        return [Finding(path, 0, "forbidden-file")]
    return []


def load_allow(root: str) -> Set[Tuple[str, str]]:
    allow: Set[Tuple[str, str]] = set()
    try:
        with open(os.path.join(root, ALLOW_FILE), encoding="utf-8") as f:
            for raw in f:
                raw = raw.split("#", 1)[0].strip()
                if raw:
                    path, _, rule = raw.partition(":")
                    allow.add((path.strip(), rule.strip()))
    except FileNotFoundError:
        pass
    return allow


def allowed(finding: Finding, allow: Set[Tuple[str, str]]) -> bool:
    return (finding.path, "") in allow or (finding.path, finding.rule) in allow


def git_files(root: str, staged: bool) -> List[str]:
    cmd = ["git", "-C", root, "diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z"] if staged \
        else ["git", "-C", root, "ls-files", "-z"]
    out = subprocess.run(cmd, check=True, capture_output=True).stdout
    return [p for p in out.decode("utf-8", "replace").split("\0") if p]


def scan_files(root: str, files: Iterable[str]) -> List[Finding]:
    allow = load_allow(root)
    result: List[Finding] = []
    for rel in files:
        findings = scan_name(rel)
        full = os.path.join(root, rel)
        try:
            if os.path.getsize(full) <= MAX_BYTES:
                with open(full, "rb") as f:
                    data = f.read()
                if b"\0" not in data[:8192]:
                    findings += scan_text(rel, data.decode("utf-8", "replace"))
        except OSError:
            pass
        result += [f for f in findings if not allowed(f, allow)]
    return result


def main(argv: List[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Проверка репозитория на секреты")
    parser.add_argument("--staged", action="store_true", help="только файлы, добавленные в коммит")
    parser.add_argument("--root", default=".", help="корень репозитория")
    args = parser.parse_args(argv)
    try:
        files = git_files(args.root, args.staged)
    except (subprocess.CalledProcessError, FileNotFoundError) as e:
        print("Не удалось получить список файлов git: %s" % e, file=sys.stderr)
        return 2
    findings = scan_files(args.root, files)
    for f in findings:
        print("%s:%s: %s" % (f.path, f.line or "-", f.rule))
    if findings:
        print("Найдено: %d. Уберите секрет из файла; если это ложное срабатывание, добавьте строку в %s." % (len(findings), ALLOW_FILE),
              file=sys.stderr)
        return 1
    print("Секретов не найдено (проверено файлов: %d)." % len(files))
    return 0


if __name__ == "__main__":
    sys.exit(main())
