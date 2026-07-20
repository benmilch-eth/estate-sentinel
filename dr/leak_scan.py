#!/usr/bin/env python3
"""leak_scan.py — a standalone, reusable secret scanner.

Two modes of detection:
  1) PATTERN scan  — well-known secret shapes (private-key blocks, AWS keys, Slack
     tokens, OpenAI-style `sk-...`, generic long high-entropy tokens).
  2) VALUE scan    — if you pass --env, it reads the real secret VALUES from that file
     and looks for any of them appearing where they shouldn't (the classic
     "an API key ended up in a log" failure mode).

It never prints a secret value — only WHERE a match was found and which rule fired.
Use it as a CI gate, a pre-push hook, or the abort-check inside git_backup.py.

  python dr/leak_scan.py path/to/dir
  python dr/leak_scan.py --env .env  path/to/logs path/to/code
  # exit code 0 = clean, 2 = findings
"""
import os
import re
import sys
import math
import argparse

PATTERNS = {
    "private-key-block": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "aws-access-key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "slack-token": re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{10,}\b"),
    "openai-style-key": re.compile(r"\bsk-[a-zA-Z0-9]{20,}\b"),
    "google-api-key": re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}\b"),
    "generic-bearer": re.compile(r"(?i)\bbearer\s+[a-z0-9_\-\.=]{20,}\b"),
}
TEXT_EXT = (".py", ".js", ".mjs", ".sh", ".yml", ".yaml", ".json", ".jsonl",
            ".log", ".md", ".txt", ".env", ".cfg", ".conf", ".ini", ".toml", ".html", ".css", ".sql")
SKIP_DIRS = {".git", "__pycache__", ".venv", "node_modules", "state"}


def _entropy(s):
    if not s:
        return 0.0
    from collections import Counter
    n = len(s)
    return -sum((c / n) * math.log2(c / n) for c in Counter(s).values())


def _secret_values(env_path):
    """Read secret-looking values from a dotenv file. Only KEY/TOKEN/SECRET/PASSWORD names,
    and only values that actually look like secrets (long, no spaces/paths)."""
    vals = {}
    try:
        for ln in open(env_path):
            ln = ln.strip()
            if not ln or ln.startswith("#") or "=" not in ln:
                continue
            k, v = ln.split("=", 1)
            k, v = k.strip(), v.strip().strip('"').strip("'")
            if not re.search(r"(KEY|TOKEN|SECRET|PASSWORD|PWD|PAT|CREDENTIAL)", k, re.I):
                continue
            if len(v) < 16 or "/" in v or " " in v or v.endswith(TEXT_EXT):
                continue
            if re.fullmatch(r"[A-Za-z0-9_\-\.:+=]{16,}", v):
                vals[k] = v
    except Exception:
        pass
    return vals


def _walk(roots):
    for root in roots:
        if os.path.isfile(root):
            yield root
            continue
        for dp, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
            for fn in files:
                if fn.lower().endswith(TEXT_EXT):
                    yield os.path.join(dp, fn)


def scan(roots, env_path=None, entropy_threshold=4.6):
    values = _secret_values(env_path) if env_path else {}
    findings = []
    for path in _walk(roots):
        try:
            txt = open(path, "r", errors="replace").read()
        except Exception:
            continue
        if os.path.basename(path) == os.path.basename(__file__):
            continue  # this file holds the patterns by design
        for rule, rx in PATTERNS.items():
            if rx.search(txt):
                findings.append((rule, path))
        for name, val in values.items():
            if val in txt:
                findings.append((f"env-value:{name}", path))
        # high-entropy long tokens in assignment-ish contexts
        for m in re.finditer(r"[=:]\s*['\"]?([A-Za-z0-9_\-]{32,})['\"]?", txt):
            tok = m.group(1)
            if _entropy(tok) >= entropy_threshold and not tok.isdigit():
                findings.append(("high-entropy-token", path))
                break
    # dedup
    return sorted(set(findings))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("roots", nargs="+", help="files or dirs to scan")
    ap.add_argument("--env", help="dotenv file whose VALUES must not appear in roots")
    args = ap.parse_args()
    findings = scan(args.roots, args.env)
    if not findings:
        print(f"CLEAN — no secrets found in {', '.join(args.roots)}")
        return 0
    print(f"FINDINGS ({len(findings)}) — review before publishing:")
    for rule, path in findings:
        print(f"  [{rule}] {path}")
    return 2


if __name__ == "__main__":
    sys.exit(main())
