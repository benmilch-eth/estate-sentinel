"""notify.py — SMTP alerting with per-issue cooldown + recovery notices."""
import ssl
import smtplib
from email.message import EmailMessage


def send(cfg, subject, body):
    s = cfg["_smtp"]
    if not s["user"] or not s["pass"]:
        print("notify: SMTP not configured (.env) — would have sent:", subject)
        return False
    m = EmailMessage()
    m["From"] = s["user"]
    m["To"] = cfg["alert"]["email_to"]
    m["Subject"] = subject
    m.set_content(body)
    ctx = ssl.create_default_context()
    with smtplib.SMTP(s["host"], s["port"], timeout=30) as srv:
        srv.starttls(context=ctx)
        srv.login(s["user"], s["pass"])
        srv.send_message(m)
    return True


def rem_block(actions):
    if not actions:
        return ""
    return "\nAuto-remediation performed:\n" + "".join(f"  -> {a}\n" for a in actions)


def dispatch(cfg, to_alert, recovered, actions):
    """Send at most one email: RED alerts > recovery > remediation-only."""
    cooldown_h = cfg["alert"].get("cooldown_hours", 6)
    if to_alert:
        body = "Estate Sentinel found RED issue(s):\n\n"
        for c in to_alert:
            body += f"  x {c['name']}\n      {c['detail']}\n"
        if recovered and cfg["alert"].get("send_recovery", True):
            body += "\nRecovered since last check:\n" + "".join(f"  + {n}\n" for n in recovered)
        body += rem_block(actions)
        body += f"\n(One alert per issue per {cooldown_h}h. Full status in state/sentinel-status.json.)"
        return send(cfg, f"Estate Sentinel: {len(to_alert)} RED", body)
    if recovered and cfg["alert"].get("send_recovery", True):
        return send(cfg, f"Estate Sentinel: recovered ({len(recovered)})",
                    "These previously-RED checks are healthy again:\n\n"
                    + "".join(f"  + {n}\n" for n in recovered) + rem_block(actions))
    if actions:
        return send(cfg, "Estate Sentinel: auto-remediation",
                    "The Sentinel self-healed (no page-worthy issue):\n" + rem_block(actions))
    return False
