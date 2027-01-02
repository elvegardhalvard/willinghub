"""Read and bench-control the local WillingAutopilot ESP32 bridge."""
import http.client
import ipaddress
import json
import os
import threading
import time
from urllib.parse import urlencode

ALLOWED = frozenset(("standby", "lamp0", "lamp1", "lamp2", "lamp3"))
MOVEMENT = frozenset(("auto", "plus1", "minus1", "plus10", "minus10", "track"))
MODES = ("standby", "auto", "wind", "track", "other", "unknown")
OUTCOMES = ("none", "queued", "sending", "echo_ok", "bus_busy", "signal_error", "expired")
FRESH_MS = 3500
PRIVATE = tuple(ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))


class BridgeError(Exception):
    def __init__(self, code, status=503):
        self.code, self.status = code, status


def uint(value):
    return value if type(value) is int and 0 <= value <= 0xffffffff else None


def angle(value):
    return value if type(value) in (int, float) and 0 <= value < 360 else None


def blank(configured=False, error=None):
    return dict(configured=configured, online=False, fresh=False, mode="unknown",
                heading_deg=None, target_heading_deg=None, heading_age_ms=None,
                mode_age_ms=None, firmware=None, bench_mode=True, movement_enabled=False,
                rx_frames=None, rx_errors=None, rx_overflows=None, last_command=None,
                error=error)


def normalize(data, elapsed_ms=0):
    if (not isinstance(data, dict) or data.get("device") != "willing-autopilot"
            or data.get("firmware") != "0.1" or data.get("bench_mode") is not True
            or data.get("movement_enabled") is not False):
        raise BridgeError("incompatible_bridge")
    result = blank(True)
    result.update(online=True, firmware="0.1")
    for key in ("heading_age_ms", "mode_age_ms"):
        age = uint(data.get(key))
        result[key] = None if age is None else age + elapsed_ms
    h_age, m_age = result["heading_age_ms"], result["mode_age_ms"]
    if data.get("fresh") is True and h_age is not None and m_age is not None:
        if h_age <= FRESH_MS and m_age <= FRESH_MS:
            heading = angle(data.get("heading_deg"))
            mode = data.get("mode")
            if heading is not None and mode in MODES and mode != "unknown":
                result.update(fresh=True, heading_deg=heading, mode=mode)
                if mode in ("auto", "wind", "track"):
                    result["target_heading_deg"] = angle(data.get("target_heading_deg"))
    for key in ("rx_frames", "rx_errors", "rx_overflows"):
        result[key] = uint(data.get(key))
    command = data.get("last_command")
    if isinstance(command, dict):
        cid = uint(command.get("id"))
        name, state = command.get("name"), command.get("state")
        if cid is not None and isinstance(name, str) and name in ALLOWED | MOVEMENT | {"none"} and state in OUTCOMES:
            result["last_command"] = dict(id=cid, name=name, state=state, acknowledged=False)
    return result


def command_authorized(remote, login, origin, expected_login, expected_origin):
    return bool(expected_login and expected_origin and expected_origin.startswith("https://")
                and remote == "127.0.0.1" and login == expected_login and origin == expected_origin)


class Autopilot:
    def __init__(self, host, key):
        try:
            address = ipaddress.IPv4Address(host)
        except (ValueError, TypeError):
            address = None
        self.host = str(address) if address is not None and any(address in n for n in PRIVATE) else None
        self.key = key
        self.configured = bool(self.host and key and len(key) >= 24 and key.isascii()
                               and all(33 <= ord(c) <= 126 for c in key)
                               and key != "CHANGE_ME_TO_A_RANDOM_32_CHAR_KEY")
        self.lock = threading.Lock()

    def exchange(self, path, command=None):
        if not self.configured:
            raise BridgeError("not_configured")
        conn = http.client.HTTPConnection(self.host, 80, timeout=1.5)
        headers = {"X-API-Key": self.key, "Accept": "application/json"}
        body = None
        if command is not None:
            body = urlencode({"command": command})
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        try:
            conn.request("GET" if command is None else "POST", path, body=body, headers=headers)
            response = conn.getresponse()
            # No redirects, proxy, retries or unsolicited requests.
            if response.status == 401:
                raise BridgeError("bridge_auth_failed")
            if response.status in (409, 423, 429):
                raise BridgeError({409: "command_pending", 423: "movement_locked",
                                   429: "rate_limited"}[response.status], response.status)
            if response.status != (200 if command is None else 202):
                raise BridgeError("bridge_rejected", 502)
            raw = response.read(4097)
            if len(raw) > 4096:
                raise BridgeError("invalid_response", 502)
            return json.loads(raw)
        except (OSError, http.client.HTTPException, ValueError, RecursionError):
            raise BridgeError("bridge_unavailable" if command is None else "command_outcome_unknown", 503) from None
        finally:
            conn.close()

    def status(self):
        start = time.monotonic()
        try:
            data = self.exchange("/api/status")
            return normalize(data, int((time.monotonic() - start) * 1000))
        except BridgeError as exc:
            return blank(self.configured, exc.code)

    def command(self, name):
        if not isinstance(name, str) or name not in ALLOWED:
            raise BridgeError("movement_locked" if isinstance(name, str) and name in MOVEMENT
                              else "unknown_command", 423 if isinstance(name, str) and name in MOVEMENT else 400)
        if not self.lock.acquire(blocking=False):
            raise BridgeError("command_pending", 409)
        try:
            status = self.status()
            if not status["online"] or not status["fresh"]:
                raise BridgeError(status["error"] or "stale_status")
            last = status["last_command"]
            if last is None or last["state"] in ("queued", "sending"):
                raise BridgeError("command_pending", 409)
            data = self.exchange("/api/command", name)
            if not isinstance(data, dict) or data.get("state") != "queued" or not uint(data.get("id")):
                raise BridgeError("command_outcome_unknown", 502)
            return dict(id=data["id"], name=name, state="queued", acknowledged=False)
        finally:
            self.lock.release()


def init_autopilot(app):
    from flask import jsonify, request

    bridge = Autopilot(os.getenv("WILLING_AUTOPILOT_HOST"), os.getenv("WILLING_AUTOPILOT_API_KEY"))
    login = os.getenv("WILLING_AUTOPILOT_LOGIN")
    origin = os.getenv("WILLING_AUTOPILOT_ORIGIN")

    def permitted(browser_origin):
        return command_authorized(request.remote_addr, request.headers.get("Tailscale-User-Login"),
                                  browser_origin, login, origin)

    def reply(data, code=200):
        response = jsonify(data)
        response.headers["Cache-Control"] = "no-store"
        return response, code

    @app.get("/api/autopilot")
    def autopilot_status():
        result = bridge.status()
        result["control_allowed"] = permitted(origin)
        return reply(result)

    @app.post("/api/autopilot/command")
    def autopilot_command():
        if not permitted(request.headers.get("Origin")) or not request.is_json:
            return reply({"error": "forbidden"}, 403)
        if request.content_length is None or request.content_length > 256:
            return reply({"error": "invalid_request"}, 400)
        body = request.get_json(silent=True)
        if not isinstance(body, dict) or set(body) != {"command"}:
            return reply({"error": "invalid_request"}, 400)
        try:
            return reply(bridge.command(body["command"]), 202)
        except BridgeError as exc:
            return reply({"error": exc.code}, exc.status)
