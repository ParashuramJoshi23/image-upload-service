"""Tiny stdlib HTTP shim that turns HTTP requests into API-Gateway-style
Lambda events and dispatches to the right handler.

Run:
    USE_LOCALSTACK=true LOCALSTACK_ENDPOINT=http://localhost:4566 \
    S3_BUCKET=image-service-bucket DYNAMODB_TABLE=image-service-metadata \
    AWS_REGION=us-east-1 AWS_ACCESS_KEY_ID=test AWS_SECRET_ACCESS_KEY=test \
    .venv/bin/python scripts/local_server.py

Then POST/GET/DELETE against http://localhost:8080/images[/...].
"""
import json
import os
import re
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from urllib.parse import urlsplit, parse_qs

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from handlers import upload, list_images, get_image, delete_image  # noqa: E402

PORT = int(os.environ.get("PORT", "8080"))

# (method, path_regex) -> (handler, path_param_name|None)
ROUTES = [
    ("POST",   re.compile(r"^/images/?$"),               upload.handler,       None),
    ("GET",    re.compile(r"^/images/?$"),               list_images.handler,  None),
    ("GET",    re.compile(r"^/images/(?P<image_id>[^/]+)/?$"),    get_image.handler,    "image_id"),
    ("DELETE", re.compile(r"^/images/(?P<image_id>[^/]+)/?$"),    delete_image.handler, "image_id"),
]


class Shim(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        sys.stderr.write(f"  {self.command} {self.path} -> {fmt % args}\n")

    def _dispatch(self):
        parts = urlsplit(self.path)
        for method, rx, fn, _ in ROUTES:
            if method != self.command:
                continue
            m = rx.match(parts.path)
            if not m:
                continue
            qs = parse_qs(parts.query)
            event = {
                "httpMethod": self.command,
                "path": parts.path,
                "queryStringParameters": {k: v[0] for k, v in qs.items()} or None,
                "pathParameters": m.groupdict() or None,
                "headers": dict(self.headers),
                "body": None,
            }
            length = int(self.headers.get("Content-Length") or 0)
            if length:
                event["body"] = self.rfile.read(length).decode()
            return fn(event, None)
        return {"statusCode": 404, "headers": {"Content-Type": "application/json"},
                "body": json.dumps({"error": f"No route for {self.command} {parts.path}"})}

    def _respond(self):
        resp = self._dispatch()
        self.send_response(resp["statusCode"])
        for k, v in (resp.get("headers") or {}).items():
            self.send_header(k, v)
        body = (resp.get("body") or "").encode()
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = do_DELETE = _respond


if __name__ == "__main__":
    print(f"image-service shim listening on http://localhost:{PORT}")
    print("  USE_LOCALSTACK     =", os.environ.get("USE_LOCALSTACK"))
    print("  LOCALSTACK_ENDPOINT=", os.environ.get("LOCALSTACK_ENDPOINT"))
    print("  S3_BUCKET          =", os.environ.get("S3_BUCKET"))
    print("  DYNAMODB_TABLE     =", os.environ.get("DYNAMODB_TABLE"))
    HTTPServer(("0.0.0.0", PORT), Shim).serve_forever()
