"""Shared read-only gpsd client. Never treat replayed TPVs as new fixes."""
import datetime
import json
import math
import socket
import threading
import time


def number(value, minimum=None, maximum=None):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    if minimum is not None and value < minimum or maximum is not None and value > maximum:
        return None
    return value


def gps_timestamp(value):
    try:
        dt = datetime.datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.timestamp() if dt.tzinfo is not None else None
    except (ValueError, TypeError, AttributeError, OverflowError, OSError):
        return None


class GPSMonitor:
    def __init__(self, clock=time.time, monotonic=time.monotonic):
        self.clock = clock
        self.monotonic = monotonic
        self.lock = threading.Lock()
        self.fix = None
        self.fix_tick = None
        self.latest_stamp = None
        self.no_fix_tick = None
        self.sky = {}
        self.connected = False

    def ingest(self, message):
        if not isinstance(message, dict):
            return
        tick = self.monotonic()
        with self.lock:
            if message.get("class") == "SKY":
                for key in ("hdop", "uSat", "nSat"):
                    value = number(message.get(key), 0)
                    if value is not None:
                        self.sky[key] = (value, tick)
                return
            if message.get("class") != "TPV":
                return
            mode = message.get("mode")
            stamp = gps_timestamp(message.get("time"))
            if stamp is not None:
                age = self.clock() - stamp
                # Reject gpsd's initial cached report and implausibly future fixes.
                if age > 15 or age < -5 or (self.latest_stamp is not None and stamp < self.latest_stamp):
                    return
            if type(mode) is not int:
                return
            if mode == 1:
                if stamp is None or stamp != self.latest_stamp:
                    self.no_fix_tick = tick
                    if stamp is not None:
                        self.latest_stamp = stamp
                elif self.no_fix_tick is None:
                    self.no_fix_tick = tick
                return
            if mode not in (2, 3) or stamp is None:
                return
            lat = number(message.get("lat"), -90, 90)
            lon = number(message.get("lon"), -180, 180)
            if lat is None or lon is None:
                return
            new = stamp != self.latest_stamp
            if not new and (self.no_fix_tick is not None or self.fix is None):
                return
            if new:
                self.latest_stamp = stamp
                self.fix_tick = tick - max(0, age)
                self.no_fix_tick = None
                self.fix = {"lat": lat, "lon": lon, "time": message["time"], "mode": mode}
            # gpsd sends several TPVs for the same epoch. Enrich but do not renew it.
            self.fix.update(lat=lat, lon=lon, mode=mode)
            for key, lo, hi in (("speed", 0, None), ("track", 0, 360),
                                ("eph", 0, None), ("altMSL", None, None)):
                value = number(message.get(key), lo, hi)
                if value is not None:
                    self.fix[key] = value

    def snapshot(self):
        with self.lock:
            now = self.monotonic()
            age = None if self.fix_tick is None else max(0, now - self.fix_tick)
            searching = self.no_fix_tick is not None and now - self.no_fix_tick <= 15
            if searching:
                state = "searching"
            elif self.no_fix_tick is not None:
                state = "lost"
            elif age is None:
                state = "unavailable"
            elif age <= 5:
                state = "connected"
            elif age <= 15:
                state = "delayed"
            else:
                state = "lost"
            fix = dict(self.fix or {})
            sky = {key: value for key, (value, seen) in self.sky.items() if now - seen <= 15}
            fresh = state == "connected"
            return {
                "status": state, "fresh": fresh, "gpsd_connected": self.connected,
                "age_seconds": round(age, 1) if age is not None else None,
                "lat": fix.get("lat"), "lon": fix.get("lon"), "time": fix.get("time"),
                "mode": fix.get("mode") if fresh else (1 if searching else None),
                "speed_knots": fix["speed"] * 3600 / 1852 if fresh and "speed" in fix else None,
                "course": fix.get("track") if fresh and fix.get("speed", 0) >= 0.25 else None,
                "horizontal_error_m": fix.get("eph") if fresh else None,
                "hdop": sky.get("hdop") if fresh else None,
                "satellites_used": sky.get("uSat") if fresh else None,
                "satellites_visible": sky.get("nSat") if fresh else None,
            }

    def run(self):
        # GPSD owns the serial port. No access to USB or Garmin from Willing Hub.
        while True:
            try:
                with socket.create_connection(("127.0.0.1", 2947), timeout=3) as sock:
                    sock.settimeout(20)
                    sock.sendall(b'?WATCH={"enable":true,"json":true};\n')
                    with self.lock:
                        self.connected = True
                    buf = b""
                    while True:
                        chunk = sock.recv(8192)
                        if not chunk:
                            break
                        buf += chunk
                        while b"\n" in buf:
                            line, buf = buf.split(b"\n", 1)
                            try:
                                self.ingest(json.loads(line))
                            except (ValueError, UnicodeError):
                                continue
                        if len(buf) > 65536:
                            break
            except OSError:
                pass
            finally:
                with self.lock:
                    self.connected = False
            time.sleep(2)
