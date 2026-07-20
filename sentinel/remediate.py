"""remediate.py — bounded, safe auto-remediation invoked by the Sentinel.

Philosophy: fix the boring failures that page you at 2am (a disk filling with logs,
an app service that died), and NOTHING risky.

SAFE BY CONSTRUCTION:
  - Disk pruning truncates/rotates LOG files only. It never touches databases,
    chaindata, blobs, state, or secrets. Triggered at warn_pct (before RED).
  - Service restart: ONE `systemctl restart`, and ONLY for services on your explicit
    allowlist. A database or blockchain node must never be on that list — bouncing a
    syncing node is how outages start.
  - Rate-limited: at most one action per target per cooldown window (state file).
  - Every action is logged and returned, so the alert email shows exactly what it did.

Called as: actions = remediate.run(cfg, checks, state_dir)
"""
import os
import re
import json
import time
import shlex
import subprocess

NOW = time.time()


def _sh(cmd, timeout=40):
    try:
        r = subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=timeout)
        return r.returncode, (r.stdout + r.stderr).strip()
    except Exception as e:
        return 1, f"__ERR__ {e}"


def _ssh_prefix(host):
    key = host.get("ssh_key")
    key = f"-i {os.path.expanduser(key)} " if key else ""
    return (f"ssh {key}-o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new "
            f"-o ConnectTimeout=8 {host['ssh']} ")


def _run(cmd, host=None, timeout=40):
    if host:
        return _sh(_ssh_prefix(host) + shlex.quote(cmd), timeout)
    return _sh(cmd, timeout)


def _state(state_dir):
    p = os.path.join(state_dir, "remediation-state.json")
    try:
        return p, json.load(open(p))
    except Exception:
        return p, {}


def _rate_ok(state, key, cooldown):
    return NOW - state.get(key, 0) >= cooldown


def _prune_logs(host=None):
    """LOG FILES ONLY. journald vacuum + truncate oversized *.log + drop old rotations."""
    acts = []
    _, o = _run("journalctl --vacuum-size=200M 2>&1 | tail -1", host)
    acts.append(f"{host['name'] if host else 'ops'}: journald vacuum -> {o[:50]}")
    # NOTE: point this at YOUR log dir(s). Defaults to systemd + /var/log/*.log only.
    _, o = _run("find /var/log -maxdepth 2 -type f -name '*.log' -size +200M "
                "-exec truncate -s 0 {} \\; -print 2>/dev/null | wc -l", host)
    if o.strip() and o.strip() != "0":
        acts.append(f"{host['name'] if host else 'ops'}: truncated {o.strip()} oversized log(s)")
    _run("find /var/log -type f \\( -name '*.log.[0-9]*' -o -name '*.gz' \\) "
         "-mtime +3 -delete 2>/dev/null", host)
    return acts


def _self_heal(cfg, state):
    """Re-run a stale job before its freshness tile goes red. Config-driven, rate-limited."""
    acts = []
    cd = 900
    for job in cfg.get("remediation", {}).get("self_heal") or []:
        logp, maxage = job["log"], job.get("max_age_sec", 5100)
        try:
            age = NOW - os.path.getmtime(logp)
        except OSError:
            age = 10 ** 9
        key = "heal:" + os.path.basename(logp)
        if age > maxage and _rate_ok(state, key, cd):
            cmd = (f"nohup /usr/bin/timeout -k 30 {job.get('timeout_sec', 260)} "
                   f"{job['cmd']} >> {shlex.quote(logp)} 2>&1 &")
            try:
                subprocess.Popen(cmd, shell=True)
                state[key] = NOW
                acts.append(f"selfheal: re-ran {os.path.basename(logp)} "
                            f"(log was {int(age / 60)}min stale)")
            except Exception as e:
                acts.append(f"selfheal error: {str(e)[:80]}")
    return acts


def run(cfg, checks, state_dir):
    rc = cfg.get("remediation", {})
    if not rc.get("enabled", False):
        return []
    cooldown = rc.get("cooldown_sec", 3600)
    allow = set(rc.get("service_restart", {}).get("allowlist", []) or [])
    hosts_by_prefix = {h["name"] + ":": h for h in cfg.get("remote_hosts") or []}
    path, state = _state(state_dir)
    actions = []

    for c in checks:
        name, ok, detail = c["name"], c["ok"], c.get("detail", "")
        host = next((h for pre, h in hosts_by_prefix.items() if name.startswith(pre)), None)

        # 1) DISK pruning at warn_pct — before RED
        if rc.get("disk_prune", True) and " disk " in name:
            m = re.search(r"(\d+)%", detail)
            pct = int(m.group(1)) if m else 0
            warn = 82
            for spec in ((host or cfg.get("checks", {})).get("disk") or []):
                if spec["path"] in name:
                    warn = spec.get("warn_pct", 82)
            if pct >= warn:
                key = f"prune:{name.split(' ')[0]}"
                if _rate_ok(state, key, cooldown):
                    done = _prune_logs(host)
                    actions += done
                    state[key] = NOW

        # 2) SERVICE restart — allowlist only, one restart, rate-limited
        if " svc " in name and not ok:
            svc = name.split(" svc ", 1)[1].strip()
            if svc in allow:
                key = f"bounce:{svc}"
                if _rate_ok(state, key, cooldown):
                    _, o = _run(f"systemctl restart {shlex.quote(svc)} 2>&1; sleep 2; "
                                f"systemctl is-active {shlex.quote(svc)}", host)
                    result = o.strip().splitlines()[-1] if o.strip() else "?"
                    actions.append(f"{name.split(':')[0]}: restarted {svc} -> {result}")
                    state[key] = NOW
        # NOTE: services NOT on the allowlist (databases, blockchain nodes) are never
        # auto-restarted. The Sentinel still emails on RED — a human decides.

    actions += _self_heal(cfg, state)
    if actions:
        json.dump(state, open(path, "w"), indent=2)
    return actions
