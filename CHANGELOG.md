# Changelog

## 0.1.0 — first public release
- Watchdog: disk / systemd / log-freshness / http checks, local + ssh remote hosts
- Bounded auto-remediation: log pruning, allowlisted service restart, self-heal — rate-limited
- Reliability history: rolling 24h/7d uptime, incidents, MTTR, green streak
- Cockpit: zero-dependency status page with domain-grouped tiles
- DR toolkit: git_backup (leak-scan-abort, multi-remote), standalone leak_scan, gpg secrets_backup
- Extracted and sanitized from a real single-operator production deployment
