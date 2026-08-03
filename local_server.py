"""Run The Lazy Rebalancer locally with FULL live prices — no AWS needed for testing.

    python3 local_server.py          then open  http://localhost:8080

Serves web/index.html and exposes POST /api backed by the exact same code that runs in AWS Lambda
(lambda/lambda_function.py) — live ticker search, live quotes, and the optimizer. What you test
locally is byte-for-byte what deploys."""
import json
import os
import sys
from http.server import HTTPServer, SimpleHTTPRequestHandler

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "lambda"))
import lambda_function                                      # noqa: E402

WEB = os.path.join(HERE, "web")


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=WEB, **kw)

    def do_POST(self):
        if self.path.rstrip("/") != "/api":
            self.send_error(404); return
        n = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(n).decode() if n else "{}"
        resp = lambda_function.handler({"body": body}, None)
        data = resp["body"].encode()
        self.send_response(resp["statusCode"])
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *args):
        pass


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    print(f"The Lazy Rebalancer → http://localhost:{port}  (live prices via local /api)")
    HTTPServer(("127.0.0.1", port), Handler).serve_forever()
