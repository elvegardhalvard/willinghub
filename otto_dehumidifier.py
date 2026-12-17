"""Local-only control of the verified eeese Otto datapoints."""
import ipaddress
import os
import threading
import time


class OttoError(Exception):
    pass


WRITE_DPS = {"power": 1, "target_humidity": 2, "swing": 8, "child_lock": 16, "timer": 17}
TIMER_OPTIONS = ("cancel", "1h", "2h", "3h")


def valid(field, value):
    if field in ("power", "swing", "child_lock"):
        return type(value) is bool
    if field == "target_humidity":
        return type(value) is int and 25 <= value <= 80 and value % 5 == 0
    if field == "timer":
        return isinstance(value, str) and value in TIMER_OPTIONS
    return False


def parse_status(raw):
    dps = raw.get("dps") if isinstance(raw, dict) and "Error" not in raw else None
    if not isinstance(dps, dict) or type(dps.get("1")) is not bool:
        raise OttoError("Ingen gyldig status fra Otto")
    values = {field: dps.get(str(dp)) if valid(field, dps.get(str(dp))) else None
              for field, dp in WRITE_DPS.items()}
    humidity = dps.get("6")
    mode = dps.get("5")
    fault = dps.get("19")
    return dict(values, configured=True, online=True,
                humidity=humidity if type(humidity) is int and 0 <= humidity <= 100 else None,
                mode=mode if isinstance(mode, str) else None,
                anion=dps.get("10") if type(dps.get("10")) is bool else None,
                fault=fault if type(fault) is int and fault >= 0 else None,
                error=None)


def make_device(device_id, address, key):
    try:
        import tinytuya
    except ImportError as exc:
        raise OttoError("TinyTuya er ikke installert på Pi-en") from exc
    device = tinytuya.Device(device_id, address, key)
    device.set_version(3.3)
    device.set_socketPersistent(False)
    device.set_socketTimeout(3)
    device.set_socketRetryLimit(1)
    return device


class Otto:
    def __init__(self, address="", device_id="", key="", factory=make_device, sleep=time.sleep):
        self.address = address.strip()
        self.device_id = device_id.strip()
        self.key = key
        self.factory = factory
        self.sleep = sleep
        self.lock = threading.Lock()
        try:
            ip = ipaddress.IPv4Address(self.address)
            self.configured = bool(self.device_id and len(self.key.encode("utf-8")) == 16
                                   and ip.is_private and not ip.is_loopback
                                   and not ip.is_link_local and not ip.is_unspecified)
        except ValueError:
            self.configured = False

    def device(self):
        if not self.configured:
            raise OttoError("Otto er ikke konfigurert")
        try:
            return self.factory(self.device_id, self.address, self.key)
        except OttoError:
            raise
        except Exception as exc:
            raise OttoError("Kunne ikke koble til Otto") from exc

    @staticmethod
    def read(device):
        try:
            return parse_status(device.status())
        except OttoError:
            raise
        except Exception as exc:
            raise OttoError("Otto svarer ikke") from exc

    def offline(self, error):
        return dict.fromkeys([*WRITE_DPS, "humidity", "mode", "anion", "fault"], None) | {
            "configured": self.configured, "online": False, "error": error}

    def status(self):
        with self.lock:
            return self.read(self.device())

    def set(self, field, value):
        if not valid(field, value):
            raise ValueError("Ugyldig Otto-innstilling")
        with self.lock:
            device = self.device()
            before = self.read(device)
            if before[field] == value:
                return before
            if field == "power" and value and before["fault"] not in (None, 0):
                raise OttoError("Otto melder feil; oppstart er blokkert")
            if before[field] is None:
                raise OttoError("Innstillingen støttes ikke i gjeldende status")
            try:
                result = device.set_value(WRITE_DPS[field], value)
            except Exception as exc:
                raise OttoError("Kommando ikke bekreftet") from exc
            # A command reply is not proof of actual state. Confirm by reading DPS again.
            self.sleep(0.4)
            actual = self.read(device)
            if actual[field] != value:
                self.sleep(0.5)
                actual = self.read(device)
            if actual[field] != value:
                raise OttoError("Otto bekreftet ikke ønsket innstilling")
            return actual


def init_otto(app, otto=None):
    from flask import jsonify, request
    if otto is None:
        otto = Otto(os.environ.get("OTTO_ADDRESS", ""), os.environ.get("OTTO_DEVICE_ID", ""),
                    os.environ.get("OTTO_LOCAL_KEY", ""))

    def response(data, status=200):
        result = jsonify(data)
        result.headers["Cache-Control"] = "no-store"
        return result, status

    @app.get("/api/otto")
    def otto_status():
        try:
            return response(otto.status())
        except OttoError as exc:
            return response(otto.offline(str(exc)))

    @app.post("/api/otto")
    def otto_set():
        if request.headers.get("Sec-Fetch-Site") == "cross-site":
            return response({"error": "Cross-site control denied"}, 403)
        payload = request.get_json(silent=True) if request.is_json else None
        if not isinstance(payload, dict) or len(payload) != 1:
            return response({"error": "Én innstilling kreves"}, 400)
        field, value = next(iter(payload.items()))
        if not valid(field, value):
            return response({"error": "Ugyldig innstilling"}, 400)
        try:
            return response(otto.set(field, value))
        except OttoError as exc:
            return response(otto.offline(str(exc)), 503)
