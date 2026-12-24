
import hmac
import json
import logging
import os
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from distribution import DistributionError, DistributionStore


ROOT = Path(__file__).resolve().parent
WEB_ROOT = ROOT / "web"

DB_PATH = Path(
    os.environ.get("DEVFUND_DB", str(ROOT / "devfund.sqlite3"))
)

ADMIN_PASSWORD = os.environ.get("DEVFUND_ADMIN_PASSWORD", "")
ADMIN_NAME = os.environ.get("DEVFUND_ADMIN_NAME", "Administrator")

HOST = os.environ.get("DEVFUND_HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", os.environ.get("DEVFUND_PORT", "8000")))

STATIC_ASSETS = {
    "/assets/filipino-innovators-studio.png": (
        "assets/filipino-innovators-studio.png",
        "image/png",
    ),
    "/assets/fis-home-background.png": (
        "assets/fis-home-background.png",
        "image/png",
    ),
    "/assets/gcash-dashboard-background.png": (
        "assets/gcash-dashboard-background.png",
        "image/png",
    ),
    "/assets/robux-dashboard-background.png": (
        "assets/robux-dashboard-background.png",
        "image/png",
    ),
}


class Handler(BaseHTTPRequestHandler):
    store = None

    def log_message(self, format_string, *args):
        print(
            "%s - %s"
            % (self.address_string(), format_string % args)
        )

    def _headers(self, content_type="application/json; charset=utf-8"):
        self.send_header("Content-Type", content_type)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; style-src 'self'; script-src 'self'; "
            "img-src 'self'; object-src 'none'; base-uri 'none'; "
            "frame-ancestors 'none'",
        )

    def _json(self, status, value):
        body = json.dumps(value, ensure_ascii=True).encode("utf-8")

        self.send_response(status)
        self._headers()
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self):
        authorization = self.headers.get("Authorization", "")
        supplied = (
            authorization[7:]
            if authorization.startswith("Bearer ")
            else ""
        )

        if not hmac.compare_digest(supplied, ADMIN_PASSWORD):
            self._json(
                401,
                {"error": "Admin password is invalid or missing."},
            )
            return False

        return True

    def _body(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            raise DistributionError("Invalid request body.")

        if length < 1 or length > 65536:
            raise DistributionError(
                "Request body must be between 1 and 65536 bytes."
            )

        try:
            value = json.loads(
                self.rfile.read(length).decode("utf-8")
            )
        except (UnicodeDecodeError, json.JSONDecodeError):
            raise DistributionError(
                "Request body must be valid JSON."
            )

        if not isinstance(value, dict):
            raise DistributionError(
                "Request body must be a JSON object."
            )

        return value

    def _static(self, filename, content_type):
        path = WEB_ROOT / filename

        try:
            body = path.read_bytes()
        except FileNotFoundError:
            self._json(404, {"error": "File not found."})
            return

        self.send_response(200)
        self._headers(content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = urlsplit(self.path).path

        if path == "/":
            return self._static(
                "index.html",
                "text/html; charset=utf-8",
            )

        if path == "/app.js":
            return self._static(
                "app.js",
                "text/javascript; charset=utf-8",
            )

        if path == "/style.css":
            return self._static(
                "style.css",
                "text/css; charset=utf-8",
            )

        if path in STATIC_ASSETS:
            return self._static(*STATIC_ASSETS[path])

        if path == "/api/summary":
            if not self._authorized():
                return

            return self._json(
                200,
                self.store.summary(),
            )

        return self._json(404, {"error": "Not found."})

    def do_POST(self):
        if not self._authorized():
            return

        path = urlsplit(self.path).path

        try:
            body = self._body()

            # Add developer
            if path == "/api/developers":
                developer_id = self.store.add_developer(
                    body.get("name", "")
                )

                return self._json(
                    201,
                    {"id": developer_id},
                )

            # Update Robux fund
            if path == "/api/funds":
                self.store.set_fund(
                    body.get("currency"),
                    body.get("amount"),
                )

                return self._json(200, {"ok": True})

            # Record manual balance adjustment
            if path == "/api/funds/adjust":
                self.store.adjust_funds(
                    body.get("currency"),
                    body.get("direction"),
                    body.get("amount"),
                    body.get("note", ""),
                    body.get("developer_id"),
                )

                return self._json(200, {"ok": True})

            # Equal fund distribution
            if path == "/api/distributions/equal":
                self.store.distribute_equally(
                    body.get("currency")
                )

                return self._json(200, {"ok": True})

            # Custom fund distribution
            if path == "/api/distributions/custom":
                self.store.distribute_custom(
                    body.get("currency"),
                    body.get("allocations"),
                )

                return self._json(200, {"ok": True})

            # Record developer payment / cashout
            if path == "/api/payments":
                try:
                    developer_id = int(
                        body.get("developer_id")
                    )
                except (TypeError, ValueError):
                    raise DistributionError(
                        "Invalid developer."
                    )

                self.store.record_payment(
                    developer_id,
                    body.get("currency"),
                    body.get("amount"),
                    body.get("note", ""),
                    body.get("category"),
                )

                return self._json(
                    201,
                    {"ok": True},
                )

            # Archive developer
            match = re.fullmatch(
                r"/api/developers/(\d+)/deactivate",
                path,
            )

            if match:
                self.store.deactivate_developer(
                    int(match.group(1))
                )

                return self._json(200, {"ok": True})

            return self._json(
                404,
                {"error": "Not found."},
            )

        except DistributionError as error:
            return self._json(
                400,
                {"error": str(error)},
            )

        except Exception:
            logging.exception(
                "Request failed while updating the distribution ledger"
            )

            return self._json(
                500,
                {
                    "error": (
                        "The request could not be completed."
                    )
                },
            )


def main():
    if len(ADMIN_PASSWORD) < 12:
        raise SystemExit(
            "Set DEVFUND_ADMIN_PASSWORD to a private password "
            "of at least 12 characters before starting."
        )

    Handler.store = DistributionStore(
        DB_PATH,
        ADMIN_NAME,
    )

    server = ThreadingHTTPServer(
        (HOST, PORT),
        Handler,
    )

    print(
        "DevFund running at http://%s:%s"
        % (HOST, PORT)
    )

    try:
        server.serve_forever()

    except KeyboardInterrupt:
        print("\nStopping DevFund.")

    finally:
        server.server_close()


if __name__ == "__main__":
    main()
