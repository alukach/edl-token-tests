#!/usr/bin/env python3
"""Localhost container-credentials shim for a DAAC /s3credentials endpoint."""
import json, sys, urllib.error, urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer

UPSTREAM = sys.argv[1]
PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 8080

class Handler(BaseHTTPRequestHandler):
    def _reply(self, code, payload):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        req = urllib.request.Request(UPSTREAM, headers={"Authorization": self.headers.get("Authorization", "")})
        try:
            with urllib.request.urlopen(req) as r:
                c = json.load(r)
        except urllib.error.HTTPError as e:
            return self._reply(e.code, {"Code": "UpstreamError", "Message": e.read().decode(errors="replace")[:500]})
        self._reply(200, {
            "AccessKeyId": c["accessKeyId"],
            "SecretAccessKey": c["secretAccessKey"],
            "Token": c["sessionToken"],
            "Expiration": datetime.fromisoformat(c["expiration"]).isoformat(),
        })

HTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
