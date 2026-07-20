# estate-sentinel

**How one person runs a $2.5M operation by orchestrating AI — this is the ops layer, open-sourced.**

Estate Sentinel is a single-operator monitoring and self-healing framework for a self-hosted estate. It watches your whole machine fleet, **fixes a bounded set of problems by itself**, tracks its own reliability over time, and shows it all on a clean status page — with one email when (and only when) something is actually wrong.

Stdlib-first Python. No database. No agent to babysit. Your entire monitoring history is a file you can `cat`.

> Companion project: **[llm-failover](https://github.com/benmilch-eth/llm-failover)** — ordered failover across AI providers so no single vendor can take your automation down. estate-sentinel watches the estate; llm-failover keeps the AI calls alive.

---

## Why this exists

I run a ~$2.5M business **and** my personal infrastructure as one person, on a self-hosted estate across a couple of VPSs, by orchestrating AI across ~40 automated systems. That only works if the boring parts — is the disk full, did the nightly job actually run, is the service up, are the backups real — take care of themselves.

Off-the-shelf monitoring is built for teams staring at dashboards. I'm one person. I don't want 10,000 charts; I want **one email when something's broken, and for the small stuff to just get fixed.** So I built that. Estate Sentinel is the generic, reusable core of it, extracted from a real running deployment.

---

## What it does

**1 & 2 — Watchdog + bounded auto-remediation.** One cron-driven pass over the estate:

- Disk usage (root + data volumes), with a soft threshold *before* red
- Critical `systemd` services (`is-active`)
- Job freshness — did the cron job actually run, or just exit quietly?
- Optional HTTP health checks and, over ssh, a **second host** (a blockchain node, a build box) with the same primitives plus arbitrary command checks
- Emails you on any **RED**, one alert per issue per cooldown window, with automatic recovery notes when things come back

…and a small, *safe* set of things it's allowed to fix itself:

- Log-only disk pruning (truncate oversized `*.log` + `journald --vacuum`) at the soft threshold
- **One** rate-limited `systemctl restart` — allowlist only
- **It will never restart a database or a blockchain node.** That's enforced in code (allowlist), not a comment. Every action it takes is logged and shown in the alert email.

**3 — Reliability history.** Every run appends to a JSONL; rolling **24h / 7d uptime %**, incident count, **MTTR**, and current green streak, written to `uptime-summary.json`. No Prometheus required.

**4 — The Cockpit.** A self-hosted, zero-dependency status page. Checks are grouped into named domains of tiles; a tile is green when its check passed. Includes the live reliability strip. Reverse-proxy it to a public URL if you want a public status page.

**5 — Disaster recovery.** A DR toolkit that treats your own backups as untrusted until proven:

- `git_backup.py` — mirrors code + config (never data/secrets) to a private repo, runs a **leak scan that ABORTS the push if anything sensitive slipped in**, and pushes to multiple remotes so no single host loss takes your DR with it
- `leak_scan.py` — a standalone, reusable secret scanner (pattern + entropy + "does any real `.env` value appear where it shouldn't"). Use it as a CI gate or pre-push hook
- `secrets_backup.py` — the one thing git_backup won't touch: a **gpg AES256-encrypted, verify-on-write, off-box** backup of your keys and unit files

---

## Live demo

This runs in production at **[ops.benmilch.com](https://ops.benmilch.com)** — the Cockpit for a real, single-operator estate.

![The Cockpit — live status page at ops.benmilch.com](docs/cockpit.png)

---

## Quickstart

First green tile in about 10 minutes.

```bash
git clone https://github.com/benmilch-eth/estate-sentinel
cd estate-sentinel
pip install -r requirements.txt

cp config.example.yml config.yml     # your disks, services, one log to watch
cp .env.example .env                 # SMTP_USER / SMTP_PASS so it can email you

# Dry run — prints what it sees, sends nothing, touches nothing
python -m sentinel.sentinel --config config.yml --dry-run

# For real — writes state/, emails on RED
python -m sentinel.sentinel --config config.yml

# The status page
python cockpit/server.py --config config.yml --port 8093
```

Then put it on a timer (see [`deploy/`](deploy/)) — a systemd timer or a cron line every 10 minutes. Full walkthrough in [QUICKSTART.md](QUICKSTART.md).

---

## Design principles

- **One operator, not a team.** The output is an email and a status page, not a wall of dashboards.
- **Safe by construction.** Auto-remediation touches logs and allowlisted app services — never data, databases, or nodes. The guardrails are in code.
- **No moving parts.** Stdlib + three small deps. State is plain files. If it breaks, you can read it.
- **Honest about limits.** It won't fix what it shouldn't. When a real judgment call is needed, it pages a human and gets out of the way.

See [ARCHITECTURE.md](ARCHITECTURE.md) for the module map and [SECURITY.md](SECURITY.md) for the leak-scan philosophy.

---

## What's in scope

This is the generic ops layer. My actual `config.yml`, service inventory, and business logic stay private — this repo is the framework, not my estate. It's built to be *yours*: point the config at your hosts and it lights up.

## License

MIT — see [LICENSE](LICENSE).
