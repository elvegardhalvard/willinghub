"""Loopback-only administration API, served separately from Willing Hub."""
import hmac
import os
import subprocess
from pathlib import Path

from flask import Flask, jsonify, request

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 1024
ROOT = Path(__file__).resolve().parent
COMMANDS = {
    "backup-now": ("/usr/bin/systemctl", "--no-block", "start", "willinghub-backup-manual.service"),
    "backup-pause": ("/usr/bin/systemctl", "disable", "--now", "willinghub-backup.timer"),
    "backup-resume": ("/usr/bin/systemctl", "enable", "--now", "willinghub-backup.timer"),
    "restart-hub": ("/usr/bin/systemctl", "--no-block", "restart", "willinghub.service"),
    "reboot": ("/usr/bin/systemctl", "--no-block", "reboot"),
    "poweroff": ("/usr/bin/systemctl", "--no-block", "poweroff"),
}


@app.before_request
def authorize():
    login = os.environ.get("WILLING_ADMIN_LOGIN")
    origin = os.environ.get("WILLING_ADMIN_ORIGIN")
    secret = os.environ.get("WILLING_ADMIN_PASSWORD")
    if not login or not origin or not secret:
        return jsonify(error="Admin not configured"), 503
    provided = request.headers.get("X-Willing-Admin", "")
    if (
        request.remote_addr != "127.0.0.1"
        or request.headers.get("Tailscale-User-Login") != login
        or request.headers.get("Origin") != origin
        or not request.is_json
        or not hmac.compare_digest(provided.encode(), secret.encode())
    ):
        return jsonify(error="Forbidden"), 403


@app.after_request
def prevent_caching(response):
    response.headers["Cache-Control"] = "no-store"
    return response


@app.post("/status")
@app.post("/admin/status")
def status():
    try:
        service = subprocess.run(
            ["/usr/bin/systemctl", "is-active", "willinghub.service"],
            capture_output=True, text=True, timeout=4,
        ).stdout.strip()
        version = subprocess.run(
            ["/usr/bin/git", "rev-parse", "--short", "HEAD"],
            cwd=ROOT, capture_output=True, text=True, timeout=4,
        ).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return jsonify(error="Status unavailable"), 503
    return jsonify(service=service or "Ukjent", version=version or "Ukjent")


@app.post("/backup-settings")
@app.post("/admin/backup-settings")
def backup_settings():
    import json
    body = request.get_json(silent=True)
    keys = ("upload_mb", "monthly_mb", "bandwidth_kbs")
    if not isinstance(body, dict) or set(body) != set(keys) or any(
        type(body[k]) is not int or not 1 <= body[k] <= 10000 for k in keys
    ):
        return jsonify(error="Invalid settings"), 400
    try:
        result = subprocess.run(["/usr/bin/sudo", "-n", "/usr/bin/python3", "-I",
            "/usr/local/lib/willinghub-backup/settings.py"], input=json.dumps(body),
            text=True, capture_output=True, timeout=8)
        if result.returncode:
            return jsonify(error="Settings rejected"), 503
        return jsonify(saved=True)
    except (OSError, subprocess.TimeoutExpired):
        return jsonify(error="Settings unavailable"), 503


@app.post("/backup-status")
@app.post("/admin/backup-status")
def backup_status():
    import json
    def systemctl(*args):
        return subprocess.run(["/usr/bin/systemctl", *args], capture_output=True,
                              text=True, timeout=4).stdout.strip()
    try:
        state = Path("/var/lib/willinghub-backup-public/status.json")
        data = json.loads(state.read_text()) if state.exists() else {}
        settings = Path("/var/lib/willinghub-backup-public/settings.json")
        if settings.exists():
            data.update(json.loads(settings.read_text()))
        data["timer"] = systemctl("is-enabled", "willinghub-backup.timer")
        data["next"] = systemctl("show", "-p", "NextElapseUSecRealtime", "--value", "willinghub-backup.timer")
        data["running"] = any(systemctl("is-active", unit) in ("active", "activating")
                              for unit in ("willinghub-backup.service", "willinghub-backup-manual.service"))
        return jsonify(data)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return jsonify(error="Backup status unavailable"), 503


@app.post("/action")
@app.post("/admin/action")
def action():
    body = request.get_json(silent=True)
    action_name = body.get("action") if isinstance(body, dict) else None
    command = COMMANDS.get(action_name) if isinstance(action_name, str) else None
    if command is None:
        return jsonify(error="Unknown action"), 400
    try:
        result = subprocess.run(
            ["/usr/bin/sudo", "-n", *command],
            capture_output=True, timeout=8,
        )
    except (OSError, subprocess.TimeoutExpired):
        return jsonify(error="Command unavailable"), 503
    if result.returncode:
        return jsonify(error="Command denied or failed"), 503
    return jsonify(accepted=True), 202


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5001, debug=False, use_reloader=False)
