#!/usr/bin/env python3
"""CI-only DNS-over-HTTPS origin. No network access beyond the isolated lab."""
import base64
import http.server
import os
import time
import pathlib
import ssl
import struct
import sys
import urllib.parse

ORIGIN = "93.184.216.34"
PORT = 18444


def reply(data):
    if len(data) < 17 or struct.unpack_from("!H", data, 4)[0] != 1:
        raise ValueError("invalid DNS question")
    i = 12
    labels = []
    while i < len(data) and data[i]:
        size = data[i]
        if size > 63 or i + size >= len(data):
            raise ValueError("invalid DNS label")
        labels.append(data[i+1:i+1+size].decode("ascii").lower())
        i += size + 1
    if i + 5 > len(data):
        raise ValueError("truncated question")
    qtype, qclass = struct.unpack_from("!HH", data, i+1)
    if qclass != 1:
        raise ValueError("unsupported DNS class")
    qname = ".".join(labels)
    question = data[12:i+5]
    accepted = qname.endswith(".rolling-ci.test")
    answer = b""
    if accepted and qtype == 1:
        # A, IN, TTL=0, 203.0.113.42. No cached answer across phases.
        answer = bytes.fromhex("c00c00010001000000000004cb00712a")
    flags = 0x8180 if accepted else 0x8183
    return qname, qtype, data[:2] + struct.pack("!HHHHH", flags, 1, int(bool(answer)), 0, 0) + question + answer


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def setup(self):
        super().setup()
        print(f"DoH connection open peer={self.client_address} t={time.monotonic():.3f}", flush=True)

    def finish(self):
        try:
            super().finish()
        finally:
            print(f"DoH connection close peer={self.client_address} t={time.monotonic():.3f}", flush=True)

    def do_GET(self):
        try:
            url = urllib.parse.urlsplit(self.path)
            if url.path != "/dns-query":
                raise ValueError("invalid path")
            val = urllib.parse.parse_qs(url.query)["dns"][0]
            self.answer(base64.urlsafe_b64decode(val + "=" * (-len(val) % 4)))
        except (ValueError, KeyError, IndexError):
            self.send_error(400)

    def do_POST(self):
        try:
            if urllib.parse.urlsplit(self.path).path != "/dns-query":
                raise ValueError("invalid path")
            n = int(self.headers["Content-Length"])
            if not 0 < n <= 65535:
                raise ValueError("invalid body length")
            self.answer(self.rfile.read(n))
        except (ValueError, KeyError, TypeError):
            self.send_error(400)

    def answer(self, data):
        qname, qtype, body = reply(data)
        # Unique query name plus observed source at the resolver proves that
        # the configured DoH transaction left through the exit, not the gateway.
        with self.server.audit.open("a", encoding="utf-8") as f:
            f.write(f"{self.client_address[0]} {qname} { {1: 'A', 28: 'AAAA'}.get(qtype, qtype)}\n")
        self.send_response(200)
        self.send_header("Content-Type", "application/dns-message")
        self.send_header("Content-Length", str(len(body)))
        if os.getenv("HYTR_DOH_CLOSE") == "1":
            self.send_header("Connection", "close")
            self.close_connection = True
        print(f"DoH request peer={self.client_address} name={qname} t={time.monotonic():.3f}", flush=True)
        self.end_headers()
        self.wfile.write(body)
        self.wfile.flush()
        print(f"DoH response sent peer={self.client_address} name={qname} t={time.monotonic():.3f}", flush=True)


def main():
    cert, key, audit = sys.argv[1:4]
    server = http.server.ThreadingHTTPServer((ORIGIN, PORT), Handler)
    server.audit = pathlib.Path(audit)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cert, key)
    server.socket = ctx.wrap_socket(server.socket, server_side=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
