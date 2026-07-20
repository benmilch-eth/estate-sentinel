#!/usr/bin/env python3
"""sentinel.py — the entrypoint. One cron-driven pass over your whole estate:

  run checks -> bounded auto-remediation -> dedup/cooldown alerting -> persist status
  -> append reliability history.

Emails you on any RED (one alert per issue per cooldown window) and when a RED check
RECOVERS. Writes state/sentinel-status.json (for the cockpit) and updates the uptime
summary. Stdlib + PyYAML + python-dotenv + requests.

Usage:
  python -m sentinel.sentinel --config config.yml            # for real
  python -m sentinel.sentinel --config config.yml --dry-run  # print, send/touch nothing
"""
import os
import sys
import json
import time
import argparse
import datetime

from . import config as _config
from . import checks as _checks
from . import remediate as _remediate
from . import notify as _notify
from . import history as _history


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.yml")
    ap.add_argument("--dry-run", action="store_true",
                    help="run checks and print; send no email, take no action, write no state")
    args = ap.parse_args()

    cfg = _config.load(args.config)
    state_dir = cfg["_state_dir"]
    now = time.time()

    checks = _checks.run_all(cfg)
    reds = [c for c in checks if c["sev"] == "RED"]

    if args.dry_run:
        print(f"[dry-run] OK={sum(c['sev']=='OK' for c in checks)} "
              f"WARN={sum(c['sev']=='WARN' for c in checks)} RED={len(reds)}")
        for c in checks:
            if c["sev"] != "OK":
                print(f"  [{c['sev']}] {c['name']}: {c['detail']}")
        return 0

    # bounded, safe auto-remediation
    actions = _remediate.run(cfg, checks, state_dir)

    # dedup + recovery alerting
    state_path = os.path.join(state_dir, "sentinel-state.json")
    try:
        state = json.load(open(state_path))
    except Exception:
        state = {}
    cooldown = cfg["alert"].get("cooldown_hours", 6) * 3600
    red_names = {c["name"] for c in reds}
    to_alert, recovered = [], []
    for c in reds:
        if now - state.get(c["name"], {}).get("last_alert", 0) >= cooldown:
            to_alert.append(c)
            state.setdefault(c["name"], {})["last_alert"] = now
    for name, s in list(state.items()):
        if s.get("last_alert") and name not in red_names:
            recovered.append(name)
            state.pop(name, None)

    _notify.dispatch(cfg, to_alert, recovered, actions)

    # persist status + reliability history
    summary = {"OK": sum(c["sev"] == "OK" for c in checks),
               "WARN": sum(c["sev"] == "WARN" for c in checks), "RED": len(reds)}
    status = {"ts": datetime.datetime.now(datetime.timezone.utc)
              .isoformat().replace("+00:00", "") + "Z",
              "summary": summary, "checks": checks, "remediation": actions}
    json.dump(state, open(state_path, "w"), indent=2)
    json.dump(status, open(os.path.join(state_dir, "sentinel-status.json"), "w"), indent=2)
    try:
        _history.build(state_dir, status)
    except Exception:
        pass

    print(f"sentinel: OK={summary['OK']} WARN={summary['WARN']} RED={summary['RED']}"
          + (f"  alerted={len(to_alert)}" if to_alert else "")
          + (f"  recovered={len(recovered)}" if recovered else ""))
    for c in checks:
        if c["sev"] != "OK":
            print(f"  [{c['sev']}] {c['name']}: {c['detail']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
