"""config.py — load config.yml + .env, resolve paths. No secrets live in config.yml."""
import os
import yaml
from dotenv import load_dotenv


def load(path="config.yml"):
    load_dotenv()  # SMTP creds etc. from .env
    with open(path) as f:
        cfg = yaml.safe_load(f) or {}
    state_dir = os.path.expanduser(cfg.get("paths", {}).get("state_dir", "./state"))
    os.makedirs(state_dir, exist_ok=True)
    cfg["_state_dir"] = state_dir
    cfg["_smtp"] = {
        "host": os.getenv("SMTP_HOST", "smtp.gmail.com"),
        "port": int(os.getenv("SMTP_PORT", "587")),
        "user": os.getenv("SMTP_USER"),
        "pass": os.getenv("SMTP_PASS"),
    }
    return cfg
