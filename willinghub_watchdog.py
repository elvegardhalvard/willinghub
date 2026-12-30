#!/usr/bin/env python3
"""Out-of-process recovery for Raspberry Pi. Install a root-owned copy."""
import json
import logging
import os
from pathlib import Path
import re
import subprocess
import time
import urllib.request

LOG = logging.getLogger("willinghub-watchdog")
STATE = Path("/run/willinghub-watchdog/state.json")
MISSES = 3
COOLDOWN = 900
UUID = re.compile(r"^[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}$")
IFACE = re.compile(r"^[a-zA-Z0-9_.-]{1,15}$")


def command(*args, timeout=8):
    try:
        result = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return result.returncode, result.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return 127, ""


def local_health():
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open("http://127.0.0.1:5000/api/healthz", timeout=5) as response:
            data = json.loads(response.read(65536))
            return data if isinstance(data, dict) and data.get("alive") is True else None
    except (OSError, ValueError):
        return None


def internet_ok():
    # Verified TLS, no credentials, response body discarded. Any HTTPS response
    # proves the destination was reached, even if its root path returns 404.
    for url in ("https://controlplane.tailscale.com/", "https://www.cloudflare.com/cdn-cgi/trace"):
        code, _ = command("/usr/bin/curl", "--disable", "--noproxy", "*",
                          "--silent", "--max-time", "5", "--output", "/dev/null", url)
        if code == 0:
            return True
    return False


def unit_state(unit):
    return command("/usr/bin/systemctl", "is-active", unit)[1]


def tailscale_state():
    code, output = command("/usr/bin/tailscale", "status", "--json")
    # status may exit nonzero while still returning useful structured state
    try:
        data = json.loads(output)
        backend = data.get("BackendState")
        if backend in ("NeedsLogin", "NeedsMachineAuth", "Stopped"):
            return "manual"
        if backend == "Running" and (data.get("Self") or {}).get("Online") is not False:
            return "healthy"
        return "unhealthy"
    except (ValueError, AttributeError):
        return "unhealthy"


class Watchdog:
    def __init__(self, state, *, clock=time.monotonic, config=None):
        self.state = state
        self.clock = clock
        self.config = os.environ if config is None else config

    def observe(self, name, status):
        item = self.state.setdefault(name, {})
        if item.get("status") != status:
            LOG.info("%s: %s", name, status)
            item["status"] = status
        item["misses"] = item.get("misses", 0) + 1 if status == "unhealthy" else 0
        return item["misses"]

    def due(self, name, threshold=MISSES):
        item = self.state[name]
        last = item.get("last_action")
        return item["misses"] >= threshold and (last is None or self.clock() - last >= COOLDOWN)

    def action(self, name, *args):
        # Record the attempt even when the command fails. Never loop rapidly.
        self.state[name]["last_action"] = self.clock()
        LOG.warning("%s: forsøker gjenoppretting", name)
        code, _ = command(*args, timeout=65)
        LOG.warning("%s: gjenoppretting returnerte %s", name, code)

    def run(self):
        health = local_health()
        app = unit_state("willinghub.service")
        self.observe("app", "healthy" if health else
                     "unhealthy" if app in ("active", "failed") else "manual")
        if self.due("app"):
            self.action("app", "/usr/bin/systemctl", "restart", "willinghub.service")
            return

        internet = internet_ok()
        self.observe("internet", "healthy" if internet else "unhealthy")
        profile = self.config.get("WILLINGHUB_WIFI_UUID", "")
        iface = self.config.get("WILLINGHUB_WIFI_INTERFACE", "wlan0")
        if UUID.fullmatch(profile) and IFACE.fullmatch(iface):
            code, active = command("/usr/bin/nmcli", "-t", "-f", "UUID,DEVICE",
                                   "connection", "show", "--active")
            links = [line.split(":", 1) for line in active.splitlines() if ":" in line]
            selected = [uuid for uuid, device in links if device == iface]
            # Never replace another active profile or cycle networking just
            # because the marina's upstream connection is down by default.
            if code != 0 or (selected and profile not in selected):
                link = "manual"
            elif profile not in selected:
                link = "unhealthy"
            elif not internet and self.config.get("WILLINGHUB_WIFI_RECONNECT_UPSTREAM") == "yes":
                link = "unhealthy"
            else:
                link = "healthy"
            self.observe("wifi", link)
            if self.due("wifi", threshold=5):
                self.action("wifi", "/usr/bin/nmcli", "--wait", "25", "connection", "up",
                            "uuid", profile, "ifname", iface)
                return
        else:
            self.observe("wifi", "monitor-only")

        tail = unit_state("tailscaled.service")
        self.observe("tailscale", tailscale_state() if internet and tail in ("active", "failed")
                     else "upstream-unavailable" if not internet else "manual")
        if self.due("tailscale"):
            self.action("tailscale", "/usr/bin/systemctl", "restart", "tailscaled.service")
            return

        # Lack of sensor packets alone does not prove that BlueZ is broken.
        # Only escalate when an expected sensor is configured, none are fresh,
        # and adapter/service checks indicate a fault or previously working
        # discovery has remained silent despite repeated scanner recovery.
        ble = (health or {}).get("ble", {})
        expected = [device for device in ble.get("devices", {}).values()
                    if device.get("expected")]
        if (self.config.get("WILLINGHUB_BLUETOOTH_RECOVERY") == "yes" and expected
                and not any(device.get("fresh") for device in expected)):
            bt = unit_state("bluetooth.service")
            code, output = command("/usr/bin/bluetoothctl", "show")
            # A powered adapter can still have a stuck discovery session.
            # Require evidence of previous reception and prolonged silence,
            # in addition to repeated scanner recovery attempts.
            stalled = (ble.get("scan_attempts", 0) >= 3
                       and any((device.get("age_seconds") or 0) >= 600 for device in expected)
                       and all(device.get("age_seconds") is None
                               or device["age_seconds"] >= 600 for device in expected))
            bad = bt == "failed" or (bt == "active" and
                  (code != 0 or "Powered: yes" not in output or stalled))
            self.observe("bluetooth", "unhealthy" if bad else "healthy")
            if self.due("bluetooth"):
                self.action("bluetooth", "/usr/bin/systemctl", "restart", "bluetooth.service")
        else:
            self.observe("bluetooth", "monitor-only")


def main():
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    try:
        state = json.loads(STATE.read_text())
        if not isinstance(state, dict):
            state = {}
    except (OSError, ValueError):
        state = {}
    try:
        Watchdog(state).run()
    finally:
        STATE.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        temporary = STATE.with_suffix(".tmp")
        temporary.write_text(json.dumps(state))
        os.replace(temporary, STATE)


if __name__ == "__main__":
    main()
