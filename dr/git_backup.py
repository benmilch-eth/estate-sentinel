#!/usr/bin/env python3
"""git_backup.py — version your automation ESTATE (code + config only) to a private git
repo, with a secret-leak scan that ABORTS the push if anything sensitive slipped in.

What it does:
  1) Mirror SRC into a staging repo, keeping only code/config file types and excluding
     data/secret dirs by name.
  2) Snapshot your crontab + systemd units into _meta/ (so a restore is complete).
  3) Run leak_scan over the staged tree. If ANYTHING matches, abort — no commit, no push.
  4) Commit and push to every configured remote (e.g. a local mirror + an off-provider
     private repo). Multi-remote so no single host loss takes your DR with it.

This backs up the shape of your estate, never its secrets. Point it at a PRIVATE repo.

  python dr/git_backup.py --src /opt/myapp --stage ~/estate-backup
"""
import os
import sys
import shutil
import subprocess
import json
import argparse
import datetime

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import leak_scan  # noqa: E402

CODE_EXT = {".py", ".mjs", ".js", ".sh", ".gs", ".yml", ".yaml", ".md", ".service",
            ".timer", ".cfg", ".conf", ".toml", ".ini", ".html", ".css", ".sql"}
KEEP_NAMES = {"requirements.txt", "Makefile", "Dockerfile", ".gitignore"}
SKIP_DIRS = {".venv", "__pycache__", ".git", "node_modules", "secrets", "data", "logs",
             "output", "outputs", "reports", "state", "uploads", "chaindata", "geth-data"}
SKIP_NAME_SUBSTR = ["secret", "token", "credential", ".env", "-sa", "jwt", ".pem", ".key"]
MAX_BYTES = 2_000_000


def wanted(fn):
    low = fn.lower()
    if any(s in low for s in SKIP_NAME_SUBSTR):
        return False
    if fn in KEEP_NAMES:
        return True
    return os.path.splitext(fn)[1].lower() in CODE_EXT


def sync(src, stage):
    if os.path.isdir(stage):
        for e in os.listdir(stage):
            if e == ".git":
                continue
            p = os.path.join(stage, e)
            shutil.rmtree(p) if os.path.isdir(p) else os.remove(p)
    else:
        os.makedirs(stage)
    copied = 0
    for root, dirs, files in os.walk(src):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        rel = os.path.relpath(root, src)
        for fn in files:
            if not wanted(fn):
                continue
            sp = os.path.join(root, fn)
            try:
                if os.path.getsize(sp) > MAX_BYTES:
                    continue
            except OSError:
                continue
            dp = os.path.join(stage, fn) if rel == "." else os.path.join(stage, rel, fn)
            os.makedirs(os.path.dirname(dp), exist_ok=True)
            shutil.copy2(sp, dp)
            copied += 1
    _snapshot_meta(stage)
    return copied


def _snapshot_meta(stage):
    meta = os.path.join(stage, "_meta")
    os.makedirs(meta, exist_ok=True)
    try:
        open(os.path.join(meta, "crontab.txt"), "w").write(
            subprocess.run(["crontab", "-l"], capture_output=True, text=True).stdout)
    except Exception:
        pass
    try:
        udir = os.path.join(meta, "systemd")
        os.makedirs(udir, exist_ok=True)
        units = subprocess.run(
            "ls /etc/systemd/system/*.service /etc/systemd/system/*.timer 2>/dev/null",
            shell=True, capture_output=True, text=True).stdout.split()
        for u in units:
            try:
                shutil.copy(u, udir)
            except Exception:
                pass
    except Exception:
        pass


def git(stage, *args, ssh_cmd=None):
    env = dict(os.environ)
    if ssh_cmd:
        env["GIT_SSH_COMMAND"] = ssh_cmd
    return subprocess.run(["git", "-C", stage, *args], capture_output=True, text=True, env=env)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", required=True, help="source tree to back up")
    ap.add_argument("--stage", required=True, help="staging git repo (its remotes get pushed)")
    ap.add_argument("--ssh-key", help="deploy key for pushing to remotes")
    args = ap.parse_args()

    stage = os.path.expanduser(args.stage)
    ssh_cmd = None
    if args.ssh_key:
        ssh_cmd = (f"ssh -i {os.path.expanduser(args.ssh_key)} -o IdentitiesOnly=yes "
                   f"-o StrictHostKeyChecking=accept-new")

    copied = sync(args.src, stage)

    # ABORT-ON-LEAK: never let a secret reach the backup repo.
    findings = leak_scan.scan([stage])
    if findings:
        print("ABORT — potential secret/key found in staged backup:")
        for rule, path in findings[:10]:
            print(f"  [{rule}] {path}")
        return 2

    if not os.path.isdir(os.path.join(stage, ".git")):
        git(stage, "init")
        git(stage, "branch", "-M", "main")
    git(stage, "add", "-A")
    committed = False
    if git(stage, "status", "--porcelain").stdout.strip():
        committed = git(stage, "commit", "-m", "estate backup "
                        + datetime.datetime.now(datetime.timezone.utc)
                        .strftime("%Y-%m-%d %H:%M UTC")).returncode == 0

    remotes = git(stage, "remote").stdout.split()
    results = {}
    for r in remotes:
        p = git(stage, "push", r, "main", ssh_cmd=ssh_cmd)
        results[r] = (p.returncode == 0)
        if not results[r]:
            print(f"push {r} failed:", p.stderr[:160])
    info = {"time": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "files": copied, "committed": committed,
            "remotes": results, "pushed_all": bool(results) and all(results.values())}
    print(json.dumps(info))
    return 0


if __name__ == "__main__":
    sys.exit(main())
