"""Monitor the anchor using local gpsd and play alerts through ALSA."""
import io
import json
import math
import os
import socket
import sqlite3
import struct
import subprocess
import threading
import time
import wave

from flask import jsonify, request


def coordinate(lat, lon):
    if (type(lat) not in (int, float) or type(lon) not in (int, float)
            or not -90 <= lat <= 90 or not -180 <= lon <= 180):
        raise ValueError("Ugyldige koordinater")
    return lat, lon


def distance_m(first, second):
    lat1, lon1 = map(math.radians, first)
    lat2, lon2 = map(math.radians, second)
    a = math.sin((lat2 - lat1) / 2) ** 2
    a += math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return 12_742_000 * math.asin(min(1, math.sqrt(a)))


def alarm_wave():
    rate = 16000
    output = io.BytesIO()
    with wave.open(output, "wb") as wav:
        wav.setparams((2, 2, rate, 0, "NONE", "not compressed"))
        frames = bytearray()
        for index in range(rate * 2):
            segment, offset = divmod(index, rate // 4)
            frequency = 880 if segment % 2 == 0 else 1175
            envelope = min(1, offset / 80, (rate // 4 - offset) / 80)
            sample = int(26000 * envelope * math.sin(math.tau * frequency * offset / rate))
            if segment in (3, 7):
                sample = 0
            frames.extend(struct.pack("<hh", sample, sample))
        wav.writeframes(frames)
    return output.getvalue()


class AnchorAlarm:
    def __init__(self, db_path):
        self.db_path = db_path
        self.lock = threading.Lock()
        self.fix = None
        self.fix_at = 0
        self.anchor = None
        self.alarm = None
        self.audio_error = False
        self.test_pending = False
        self.armed_at = time.monotonic()
        self.sound = alarm_wave()
        self.device = os.environ.get("ANCHOR_AUDIO_DEVICE", "plughw:CARD=Headphones,DEV=0")
        with sqlite3.connect(db_path) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS anchor_alarm
                          (id INTEGER PRIMARY KEY CHECK (id = 1), lat REAL, lon REAL, radius REAL)""")
            self.anchor = db.execute("SELECT lat, lon, radius FROM anchor_alarm WHERE id = 1").fetchone()

    def set_anchor(self, anchor):
        with self.lock:
            if anchor is not None and self.position(time.monotonic()) is None:
                raise ValueError("Venter på en gyldig GPS-posisjon")
            with sqlite3.connect(self.db_path) as db:
                if anchor is None:
                    db.execute("DELETE FROM anchor_alarm WHERE id = 1")
                else:
                    db.execute("INSERT OR REPLACE INTO anchor_alarm VALUES (1, ?, ?, ?)", anchor)
            self.anchor = anchor
            self.alarm = None
            self.armed_at = time.monotonic()

    def position(self, now):
        return self.fix if now - self.fix_at <= 10 else None

    def status(self, now):
        position = self.position(now)
        distance = distance_m(self.anchor[:2], position) if self.anchor and position else None
        return dict(anchor=self.anchor, position=position, distance=distance,
                    alarm=self.alarm, audio_error=self.audio_error)

    def gps_worker(self):
        while True:
            try:
                with socket.create_connection(("127.0.0.1", 2947), timeout=10) as connection:
                    connection.sendall(b'?WATCH={"enable":true,"json":true};\n')
                    with connection.makefile("rb") as messages:
                        for line in messages:
                            try:
                                report = json.loads(line)
                                if report.get("class") != "TPV":
                                    continue
                                if report.get("mode") not in (2, 3):
                                    with self.lock:
                                        self.fix = None
                                    continue
                                fix = coordinate(report.get("lat"), report.get("lon"))
                            except (ValueError, AttributeError):
                                continue
                            with self.lock:
                                self.fix = fix
                                self.fix_at = time.monotonic()
            except OSError:
                pass
            time.sleep(2)

    def monitor_worker(self, logger):
        while True:
            now = time.monotonic()
            with self.lock:
                state = self.status(now)
                if self.anchor and not self.alarm:
                    if state["distance"] is not None and state["distance"] > self.anchor[2]:
                        self.alarm = "outside"
                    elif state["position"] is None and now - self.armed_at >= 10:
                        self.alarm = "gps_lost"
                play = self.alarm or self.test_pending
                self.test_pending = False
            if play:
                try:
                    subprocess.run(["aplay", "-q", "-D", self.device], input=self.sound,
                                   capture_output=True, check=True, timeout=5)
                except (OSError, subprocess.SubprocessError) as error:
                    with self.lock:
                        if not self.audio_error:
                            logger.error("Kunne ikke spille ankeralarm: %s", error)
                        self.audio_error = True
                else:
                    with self.lock:
                        self.audio_error = False
            time.sleep(1)


def init_anchor_alarm(app, db_path):
    alarm = AnchorAlarm(db_path)

    @app.get("/api/anchor-alarm")
    def anchor_status():
        with alarm.lock:
            return jsonify(alarm.status(time.monotonic()))

    @app.post("/api/anchor-alarm")
    def anchor_action():
        # Require JSON so cross-origin HTML forms cannot change the alarm.
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error="Ugyldig forespørsel"), 400
        try:
            action = data.get("action")
            if action == "arm":
                lat, lon = coordinate(data.get("lat"), data.get("lon"))
                radius = data.get("radius")
                if type(radius) not in (int, float) or not 5 <= radius <= 100:
                    raise ValueError("Radius må være mellom 5 og 100 m")
                alarm.set_anchor((lat, lon, radius))
            elif action == "stop":
                alarm.set_anchor(None)
            elif action == "test":
                with alarm.lock:
                    if not alarm.test_pending:
                        alarm.audio_error = False
                        alarm.test_pending = True
            else:
                raise ValueError("Ukjent handling")
        except ValueError as error:
            return jsonify(error=str(error)), 400
        return anchor_status()

    return alarm
