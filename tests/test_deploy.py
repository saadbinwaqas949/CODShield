"""Behaviour behind a hosting proxy (Render): caller address, link address, cookies."""
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from starlette.requests import Request
from starlette.responses import Response

import auth
import config
from deps import client_ip


def _request(forwarded_for=None, scheme="http", proto=None):
    headers = []
    if forwarded_for is not None:
        headers.append((b"x-forwarded-for", forwarded_for.encode()))
    if proto:
        headers.append((b"x-forwarded-proto", proto.encode()))
    return Request({"type": "http", "method": "GET", "path": "/", "scheme": scheme, "query_string": b"",
                    "headers": headers, "client": ("10.0.0.9", 5000), "server": ("app", 80)})


class ClientIpTests(unittest.TestCase):
    def test_without_a_proxy_header_the_socket_address_is_used(self):
        self.assertEqual(client_ip(_request()), "10.0.0.9")

    def test_a_made_up_entry_on_the_left_is_ignored(self):
        # The caller sent "203.0.113.7"; the one proxy appended the address it saw.
        self.assertEqual(client_ip(_request("203.0.113.7, 198.51.100.2")), "198.51.100.2")
        self.assertEqual(client_ip(_request("198.51.100.2")), "198.51.100.2")

    def test_two_proxies(self):
        with patch.dict(os.environ, {"TRUSTED_PROXY_HOPS": "2"}):
            self.assertEqual(client_ip(_request("203.0.113.7, 198.51.100.2, 192.0.2.50")), "198.51.100.2")
            self.assertEqual(client_ip(_request("198.51.100.2")), "198.51.100.2")
        with patch.dict(os.environ, {"TRUSTED_PROXY_HOPS": "nonsense"}):
            self.assertEqual(client_ip(_request("203.0.113.7, 198.51.100.2")), "198.51.100.2")


class PublicBaseUrlTests(unittest.TestCase):
    def test_order_of_choice(self):
        with patch.dict(os.environ, {"PUBLIC_BASE_URL": "", "RENDER_EXTERNAL_URL": ""}):
            self.assertEqual(config.public_base_url(), "http://127.0.0.1:8000")
        with patch.dict(os.environ, {"PUBLIC_BASE_URL": "", "RENDER_EXTERNAL_URL": "https://codshield.onrender.com"}):
            self.assertEqual(config.public_base_url(), "https://codshield.onrender.com")
        with patch.dict(os.environ, {"PUBLIC_BASE_URL": "https://shop.example/",
                                     "RENDER_EXTERNAL_URL": "https://codshield.onrender.com"}):
            self.assertEqual(config.public_base_url(), "https://shop.example")


class CookieTests(unittest.TestCase):
    def _cookie(self, request):
        response = Response()
        auth.set_cookie(response, "token", request)
        return response.headers["set-cookie"]

    def test_session_cookie_is_secure_on_an_https_site(self):
        with patch.dict(os.environ, {"PUBLIC_BASE_URL": "", "RENDER_EXTERNAL_URL": ""}):
            self.assertNotIn("secure", self._cookie(_request()).lower())
            self.assertIn("secure", self._cookie(_request(proto="https")).lower())
        with patch.dict(os.environ, {"PUBLIC_BASE_URL": "https://shop.example"}):
            cookie = self._cookie(_request()).lower()
        self.assertIn("secure", cookie)
        self.assertIn("httponly", cookie)


class RequestCheckTests(unittest.TestCase):
    def setUp(self):
        import web_gateway
        self.client = TestClient(web_gateway.app)

    def tearDown(self):
        self.client.close()

    def test_scripts_are_rechecked_so_updates_reach_browsers(self):
        for path in ("/static/i18n.js", "/static/app.js", "/static/base.css"):
            r = self.client.get(path)
            self.assertEqual((r.status_code, r.headers.get("cache-control")), (200, "no-cache"), path)

    def test_needs_the_admin_token(self):
        self.assertEqual(self.client.get("/api/admin/request-check").status_code, 401)

    def test_reports_positions_not_addresses(self):
        r = self.client.get("/api/admin/request-check", params={"probe": "203.0.113.7"},
                            headers={"X-Admin-Token": "test-admin-token",
                                     "X-Forwarded-For": "203.0.113.7, 198.51.100.2"})
        self.assertEqual(r.status_code, 200)
        data = r.json()
        self.assertEqual((data["forwarded_for_entries"], data["probe_position"], data["rate_limit_uses_probe"]),
                         (2, 0, False))
        self.assertIn("x-forwarded-for", data["proxy_headers_present"])
        self.assertNotIn("198.51.100.2", r.text)


if __name__ == "__main__":
    unittest.main()
