import json
import tempfile
import time
import unittest
from email.message import Message
from pathlib import Path
from unittest import mock

import access_jwt
import remote
import remote_setup
import wifi_setup
from tests.test_access_jwt import AUD, TEAM, USER, certs, sign

ORIGIN = "https://board.example.com"


class FakeState:
    def __init__(self, config):
        self._config = config

    def config(self):
        return self._config


def origin_for(config, headers):
    handler = remote.ExternalAdmin.__new__(remote.ExternalAdmin)
    handler.server = mock.Mock(state=FakeState(config))
    handler.headers = Message()
    for name, value in headers.items():
        handler.headers[name] = value
    return handler.request_origin()


class ExternalAdminTests(unittest.TestCase):
    def setUp(self):
        self.keys = mock.patch.object(remote, "ACCESS_KEYS", access_jwt.KeySet(fetch=certs))
        self.keys.start()
        now = time.time()
        self.token = sign({"aud": [AUD], "iss": f"https://{TEAM}.cloudflareaccess.com", "email": USER,
                           "exp": now + 600, "nbf": now - 5})
        self.legacy = {"cloudflareOrigin": ORIGIN, "cloudflareUser": USER,
                       "adminOrigin": "https://mac.tail.ts.net:8443", "adminUser": "owner@github"}
        self.verified = dict(self.legacy, cloudflareTeam=TEAM, cloudflareAud=AUD)

    def tearDown(self):
        self.keys.stop()

    def cloudflare_headers(self, token=None, email=USER, **extra):
        return {"Host": "board.example.com", "Cf-Access-Jwt-Assertion": token or self.token,
                "Cf-Access-Authenticated-User-Email": email, **extra}

    def test_verified_mode_checks_the_signature(self):
        self.assertEqual(remote.cloudflare_mode(self.verified), "verified")
        self.assertEqual(origin_for(self.verified, self.cloudflare_headers()), ORIGIN)
        self.assertIsNone(origin_for(self.verified, self.cloudflare_headers(token="a.b.c")))

    def test_verified_mode_rejects_wrong_host(self):
        headers = self.cloudflare_headers()
        headers["Host"] = "other.example.com"
        self.assertIsNone(origin_for(self.verified, headers))

    def test_legacy_mode_rejects_tailscale_clients_with_forged_headers(self):
        self.assertEqual(remote.cloudflare_mode(self.legacy), "legacy")
        self.assertEqual(origin_for(self.legacy, self.cloudflare_headers(token="x.y.z")), ORIGIN)
        forged = self.cloudflare_headers(token="x.y.z", **{"Tailscale-User-Login": "friend@github"})
        self.assertIsNone(origin_for(self.legacy, forged))

    def test_cloudflare_headers_do_not_fall_through_to_tailscale(self):
        headers = self.cloudflare_headers(token="a.b.c", **{"Tailscale-User-Login": "owner@github"})
        self.assertIsNone(origin_for(self.verified, headers))

    def test_tailscale_owner_is_accepted(self):
        headers = {"Host": "mac.tail.ts.net:8443", "Tailscale-User-Login": "owner@github"}
        self.assertEqual(origin_for(self.verified, headers), "https://mac.tail.ts.net:8443")
        headers["Tailscale-User-Login"] = "friend@github"
        self.assertIsNone(origin_for(self.verified, headers))


class TokenRotationTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.config_file = Path(self.directory.name) / "remote.json"
        self.old = "1" * 64
        self.config_file.write_text(json.dumps({"tokens": {"square": self.old, "round": "2" * 64}}))
        self.patches = [
            mock.patch.object(remote_setup, "CONFIG", self.config_file),
            mock.patch.object(remote_setup, "config", lambda: json.loads(self.config_file.read_text())),
        ]
        for patch in self.patches:
            patch.start()

    def tearDown(self):
        for patch in self.patches:
            patch.stop()
        self.directory.cleanup()

    def tokens(self):
        return json.loads(self.config_file.read_text())["tokens"]

    def test_rotation_saves_the_token_only_after_the_board_accepts_it(self):
        with mock.patch.object(wifi_setup, "update_token") as update:
            remote_setup.rotate_token("square")
        sent = update.call_args.args[1]
        self.assertEqual(self.tokens()["square"], sent)
        self.assertNotEqual(sent, self.old)
        self.assertEqual(self.tokens()["round"], "2" * 64)

    def test_failed_board_update_keeps_the_old_token(self):
        failure = wifi_setup.BoardRejected("no")
        with mock.patch.object(wifi_setup, "update_token", side_effect=failure):
            with self.assertRaises(RuntimeError):
                remote_setup.rotate_token("square")
        self.assertEqual(self.tokens()["square"], self.old)

    def test_revoke_replaces_the_token_without_a_board(self):
        with mock.patch.object(wifi_setup, "update_token") as update:
            remote_setup.rotate_token("square", revoke=True)
        update.assert_not_called()
        self.assertNotEqual(self.tokens()["square"], self.old)


if __name__ == "__main__":
    unittest.main()
