"""history.py — turn point-in-time checks into a reliability TREND.

append(): record this run to sentinel-history.jsonl, then recompute rolling uptime%
(24h / 7d), incident count (RED episodes), MTTR, and current green streak. Writes
uptime-summary.json for the cockpit. The estate is "up" for a sample when RED == 0.
No database — the whole history is a file you can cat.
"""
import os
import json
import time

MAX_LINES = 8600  # ~2 months at 10-min cadence


def _paths(state_dir):
    return (os.path.join(state_dir, "sentinel-history.jsonl"),
            os.path.join(state_dir, "uptime-summary.json"))


def _append(hist, status):
    rec = {"ts": status["ts"], "t": int(time.time()),
           "ok": status["summary"]["OK"], "warn": status["summary"]["WARN"],
           "red": status["summary"]["RED"],
           "reds": [c["name"] for c in status["checks"] if c["sev"] == "RED"]}
    with open(hist, "a") as f:
        f.write(json.dumps(rec) + "\n")
    try:
        lines = open(hist).read().splitlines()
        if len(lines) > MAX_LINES:
            open(hist, "w").write("\n".join(lines[-MAX_LINES:]) + "\n")
    except Exception:
        pass


def _load(hist, window_s):
    now, out = time.time(), []
    try:
        for ln in open(hist):
            try:
                r = json.loads(ln)
            except Exception:
                continue
            if now - r.get("t", 0) <= window_s:
                out.append(r)
    except FileNotFoundError:
        pass
    return out


def _uptime_pct(recs):
    if not recs:
        return None
    up = sum(1 for r in recs if r.get("red", 0) == 0)
    return round(100.0 * up / len(recs), 2)


def _incidents_mttr(recs, cadence_s):
    """RED episodes = runs of consecutive red samples; MTTR = mean episode length."""
    recs = sorted(recs, key=lambda r: r.get("t", 0))
    episodes, cur = [], 0
    for r in recs:
        if r.get("red", 0) > 0:
            cur += 1
        elif cur:
            episodes.append(cur)
            cur = 0
    if cur:
        episodes.append(cur)
    n = len(episodes)
    mttr = round(sum(episodes) * cadence_s / 60.0 / n, 0) if n else 0
    return n, int(mttr)


def _streak_min(recs, cadence_s):
    green = 0
    for r in sorted(recs, key=lambda r: r.get("t", 0), reverse=True):
        if r.get("red", 0) == 0:
            green += 1
        else:
            break
    return int(green * cadence_s / 60)


def build(state_dir, status, cadence_s=600):
    hist, summary_path = _paths(state_dir)
    _append(hist, status)
    d1, d7 = _load(hist, 86400), _load(hist, 7 * 86400)
    inc7, mttr7 = _incidents_mttr(d7, cadence_s)
    summary = {
        "ts": status["ts"],
        "uptime_24h": _uptime_pct(d1),
        "uptime_7d": _uptime_pct(d7),
        "samples_24h": len(d1),
        "incidents_7d": inc7,
        "mttr_min": mttr7,
        "green_streak_min": _streak_min(d7, cadence_s),
        "current_red": status["summary"]["RED"],
    }
    json.dump(summary, open(summary_path, "w"), indent=2)
    return summary
