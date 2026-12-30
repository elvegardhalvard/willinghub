"""One BLE scanner for Victron Instant Readout and Shelly BTHome advertisements."""
import asyncio
from collections import deque
import math
import os
import threading
import time

from shelly_climate import BTHOME_UUID

VIC = 0x02E1
NAMES = ("SMARTSHUNT", "SMARTSOLAR", "BLUE_SMART")
QUIET_SECONDS = 180
PARTIAL_QUIET_SECONDS = 300
PARTIAL_COOLDOWN = 600
START_TIMEOUT = 20
STOP_TIMEOUT = 8


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def decode_victron(raw, key):
    # Same parser and payload mapping as the pinned victron-ble 0.9.3 CLI,
    # but without the CLI's independent scanners or keys in process arguments.
    from victron_ble.devices import detect_device_type
    from victron_ble.scanner import DeviceDataEncoder

    parser = detect_device_type(raw)
    if parser is None:
        return None
    return DeviceDataEncoder().default(parser(key).parse(raw))


def valid_payload(name, payload):
    if not isinstance(payload, dict):
        return False
    if name == "SMARTSHUNT":
        return finite(payload.get("voltage")) and finite(payload.get("current"))
    if name == "SMARTSOLAR":
        return finite(payload.get("solar_power"))
    return finite(payload.get("output_voltage1")) or finite(payload.get("output_current1"))


