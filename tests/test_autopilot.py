import copy
import unittest
from unittest.mock import patch

from willinghub_autopilot import Autopilot, BridgeError, command_authorized, normalize

KEY = "test-only-placeholder-key-123456"
STATUS = dict(device="willing-autopilot", firmware="0.1", bench_mode=True,
              movement_enabled=False, fresh=True, heading_deg=99, heading_age_ms=305,
              mode="standby", mode_age_ms=794, mode_raw=0, target_heading_deg=None,
              rx_frames=153, rx_errors=0, rx_overflows=0,
              last_command=dict(id=0, name="none", state="none", acknowledged=False))


class AutopilotTests(unittest.TestCase):
    def setUp(self):
        self.bridge = Autopilot("192.168.1.20", KEY)

    def test_actual_status(self):
        result = normalize(STATUS)
        self.assertTrue(result["fresh"])
        self.assertEqual(result["heading_deg"], 99)
        self.assertEqual(result["mode"], "standby")
        self.assertIsNone(result["target_heading_deg"])
        self.assertFalse(result["movement_enabled"])

    def test_no_synthetic_target(self):
        result = normalize(dict(STATUS, mode="auto", target_heading_deg=None))
        self.assertEqual(result["mode"], "auto")
        self.assertIsNone(result["target_heading_deg"])

    def test_stale_and_malformed(self):
        for data, delay in [(dict(STATUS, fresh=False), 0), (STATUS, 3000),
                            (dict(STATUS, heading_deg=True), 0),
                            (dict(STATUS, mode="unknown"), 0)]:
            with self.subTest(data=data, delay=delay):
                result = normalize(data, delay)
                self.assertFalse(result["fresh"])
                self.assertIsNone(result["heading_deg"])
                self.assertEqual(result["mode"], "unknown")

    def test_incompatible_bridge(self):
        for update in ({"device": "other"}, {"firmware": "0.2"},
                       {"bench_mode": False}, {"movement_enabled": True}):
            with self.assertRaises(BridgeError):
                normalize(dict(STATUS, **update))

    def test_disconnected_status(self):
        with patch.object(self.bridge, "exchange", side_effect=BridgeError("bridge_unavailable")):
            result = self.bridge.status()
        self.assertFalse(result["online"])
        self.assertIsNone(result["heading_deg"])
        self.assertEqual(result["mode"], "unknown")

    def test_configuration(self):
        for address in ("127.0.0.1", "8.8.8.8", "192.168.1.1:80", "example.com", None, "169.254.1.1"):
            self.assertFalse(Autopilot(address, KEY).configured)
        self.assertFalse(Autopilot("192.168.1.1", "short").configured)
        self.assertFalse(Autopilot("192.168.1.1", None).configured)
        self.assertTrue(self.bridge.configured)

    def test_commands_locked_before_network(self):
        with patch.object(self.bridge, "exchange") as exchange:
            for name in ("auto", "plus1", "minus1", "plus10", "minus10", "track", "bad", {}, None):
                with self.assertRaises(BridgeError):
                    self.bridge.command(name)
            exchange.assert_not_called()

    def test_stale_never_sends(self):
        with patch.object(self.bridge, "exchange", return_value=dict(STATUS, fresh=False)) as exchange:
            with self.assertRaises(BridgeError):
                self.bridge.command("standby")
            exchange.assert_called_once_with("/api/status")

    def test_pending_never_sends(self):
        data = copy.deepcopy(STATUS)
        data["last_command"]["state"] = "sending"
        with patch.object(self.bridge, "exchange", return_value=data) as exchange:
            with self.assertRaises(BridgeError):
                self.bridge.command("lamp1")
            exchange.assert_called_once_with("/api/status")

    def test_command_queue_not_confirmation(self):
        with patch.object(self.bridge, "exchange", side_effect=[STATUS, {"state":"queued", "id":3}]) as exchange:
            result = self.bridge.command("standby")
        self.assertEqual(result, dict(id=3, name="standby", state="queued", acknowledged=False))
        self.assertEqual(exchange.call_count, 2)

    def test_no_retry_on_unknown_result(self):
        with patch.object(self.bridge, "exchange", side_effect=[STATUS, BridgeError("command_outcome_unknown")]) as exchange:
            with self.assertRaises(BridgeError):
                self.bridge.command("lamp3")
            self.assertEqual(exchange.call_count, 2)

    def test_echo_never_acknowledged(self):
        data = dict(STATUS, last_command=dict(id=1, name="standby", state="echo_ok", acknowledged=True))
        self.assertFalse(normalize(data)["last_command"]["acknowledged"])

    def test_http_shape(self):
        with patch("willinghub_autopilot.http.client.HTTPConnection") as factory:
            conn = factory.return_value
            response = conn.getresponse.return_value
            response.status = 202
            response.read.return_value = b'{"state":"queued","id":5}'
            self.assertEqual(self.bridge.exchange("/api/command", "lamp2")["id"], 5)
            conn.request.assert_called_once_with("POST", "/api/command", body="command=lamp2",
                headers={"X-API-Key": KEY, "Accept": "application/json",
                         "Content-Type": "application/x-www-form-urlencoded"})
            conn.close.assert_called_once()
            self.assertEqual(factory.call_args.args, ("192.168.1.20", 80))

    def test_refuses_redirect(self):
        with patch("willinghub_autopilot.http.client.HTTPConnection") as factory:
            conn = factory.return_value
            conn.getresponse.return_value.status = 302
            with self.assertRaises(BridgeError):
                self.bridge.exchange("/api/status")
            self.assertEqual(conn.request.call_count, 1)

    def test_auth(self):
        origin = "https://hub.example.ts.net"
        login = "test@example.invalid"
        self.assertTrue(command_authorized("127.0.0.1", login, origin, login, origin))
        for remote, user, source in [("192.168.1.3",login,origin), ("127.0.0.1","other",origin),
                                     ("127.0.0.1",login,"https://evil.invalid"),
                                     ("127.0.0.1",login,None)]:
            self.assertFalse(command_authorized(remote,user,source,login,origin))
        self.assertFalse(command_authorized("127.0.0.1",login,origin,None,origin))


