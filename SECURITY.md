# Security

## Reporting

Found a vulnerability? Open a GitHub issue for non-sensitive reports, or email the address on
the repo owner's profile for anything sensitive. This is an opinionated single-maintainer project;
please be patient.

## The leak-scan philosophy

The failure this project is paranoid about is **a secret ending up somewhere it shouldn't** — a
key printed into a log, a token committed to a backup. Two defenses ship here:

1. **`dr/leak_scan.py`** — a standalone scanner. It matches well-known secret shapes (private-key
   blocks, AWS/Slack/OpenAI-style tokens), flags high-entropy tokens, and — given your real `.env`
   — checks whether any actual secret **value** appears in the files you point it at. It never
   prints a value, only where a match was found. Use it as a pre-push hook or CI gate.

2. **`dr/git_backup.py` aborts on leak.** The backup runs the scanner over the staged tree and
   **refuses to commit or push** if anything matches. A backup that leaks is worse than no backup.

## What never leaves the box in plaintext

- `secrets_backup.py` encrypts with gpg AES256 and verifies the blob decrypts before trusting it.
  Plaintext secrets are never written to disk.
- `.gitignore` excludes `.env`, `config.yml`, and all runtime state by default.
- `git_backup.py` excludes secret/data directories by name and skips files whose names look
  sensitive (`.env`, `.pem`, `.key`, `*secret*`, `*token*`, …).

## Auto-remediation guardrails

Remediation can only: prune **log** files, and restart services **on your allowlist**. It cannot
touch data, databases, or nodes — the allowlist is enforced in code. Every action is logged and
included in the alert email.
