# Architecture

Estate Sentinel is five small modules that share plain-file state. No database, no broker,
no long-running agent beyond the cockpit web server.

## The pass (every 10 minutes, via cron or a systemd timer)

```
config.yml ──▶ checks ──▶ remediation ──▶ alerting ──▶ status + history
   .env         │            (bounded)     (cooldown)      │
                │                                          ▼
        local + remote hosts                     state/*.json  ──▶  cockpit
```

1. **checks** (`sentinel/checks.py`) — reads `config.yml`, runs disk / systemd / log-freshness
   / http checks on the local host, and the same primitives (plus ssh command checks) on any
   `remote_hosts`. Returns a flat list of `{name, ok, detail, sev}` where `sev ∈ {OK, WARN, RED}`.

2. **remediation** (`sentinel/remediate.py`) — a bounded actor. For each check it may prune logs
   (disk ≥ warn_pct) or restart ONE allowlisted service, rate-limited per target. It can also
   re-run a stale job (`self_heal`). It never touches data, databases, or nodes. Returns the list
   of actions it took.

3. **alerting** (`sentinel/notify.py` + the entrypoint) — dedup by per-issue cooldown; sends at
   most one email (RED > recovery > remediation-only). Recovery is detected by comparing to the
   previous run's state.

4. **history** (`sentinel/history.py`) — appends the run to `sentinel-history.jsonl` and rolls up
   24h/7d uptime %, incident count, MTTR, and green streak into `uptime-summary.json`.

5. **cockpit** (`cockpit/server.py`) — a stdlib `http.server` that renders `sentinel-status.json`
   + `uptime-summary.json` into domain-grouped tiles. Read-only; safe to expose behind a proxy.

## State files (in `state/`, gitignored)

| File | Written by | Purpose |
|------|-----------|---------|
| `sentinel-status.json` | entrypoint | latest checks + summary (the cockpit reads this) |
| `sentinel-state.json` | entrypoint | per-issue last-alert timestamps (cooldown) |
| `sentinel-history.jsonl` | history | append-only run log |
| `uptime-summary.json` | history | rolling reliability metrics |
| `remediation-state.json` | remediate | per-target action timestamps (rate limit) |

## DR is separate

The `dr/` tools run on their own schedule (daily). `git_backup.py` versions code+config to a
private repo behind a leak-scan gate; `secrets_backup.py` makes the encrypted off-box copy of the
things the git backup deliberately excludes. `leak_scan.py` is a standalone the other two reuse.
