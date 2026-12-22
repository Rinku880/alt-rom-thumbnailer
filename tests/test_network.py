"""Transport tests use synthetic responses and a loopback-only TLS server."""

import http.client
import io
import os
import shutil
import ssl
import subprocess
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from alt_rom_thumbnailer import network
from alt_rom_thumbnailer.images import decode


PATH = "/wii/cover/IT/TSTP01.png"
URL = "https://art.gametdb.com" + PATH


class DownloadTests(unittest.TestCase):
    def setUp(self):
        self.connect = self.enterContext(patch("http.client.HTTPSConnection", autospec=True))
        self.connection = self.connect.return_value
        self.response = self.connection.getresponse.return_value
        self.response.__enter__.return_value = self.response
        self.response.status = 200
        self.headers = {}
        self.response.getheader.side_effect = self.headers.get
        self.response.read.return_value = b"abc"

    def fetch(self):
        return network.download(URL, time.monotonic() + 5)

    def assert_single_attempt(self):
        self.connect.assert_called_once()
        self.connection.request.assert_called_once()
        self.connection.close.assert_called_once()
        self.connect.reset_mock()

    def test_https_get_has_no_body_or_credentials(self):
        with patch.dict(os.environ, {"HTTPS_PROXY": "https://user:secret@127.0.0.1:1"}):
            self.assertEqual(self.fetch(), b"abc")
        self.connect.assert_called_once_with("art.gametdb.com", timeout=2.0)
        request = self.connection.request.call_args
        self.assertEqual(request.args, ("GET", PATH))
        self.assertEqual(set(request.kwargs), {"headers"})
        headers = request.kwargs["headers"]
        self.assertEqual(set(headers), {"User-Agent", "Accept"})
        self.assertEqual(headers["Accept"], "image/png")
        self.assertNotIn("secret", headers["User-Agent"])
        self.assert_single_attempt()

    def test_unusable_url_or_expired_deadline_never_connects(self):
        now = time.monotonic()
        for url, deadline in (
            ("http://example.invalid", now + 5),
            ("https:///file", now + 5),
            ("https://[bad", now + 5),
            ("https://user:secret@example.invalid/image.png", now + 5),
            ("https://example.invalid:443/image.png", now + 5),
            (URL + "?key=secret", now + 5),
            (URL + "#private", now + 5),
            (URL, now),
        ):
            with self.subTest(url=url), self.assertRaises(network.TemporaryFailure):
                network.download(url, deadline)
        self.connect.assert_not_called()

    def test_socket_timeout_respects_remaining_budget(self):
        with patch.object(network, "time") as clock:
            clock.monotonic.return_value = 10
            network.download(URL, 10.5)
        self.connect.assert_called_once_with("art.gametdb.com", timeout=0.5)

    def test_timeout_during_body_read_closes_connection(self):
        self.response.read.side_effect = TimeoutError()
        with self.assertRaises(network.TemporaryFailure):
            self.fetch()
        self.response.__exit__.assert_called_once()
        self.assert_single_attempt()

    def test_only_404_is_a_confirmed_miss(self):
        self.response.status = 404
        self.assertIsNone(self.fetch())
        self.assert_single_attempt()
        self.headers["Location"] = "https://other.invalid/private.png"
        for status in (204, 206, 301, 302, 303, 307, 308, 401, 403, 408, 429, 500, 502, 503, 504):
            self.response.status = status
            with self.subTest(status=status), self.assertRaises(network.TemporaryFailure):
                self.fetch()
            self.response.read.assert_not_called()
            self.assert_single_attempt()

    def test_transport_errors_close_without_retry(self):
        for error in (TimeoutError(), ConnectionResetError(), ssl.SSLError(), http.client.BadStatusLine("x")):
            self.connection.getresponse.side_effect = error
            with self.subTest(error=type(error)), self.assertRaises(network.TemporaryFailure):
                self.fetch()
            self.assert_single_attempt()

    def test_rate_limit_has_bounded_cooldown(self):
        for delay, expected in (("4", 15), ("130", 130), ("7200", 3600), ("invalid", 60)):
            self.response.status = 429
            self.headers["Retry-After"] = delay
            with self.assertRaises(network.TemporaryFailure) as failure:
                self.fetch()
            self.assertEqual(failure.exception.delay, expected)

    def test_invalid_or_oversized_lengths_rejected_before_body_read(self):
        for length in ("", "NaN", "3, 3", "+3", "1_0", "３", "-1", "0", str(network.MAX_BYTES + 1)):
            self.headers["Content-Length"] = length
            with self.subTest(length=length), self.assertRaises(network.TemporaryFailure):
                self.fetch()
        self.response.read.assert_not_called()

    def test_content_encoding_must_be_identity(self):
        self.headers["Content-Encoding"] = "gzip"
        with self.assertRaises(network.TemporaryFailure):
            self.fetch()
        self.response.read.assert_not_called()

    def test_truncated_body_is_temporary(self):
        self.headers["Content-Length"] = "4"
        with self.assertRaises(network.TemporaryFailure):
            self.fetch()
        self.response.read.side_effect = http.client.IncompleteRead(b"abc")
        with self.assertRaises(network.TemporaryFailure):
            self.fetch()

    def test_stream_without_length_is_bounded(self):
        with patch.object(network, "MAX_BYTES", 3):
            self.assertEqual(self.fetch(), b"abc")
            self.response.read.assert_called_once_with(4)
            for body in (b"", b"abcd"):
                self.response.read.return_value = body
                with self.subTest(body=body), self.assertRaises(network.TemporaryFailure):
                    self.fetch()


class LocalHttpsTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("openssl"), "requires openssl to generate a temporary certificate")
    def test_verified_loopback_get(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        cert, key = root / "cert.pem", root / "key.pem"
        subprocess.run(
            ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
             "-subj", "/CN=localhost", "-addext", "subjectAltName=IP:127.0.0.1",
             "-keyout", key, "-out", cert],
            check=True, capture_output=True, timeout=15,
        )
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(cert, key)
        png = io.BytesIO()
        Image.new("RGB", (2, 1), "green").save(png, "PNG")
        payload = png.getvalue()
        requests = []

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                requests.append((self.path, self.headers))
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

            def log_message(self, *_):
                pass

        server = self.enterContext(HTTPServer(("127.0.0.1", 0), Handler))
        server.socket = context.wrap_socket(server.socket, server_side=True)
        worker = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        worker.start()
        self.addCleanup(worker.join, 2)
        self.addCleanup(server.shutdown)

        # Keep the real HTTPSConnection and certificate checks. Change only its default port.
        self.enterContext(patch.object(http.client.HTTPSConnection, "default_port", server.server_port))
        url = "https://127.0.0.1" + PATH
        with self.assertRaises(network.TemporaryFailure) as failure:
            network.download(url, time.monotonic() + 5)
        self.assertIsInstance(failure.exception.__cause__, ssl.SSLCertVerificationError)
        with patch.dict(os.environ, {"SSL_CERT_FILE": str(cert)}):
            data = network.download(url, time.monotonic() + 5)
        self.assertEqual(data, payload)
        self.assertEqual(decode(data).size, (2, 1))
        self.assertEqual(len(requests), 1)
        path, headers = requests[0]
        self.assertEqual(path, PATH)
        self.assertNotIn("Authorization", headers)
        self.assertNotIn("Proxy-Authorization", headers)
        self.assertNotIn("Cookie", headers)