class BLEMonitor:
    def __init__(self, updates, climate, logger, *, env=None, decoder=decode_victron,
                 scanner_factory=None, clock=time.monotonic):
        self.logger = logger
        self.climate = climate
        self.decoder = decoder
        self.scanner_factory = scanner_factory
        self.clock = clock
        self.stop_event = threading.Event()
        self.lock = threading.Lock()
        self.devices = {}
        self.configured = set()
        self.configuration_errors = set()
        env = os.environ if env is None else env
        for name in NAMES:
            address = env.get(name + "_ADDRESS", "").strip().upper()
            key = env.get(name + "_KEY", "").strip()
            if address or key:
                self.configured.add(name)
                try:
                    valid_key = len(bytes.fromhex(key)) == 16 and len(key) == 32
                except ValueError:
                    valid_key = False
                if not address or not valid_key or address in self.devices or name not in updates:
                    self.configuration_errors.add(name)
                    logger.warning("BLE: ugyldig eller ufullstendig konfigurasjon for %s", name)
                    continue
                self.devices[address] = (name, key, updates[name])
        self.rooms = {address: room for room, address in climate.addresses.items()}
        self.configured.update("shelly_" + room for room in self.rooms.values())
        self.recent = {name: deque(maxlen=32) for name, _, _ in self.devices.values()}
        self.last = {}
        self.errors = {}
        self.state = "waiting"
        self.attempts = 0
        self.last_error = None
        self.last_recovery = None
        self.partial_attempted = set()
        self.last_partial_restart = None
        # A mains-powered charger can legitimately be powered off for weeks.
        self.expected = ({name for name, _, _ in self.devices.values()}
                         | {"shelly_" + room for room in self.rooms.values()}) - {"BLUE_SMART"}

    def _mark(self, name):
        with self.lock:
            self.last[name] = self.clock()
            self.errors.pop(name, None)
            self.partial_attempted.discard(name)

    def _error(self, name, reason):
        # Log a transition only. No advertisement bytes, MAC addresses or keys.
        with self.lock:
            changed = self.errors.get(name) != reason
            self.errors[name] = reason
        if changed:
            self.logger.warning("BLE: %s: %s", name, reason)

    def receive(self, device, advertisement):
        address = device.address.upper()
        if address in self.devices:
            name, key, update = self.devices[address]
            raw = advertisement.manufacturer_data.get(VIC)
            if raw and raw.startswith(b"\x10") and raw not in self.recent[name]:
                try:
                    payload = self.decoder(raw, key)
                    if not valid_payload(name, payload):
                        self._error(name, "Ufullstendig eller ukjent måling")
                        return
                    # Preserve the existing CLI behavior of omitting null fields.
                    update({k: v for k, v in payload.items() if v is not None})
                    self.recent[name].append(raw)
                    self._mark(name)
                except Exception as exc:
                    self._error(name, type(exc).__name__)
        if address in self.rooms:
            name = "shelly_" + self.rooms[address]
            data = advertisement.service_data.get(BTHOME_UUID)
            if data is not None:
                try:
                    if self.climate.receive(address, data):
                        self._mark(name)
                except Exception as exc:
                    self._error(name, type(exc).__name__)

    def snapshot(self):
        with self.lock:
            now = self.clock()
            devices = {}
            for name in sorted(self.configured):
                age = max(0, now - self.last[name]) if name in self.last else None
                limit = 180 if name.startswith("shelly_") else 60
                devices[name] = {
                    "age_seconds": round(age, 1) if age is not None else None,
                    "fresh": age is not None and age < limit,
                    "expected": name in self.expected,
                    "error": "Ugyldig konfigurasjon" if name in self.configuration_errors else self.errors.get(name),
                }
            return {"state": self.state, "scan_attempts": self.attempts,
                    "last_error": self.last_error, "last_recovery": self.last_recovery,
                    "devices": devices}

    def _set_state(self, state, error=None):
        with self.lock:
            self.state = state
            self.last_error = error
            if error is not None:
                self.last_recovery = error

    def _recovery_reason(self, started):
        """Recycle once per individual outage, with a global cooldown.

        An absent sensor must not continuously interrupt healthy sensors.
        Full scanner silence retains the existing retry/backoff behavior.
        """
        with self.lock:
            now = self.clock()
            last = max(self.last.values(), default=started)
            if now - max(started, last) >= QUIET_SECONDS:
                return "Ingen nye BLE-målinger i 180 sekunder"
            if (self.last_partial_restart is not None
                    and now - self.last_partial_restart < PARTIAL_COOLDOWN):
                return None
            stale = {name for name in self.expected - self.partial_attempted
                     if now - max(started, self.last.get(name, started)) >= PARTIAL_QUIET_SECONDS}
            if stale:
                self.partial_attempted.update(stale)
                self.last_partial_restart = now
                return "BLE delvis utfall: " + ", ".join(sorted(stale))
        return None

    async def _session(self):
        if self.scanner_factory is None:
            from bleak import BleakScanner
            factory = BleakScanner
        else:
            factory = self.scanner_factory
        scanner = factory(detection_callback=self.receive)
        started = self.clock()
        try:
            await asyncio.wait_for(scanner.start(), START_TIMEOUT)
            self._set_state("scanning")
            self.logger.info("BLE: felles skanner startet")
            while not self.stop_event.is_set():
                reason = self._recovery_reason(started)
                if reason:
                    return reason
                await asyncio.sleep(1)
            return None
        finally:
            # Also attempt cleanup when start failed after partially opening BlueZ.
            try:
                await asyncio.wait_for(scanner.stop(), STOP_TIMEOUT)
            except Exception as exc:
                self.logger.warning("BLE: avslutning av skanner: %s", type(exc).__name__)

    def stop(self):
        self.stop_event.set()

    def run(self):
        if not self.devices and not self.rooms:
            self._set_state("not_configured")
            return
        delay = 3
        while not self.stop_event.is_set():
            with self.lock:
                self.attempts += 1
                self.state = "starting"
                before = max(self.last.values(), default=-1)
            try:
                reason = asyncio.run(self._session())
            except Exception as exc:
                reason = type(exc).__name__
            if self.stop_event.is_set():
                break
            with self.lock:
                recovered = max(self.last.values(), default=-1) > before
            if recovered:
                delay = 3
            self._set_state("retrying", reason or "Skanner avsluttet")
            self.logger.warning("BLE: %s; prøver igjen om %s sekunder", reason, delay)
            self.stop_event.wait(delay)
            delay = min(60, delay * 2)
        self._set_state("stopped")
