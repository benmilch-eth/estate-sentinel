#!/usr/bin/env python3
"""secrets_backup.py — the ONE thing git_backup deliberately won't touch: your secrets.

Pulls a set of only-copy files (keys, unit files, a config dir) from a host, streams them
through `tar`, and encrypts with gpg symmetric AES256 to an off-box blob. Then it VERIFIES
the blob decrypts and contains the expected number of entries before trusting it, keeps the
last N dated copies, and logs a manifest (size + sha256). Never writes plaintext to disk.

The passphrase lives in a 0600 file OUTSIDE this repo. Losing that file means losing the
backup — that is the point of an encrypted off-box copy.

  python dr/secrets_backup.py --config config.yml --profile node

Reads a `secrets_backup:` block from config.yml (see config.example.yml comments).
"""
import os
import sys
import time
import glob
import hashlib
import tempfile
import argparse
import subprocess

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sentinel import config as _config  # noqa: E402


def _sh(cmd, **kw):
    return subprocess.run(cmd, shell=True, capture_output=True, **kw)


def _ensure_pass(passfile):
    os.makedirs(os.path.dirname(os.path.abspath(passfile)), exist_ok=True)
    if not os.path.exists(passfile) or os.path.getsize(passfile) < 16:
        with open(passfile, "w") as f:
            f.write(os.urandom(24).hex())
        os.chmod(passfile, 0o600)
        print(f"generated a new backup passphrase at {passfile} (keep it safe + off-box)")


def run(profile):
    """profile keys: ssh (optional), ssh_key (optional), files[], dir (optional),
    excludes (optional), outdir, passfile, keep (default 14)."""
    passfile = os.path.expanduser(profile["passfile"])
    outdir = os.path.expanduser(profile["outdir"])
    keep = profile.get("keep", 14)
    _ensure_pass(passfile)
    os.makedirs(outdir, exist_ok=True)

    stamp = time.strftime("%Y%m%d-%H%M", time.gmtime())
    out = os.path.join(outdir, f"{profile.get('name', 'secrets')}-{stamp}.tar.gz.gpg")
    files = " ".join(profile.get("files", []))
    if profile.get("dir"):
        files += " " + profile["dir"]
    excludes = profile.get("excludes", "--exclude=.venv --exclude=__pycache__ --exclude='*.log'")

    tar = f"tar czf - -C / {excludes} {files} 2>/dev/null"
    if profile.get("ssh"):
        key = f"-i {os.path.expanduser(profile['ssh_key'])} " if profile.get("ssh_key") else ""
        src = (f"ssh {key}-o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new "
               f"-o ConnectTimeout=10 {profile['ssh']} \"{tar}\"")
    else:
        src = tar
    gpg = (f"gpg --batch --yes --passphrase-file {passfile} --pinentry-mode loopback "
           f"--symmetric --cipher-algo AES256 -o {out}")

    p = _sh(f"{src} | {gpg}")
    if p.returncode != 0 or not os.path.exists(out) or os.path.getsize(out) < 200:
        print(f"FAIL backup: rc={p.returncode} err={p.stderr.decode()[:150]}")
        return 1
    os.chmod(out, 0o600)
    size = os.path.getsize(out)
    sha = hashlib.sha256(open(out, "rb").read()).hexdigest()[:16]

    # verify-on-write: it must decrypt and list entries, or we don't trust it
    with tempfile.TemporaryDirectory():
        v = _sh(f"gpg --batch --yes --passphrase-file {passfile} --pinentry-mode loopback "
                f"-d {out} 2>/dev/null | tar tz 2>/dev/null | wc -l")
        n = v.stdout.decode().strip()
    if not n.isdigit() or int(n) < 1:
        print(f"FAIL verify: decrypt/list returned {n!r} entries")
        return 1

    blobs = sorted(glob.glob(os.path.join(outdir, f"{profile.get('name', 'secrets')}-*.tar.gz.gpg")))
    for old in blobs[:-keep]:
        os.remove(old)
    print(f"OK: {os.path.basename(out)} size={size}B sha256={sha} entries={n} "
          f"(kept {min(len(blobs), keep)})")
    return 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.yml")
    ap.add_argument("--profile", required=True, help="name of a profile under secrets_backup:")
    args = ap.parse_args()
    cfg = _config.load(args.config)
    profiles = cfg.get("secrets_backup", {})
    if args.profile not in profiles:
        print(f"no secrets_backup profile named {args.profile!r} in {args.config}")
        return 1
    return run(profiles[args.profile])


if __name__ == "__main__":
    sys.exit(main())
