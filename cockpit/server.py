#!/usr/bin/env python3
"""server.py — the Cockpit: a self-hosted, zero-dependency status page.

Reads the Sentinel's state/sentinel-status.json + uptime-summary.json and renders
domain-grouped tiles. A tile is green when its check is OK — no Prometheus, no agent,
no database. Point it at your state dir and run it behind your reverse proxy.

  python cockpit/server.py --config config.yml --port 8093

Then reverse-proxy it (Caddy/nginx) to a public URL if you want a public status page.
"""
import os
import sys
import json
import html
import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sentinel import config as _config  # noqa: E402

CFG = {}
STATE_DIR = "./state"

CSS = """
:root{--bg:#0b0f14;--card:#131a22;--edge:#1f2a35;--ok:#3fb950;--warn:#f0b72f;--red:#f85149;--mut:#8b98a9;--fg:#e6edf3}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 -apple-system,Segoe UI,Roboto,sans-serif}
.wrap{max-width:1000px;margin:0 auto;padding:28px 20px 60px}
h1{font-size:22px;margin:0 0 4px}.sub{color:var(--mut);margin:0 0 20px}
.strip{display:flex;gap:14px;flex-wrap:wrap;margin:0 0 22px}
.stat{background:var(--card);border:1px solid var(--edge);border-radius:12px;padding:12px 16px;min-width:120px}
.stat .n{font-size:22px;font-weight:700}.stat .l{color:var(--mut);font-size:12px}
h2{font-size:14px;text-transform:uppercase;letter-spacing:.05em;color:var(--mut);margin:22px 0 10px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:12px}
.tile{background:var(--card);border:1px solid var(--edge);border-left:4px solid var(--mut);border-radius:10px;padding:12px 14px}
.tile.ok{border-left-color:var(--ok)}.tile.warn{border-left-color:var(--warn)}.tile.red{border-left-color:var(--red)}
.tile .nm{font-weight:600;font-size:13.5px}.tile .dt{color:var(--mut);font-size:12px;margin-top:3px}
.dot{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px;vertical-align:middle}
.dot.ok{background:var(--ok)}.dot.warn{background:var(--warn)}.dot.red{background:var(--red)}
.foot{color:var(--mut);font-size:12px;margin-top:26px}
"""


def _read(name, default):
    try:
        return json.load(open(os.path.join(STATE_DIR, name)))
    except Exception:
        return default


def _sev_class(sev):
    return {"OK": "ok", "WARN": "warn", "RED": "red"}.get(sev, "warn")


def render():
    status = _read("sentinel-status.json", {"summary": {}, "checks": [], "ts": "—"})
    up = _read("uptime-summary.json", {})
    checks = status.get("checks", [])
    domains = CFG.get("cockpit", {}).get("domains") or [{"name": "Checks", "match": ""}]
    title = CFG.get("cockpit", {}).get("title", "Estate Status")

    strip = ""
    for label, key, suf in [("uptime 24h", "uptime_24h", "%"), ("uptime 7d", "uptime_7d", "%"),
                            ("incidents 7d", "incidents_7d", ""), ("MTTR", "mttr_min", "m"),
                            ("green streak", "green_streak_min", "m")]:
        v = up.get(key)
        if v is not None:
            strip += f'<div class="stat"><div class="n">{html.escape(str(v))}{suf}</div><div class="l">{label}</div></div>'

    assigned, sections = set(), ""
    for dom in domains:
        match = dom.get("match", "")
        tiles = [c for c in checks if match in c["name"] and id(c) not in assigned]
        for c in tiles:
            assigned.add(id(c))
        if not tiles:
            continue
        cards = ""
        for c in tiles:
            cl = _sev_class(c["sev"])
            cards += (f'<div class="tile {cl}"><div class="nm"><span class="dot {cl}"></span>'
                      f'{html.escape(c["name"])}</div><div class="dt">{html.escape(c["detail"])}</div></div>')
        sections += f'<h2>{html.escape(dom["name"])}</h2><div class="grid">{cards}</div>'
    leftover = [c for c in checks if id(c) not in assigned]
    if leftover:
        cards = "".join(f'<div class="tile {_sev_class(c["sev"])}"><div class="nm">'
                        f'<span class="dot {_sev_class(c["sev"])}"></span>{html.escape(c["name"])}</div>'
                        f'<div class="dt">{html.escape(c["detail"])}</div></div>' for c in leftover)
        sections += f'<h2>Other</h2><div class="grid">{cards}</div>'

    s = status.get("summary", {})
    sub = (f'{s.get("OK", 0)} ok &middot; {s.get("WARN", 0)} warn &middot; '
           f'{s.get("RED", 0)} red &middot; last check {html.escape(status.get("ts", "—"))}')
    return (f'<!doctype html><html><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<meta http-equiv="refresh" content="60"><title>{html.escape(title)}</title>'
            f'<style>{CSS}</style></head><body><div class="wrap">'
            f'<h1>{html.escape(title)}</h1><p class="sub">{sub}</p>'
            f'<div class="strip">{strip}</div>{sections}'
            f'<div class="foot">Green = the check passed on its last run. '
            f'Powered by estate-sentinel.</div></div></body></html>')


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path.startswith("/status.json"):
            body = json.dumps(_read("sentinel-status.json", {})).encode()
            ctype = "application/json"
        else:
            body = render().encode()
            ctype = "text/html; charset=utf-8"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


def main():
    global CFG, STATE_DIR
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default="config.yml")
    ap.add_argument("--port", type=int, default=8093)
    ap.add_argument("--bind", default="127.0.0.1")
    args = ap.parse_args()
    CFG = _config.load(args.config)
    STATE_DIR = CFG["_state_dir"]
    print(f"cockpit on http://{args.bind}:{args.port}  (state: {STATE_DIR})")
    ThreadingHTTPServer((args.bind, args.port), Handler).serve_forever()


if __name__ == "__main__":
    main()