try:
    from flask import Flask
except ImportError:
    Flask = None


@unittest.skipIf(Flask is None, "Flask unavailable; run in Willing Hub venv")
class RouteTests(unittest.TestCase):
    def setUp(self):
        from willinghub_autopilot import init_autopilot
        self.app = Flask(__name__)
        self.origin = "https://hub.example.ts.net"
        self.login = "test@example.invalid"
        with patch.dict("os.environ", dict(WILLING_AUTOPILOT_HOST="192.168.1.3",
                         WILLING_AUTOPILOT_API_KEY=KEY, WILLING_AUTOPILOT_LOGIN=self.login,
                         WILLING_AUTOPILOT_ORIGIN=self.origin)):
            init_autopilot(self.app)
        self.client = self.app.test_client()
        self.headers = {"Origin":self.origin, "Tailscale-User-Login":self.login}

    def test_route_status_safe(self):
        with patch.object(Autopilot, "exchange", return_value=STATUS):
            response = self.client.get("/api/autopilot")
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.headers["Cache-Control"], "no-store")
            self.assertFalse(response.json["control_allowed"])
            self.assertNotIn(KEY, response.get_data(as_text=True))

    def test_route_reject_unauthorized(self):
        with patch.object(Autopilot, "exchange") as exchange:
            response = self.client.post("/api/autopilot/command", json={"command":"standby"})
            self.assertEqual(response.status_code, 403)
            exchange.assert_not_called()

    def test_route_reject_movement(self):
        with patch.object(Autopilot, "exchange") as exchange:
            response = self.client.post("/api/autopilot/command", json={"command":"auto"}, headers=self.headers)
            self.assertEqual(response.status_code, 423)
            exchange.assert_not_called()

    def test_route_queue(self):
        with patch.object(Autopilot, "exchange", side_effect=[STATUS, {"id":5,"state":"queued"}]):
            response = self.client.post("/api/autopilot/command", json={"command":"lamp3"}, headers=self.headers)
            self.assertEqual(response.status_code, 202)
            self.assertFalse(response.json["acknowledged"])


if __name__ == "__main__":
    unittest.main()
