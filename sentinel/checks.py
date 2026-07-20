"""checks.py — the check pass. Turns config into a list of CheckResults.

Each check is dict(name, ok, detail, sev) with sev in {OK, WARN, RED}. Local host
uses subprocess; remote hosts run the same primitives over ssh. Stdlib + requests.
"""
import os
import re
import time
import shlex
import subprocess

try:
    import requests
except Exception:  # http checks become no-ops without requests
    requests = None

NOW = time.time()


def _sh(cmd, timeout=25):
    try:
        return subprocess.run(cmd, shell=True, capture_output=True,
                              text=True, timeout=timeout).stdout.strip()
    except Exception as e:
        return f"__ERR__ {e}"


def _ssh_prefix(host):
    key = host.get("ssh_key")
    key = f"-i {os.path.expanduser(key)} " if key else ""
    return (f"ssh {key}-o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new "
            f"-o ConnectTimeout=8 {host['ssh']} ")


def _run(cmd, host=None, timeout=25):
    if host:
        return _sh(_ssh_prefix(host) + shlex.quote(cmd), timeout)
    return _sh(cmd, timeout)


def _disk_pct(path, host=None):
    out = _run(f"df --output=pcent {shlex.quote(path)} 2>/dev/null | tail -1", host)
    m = re.search(r"(\d+)", out or "")
    return int(m.group(1)) if m else None


def _log_age_min(path, host=None):
    if host:
        out = _run(f"stat -c %Y {shlex.quote(path)} 2>/dev/null", host)
        m = re.search(r"(\d+)", out or "")
        return (NOW - int(m.group(1))) / 60.0 if m else None
    if not os.path.exists(path):
        return None
    return (NOW - os.path.getmtime(path)) / 60.0


def _prefix(host):
    return f"{host['name']}:" if host else "ops:"


def _disk_checks(add, specs, host=None):
    p = _prefix(host)
    for d in specs or []:
        pct = _disk_pct(d["path"], host)
        red = d.get("red_pct", 90)
        ok = pct is not None and pct < red
        add(f"{p}disk {d['path']}", ok, f"{pct}% used (red {red}%)",
            "RED" if (pct or 0) >= red else "WARN")


def _service_checks(add, services, host=None):
    p = _prefix(host)
    for svc in services or []:
        st = _run(f"systemctl is-active {shlex.quote(svc)}", host)
        add(f"{p}svc {svc}", st == "active", f"service {st or 'unknown'}")


def _fresh_checks(add, specs, host=None):
    p = _prefix(host)
    for f in specs or []:
        age = _log_age_min(f["path"], host)
        sev = f.get("severity", "WARN")
        if age is None:
            add(f"{p}fresh {f['name']}", True, "no log yet (pending)", "WARN")
        else:
            add(f"{p}fresh {f['name']}", age <= f["max_age_min"],
                f"log {age:.0f}m old (max {f['max_age_min']}m)", sev)


def _http_checks(add, specs, host=None):
    if requests is None:
        return
    p = _prefix(host)
    for h in specs or []:
        want = h.get("expect_status", 200)
        try:
            code = requests.get(h["url"], timeout=10).status_code
            add(f"{p}http {h['name']}", code == want, f"HTTP {code} (want {want})")
        except Exception as e:
            add(f"{p}http {h['name']}", False, f"unreachable: {str(e)[:60]}")


def _command_checks(add, specs, host):
    p = _prefix(host)
    for c in specs or []:
        out = _run(c["cmd"], host, timeout=c.get("timeout_sec", 25))
        rx = c.get("expect_regex")
        ok = bool(re.search(rx, out or "")) if rx else not (out or "").startswith("__ERR__")
        add(f"{p}cmd {c['name']}", ok, (out or "")[:70])


def run_all(cfg):
    checks = []

    def add(name, ok, detail, sev="RED"):
        checks.append({"name": name, "ok": ok, "detail": detail,
                       "sev": ("OK" if ok else sev)})

    local = cfg.get("checks", {})
    _disk_checks(add, local.get("disk"))
    _service_checks(add, local.get("systemd_services"))
    _fresh_checks(add, local.get("log_freshness"))
    _http_checks(add, local.get("http"))

    for host in cfg.get("remote_hosts") or []:
        _disk_checks(add, host.get("disk"), host)
        _service_checks(add, host.get("systemd_services"), host)
        _fresh_checks(add, host.get("log_freshness"), host)
        _http_checks(add, host.get("http"), host)
        _command_checks(add, host.get("commands"), host)

    return checks
