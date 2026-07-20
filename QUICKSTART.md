# Quickstart

## 1. Install

```bash
git clone https://github.com/benmilch-eth/estate-sentinel
cd estate-sentinel
pip install -r requirements.txt
```

## 2. Configure

```bash
cp config.example.yml config.yml
cp .env.example .env
```

Edit `config.yml`:
- `alert.email_to` — where RED alerts go
- `checks.disk` — your mounts and thresholds
- `checks.systemd_services` — the services that must be `active`
- `checks.log_freshness` — one cron log to start with (does the job actually run?)

Edit `.env` with SMTP creds (Gmail: use an **app password**, not your login):
```
SMTP_USER=you@example.com
SMTP_PASS=your-app-password
```

## 3. Dry run (sends nothing, writes nothing)

```bash
python -m sentinel.sentinel --config config.yml --dry-run
```

You'll see each check and its status. Tune thresholds until it reflects reality.

## 4. Go live

```bash
python -m sentinel.sentinel --config config.yml
```

This writes `state/` and emails you if anything is RED.

## 5. Put it on a timer

Cron (every 10 min):
```
*/10 * * * * cd /opt/estate-sentinel && /usr/bin/python3 -m sentinel.sentinel --config config.yml >> /var/log/estate-sentinel.log 2>&1
```

Or use the systemd unit + timer in [`deploy/`](deploy/).

## 6. The status page

```bash
python cockpit/server.py --config config.yml --port 8093
```

Reverse-proxy `127.0.0.1:8093` (Caddy/nginx) to a public URL for a public status page.

## 7. Disaster recovery (optional)

```bash
# version code+config to a PRIVATE repo, aborts if a secret leaks in
python dr/git_backup.py --src /opt/myapp --stage ~/estate-backup --ssh-key ~/.ssh/deploy

# encrypted off-box copy of the secrets git_backup won't touch (config-driven)
python dr/secrets_backup.py --config config.yml --profile node

# scan anything for secrets (CI gate / pre-push hook)
python dr/leak_scan.py --env .env /path/to/logs /path/to/code
```
