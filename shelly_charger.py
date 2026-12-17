"""Local, explicit Shelly Gen3 control for the AC battery charger."""
import ipaddress
import json
import math
import os
import threading
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler
from urllib.error import URLError


class PlugError(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def numeric(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) else None


def http_json(address, path, payload=None):
    opener = build_opener(ProxyHandler({}), NoRedirect())
    body = json.dumps(payload).encode() if payload is not None else None
    req = Request(f"http://{address}{path}", data=body,
                  headers={"Content-Type": "application/json"} if body else {})
    try:
        with opener.open(req, timeout=3) as response:
            result = json.loads(response.read(65536))
    except (OSError, URLError, ValueError) as exc:
        raise PlugError("Smartpluggen svarer ikke") from exc
    if not isinstance(result, dict) or "error" in result:
        raise PlugError("Ugyldig svar fra smartpluggen")
    return result


class ChargerPlug:
    def __init__(self, address="", device_id="", transport=http_json):
        self.address = address.strip()
        self.device_id = device_id.strip().lower()
        self.transport = transport
        self.lock = threading.Lock()
        try:
            ip = ipaddress.IPv4Address(self.address)
            self.configured = bool(self.device_id and ip.is_private and not ip.is_loopback
                                   and not ip.is_unspecified and not ip.is_link_local)
        except ValueError:
            self.configured = False

    def offline(self, message):
        return {"configured": self.configured, "online": False, "output": None,
                "power_w": None, "voltage_v": None, "current_a": None,
                "energy_kwh": None, "error": message}

    def verify_identity(self):
        if not self.configured:
            raise PlugError("Smartplugg ikke konfigurert")
        identity = self.transport(self.address, "/shelly")
        if str(identity.get("id", "")).lower() != self.device_id or identity.get("gen") not in (2, 3, 4):
            raise PlugError("Uventet enhet på smartpluggens IP-adresse")

    def read_switch(self):
        raw = self.transport(self.address, "/rpc/Switch.GetStatus?id=0")
        if raw.get("id") != 0 or type(raw.get("output")) is not bool:
            raise PlugError("Kunne ikke bekrefte reléstatus")
        energy = raw.get("aenergy")
        wh = numeric(energy.get("total")) if isinstance(energy, dict) else None
        errors = raw.get("errors")
        return {"configured": True, "online": True, "output": raw["output"],
                "power_w": numeric(raw.get("apower")), "voltage_v": numeric(raw.get("voltage")),
                "current_a": numeric(raw.get("current")), "energy_kwh": wh / 1000 if wh is not None else None,
                "error": ", ".join(str(e) for e in errors) if isinstance(errors, list) and errors else None}

    def status(self):
        with self.lock:
            self.verify_identity()
            return self.read_switch()

    def set_power(self, on):
        with self.lock:
            self.verify_identity()
            # Explicit requested state, never toggle or retry a failed write.
            current = self.read_switch()
            if current["output"] == on:
                return current
            if on and current["error"]:
                raise PlugError("Smartpluggen melder feil; kan ikke slå på")
            self.transport(self.address, "/rpc", {"id": 1, "method": "Switch.Set", "params": {"id": 0, "on": on}})
            actual = self.read_switch()
            if actual["output"] != on:
                raise PlugError("Smartpluggen bekreftet ikke ønsket reléstatus")
            return actual


def init_charger_plug(app, plug=None):
    from flask import jsonify, request
    if plug is None:
        plug = ChargerPlug(os.environ.get("SHELLY_CHARGER_ADDRESS", ""),
                           os.environ.get("SHELLY_CHARGER_ID", ""))

    @app.get("/api/charger-plug")
    def charger_plug_status():
        try:
            response = jsonify(plug.status())
        except PlugError as exc:
            response = jsonify(plug.offline(str(exc)))
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.post("/api/charger-plug")
    def charger_plug_set():
        # JSON only, no cross-origin browser writes. The hub is private/Tailscale-only.
        if request.headers.get("Sec-Fetch-Site") == "cross-site":
            return jsonify(error="Cross-site control denied"), 403
        payload = request.get_json(silent=True) if request.is_json else None
        if not isinstance(payload, dict) or type(payload.get("on")) is not bool:
            return jsonify(error="Expected JSON boolean on"), 400
        try:
            response = jsonify(plug.set_power(payload["on"]))
            response.headers["Cache-Control"] = "no-store"
            return response
        except PlugError as exc:
            return jsonify(plug.offline(str(exc))), 503
