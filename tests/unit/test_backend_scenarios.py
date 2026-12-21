"""The scenario runner distinguishes evidence from unavailable checks."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

import pytest

from utils.verify_backend_scenarios import verify


class ProtocolHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.headers.get("Authorization") != "Bearer test":
            self.send_response(401)
            self.end_headers()
            return
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"protocol_version":"1","backend":"python"}')


def test_versioned_scenarios_check_auth_and_identity() -> None:
    server = ThreadingHTTPServer(("127.0.0.1", 0), ProtocolHandler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}"
        results = verify(url, "python", 2, auth_required=True, token="test")
        assert [item["status"] for item in results] == [
            "passed",
            "passed",
            "not_applicable",
        ]
        wrong = verify(url, "rust", 1, auth_required=True, token="test")
        assert wrong[0]["status"] == "failed"
        missing = verify(url, "python", 1, auth_required=True, token=None)
        assert missing[0]["status"] == "unsupported"
    finally:
        server.shutdown()
        server.server_close()
        thread.join()


def test_rejects_remote_or_invalid_origins() -> None:
    with pytest.raises(ValueError):
        verify("https://example.org", "python", 1, auth_required=False, token=None)
