"""Private local receiver; log only the expected alert name and state."""
import json
from http.server import BaseHTTPRequestHandler, HTTPServer


class Receiver(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(3)

    def log_message(self, *_args):
        pass

    def do_GET(self):
        if self.path != "/health":
            self.send_error(404)
            return
        body = b'{"status":"ok"}'
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path != "/alerts":
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 65536:
                raise ValueError
            alerts = json.loads(self.rfile.read(length))["alerts"]
            if not isinstance(alerts, list) or not alerts:
                raise ValueError
            states = []
            for alert in alerts:
                if alert["labels"]["alertname"] != "OfferShieldDown":
                    raise ValueError
                if alert["status"] not in {"firing", "resolved"}:
                    raise ValueError
                states.append(alert["status"])
        except (ValueError, KeyError, TypeError, OSError):
            self.send_error(400)
            return
        for state in states:
            print(f"OfferShieldDown {state}", flush=True)
        self.send_response(200)
        self.send_header("Content-Length", "0")
        self.end_headers()


if __name__ == "__main__":
    with HTTPServer(("0.0.0.0", 9095), Receiver) as server:
        server.serve_forever()
