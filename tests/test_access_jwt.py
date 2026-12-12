import base64
import hashlib
import json
import time
import unittest

import access_jwt

# Throwaway RSA-2048 key used only by these tests.
N = int(
    "c96a508749f4269ec3cefa61898e6b90bb396d659f5e28c4f556261256ac7d73120e45393f40"
    "f8a1bbb9bfe25251b44d38313c5dabc3d62759de5dca0e6de3d30b1ba50d81087ec8b0aaedb2"
    "91fe82d7d759f4e40725c6650aa2eadd4f730c1bdb890640f4d710fdb36b074b9e8e7ec3ea67"
    "7a555a8a25881232959fe62a620a4166139dc25b7afec9e9f131097a6e1592028d66cd028600"
    "8c2c67960c8a901171decb9b160b168be19cfca4d92b05d9f2b694562232c42b4586fc106cf9"
    "0159eaaefc4cbdfe630b5e5d5aaf8388bfdb08374fd1190ae924e547297766c9e61140a520a2"
    "c7ed62b9e33565481a508c794f3bccee5c624d04ecf0d7e5e056a639",
    16)
D = int(
    "7b49ec8923a7a38c43678ab3f1b38ffc43de5f2c7964f5a7ba554570ac456174f27471c31d08"
    "f4286bf4c39411b7999a3aef48783e0fde22b04c013511a80a70c0b7e74c60d38667ea5c76ab"
    "7bda42d54428f8522c5ddf17326f8f3c70c9877bf5e1e646149920f96abdf4f540d5109b73fc"
    "6b519bde3c2312a08c1e189190f8863b38c12369e155625261c1a9a1817b597bc45c615879c5"
    "34b9ce21fe640bf8aa1067fd9d3696e886b76837d5c74168394e127c0d8be2154792fa25bd13"
    "c7628a38ac1b96d0aad876712dc65e2226c08baa72a2a06b18e923a1cdb861047abbe9297b68"
    "8dc3c586739a0e870513f3eb91bbc136d20d489b8b090b99ebf33e1",
    16)
E = 65537
TEAM = "example"
AUD = "a" * 64
USER = "owner@example.com"


def b64(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def sign(claims, kid="key-1", alg="RS256", key=(N, D)):
    head = b64(json.dumps({"alg": alg, "kid": kid}).encode())
    body = b64(json.dumps(claims).encode())
    size = (key[0].bit_length() + 7) // 8
    digest = access_jwt.SHA256_PREFIX + hashlib.sha256(f"{head}.{body}".encode()).digest()
    encoded = b"\x00\x01" + b"\xff" * (size - len(digest) - 3) + b"\x00" + digest
    signature = pow(int.from_bytes(encoded, "big"), key[1], key[0]).to_bytes(size, "big")
    return f"{head}.{body}.{b64(signature)}"


def certs(_domain):
    return {"keys": [{"kid": "key-1", "kty": "RSA", "alg": "RS256",
                      "n": b64(N.to_bytes(256, "big")), "e": b64(E.to_bytes(3, "big"))}]}


class AccessJwtTests(unittest.TestCase):
    def setUp(self):
        self.now = time.time()
        self.keys = access_jwt.KeySet(fetch=certs)
        self.claims = {"aud": [AUD], "iss": f"https://{TEAM}.cloudflareaccess.com", "email": USER,
                       "exp": self.now + 600, "iat": self.now - 5, "nbf": self.now - 5}

    def verify(self, token, **overrides):
        options = dict(team=TEAM, aud=AUD, email=USER, keys=self.keys, now=self.now)
        options.update(overrides)
        return access_jwt.verify(token, **options)

    def test_accepts_valid_token(self):
        self.assertEqual(self.verify(sign(self.claims))["email"], USER)

    def test_email_comparison_ignores_case(self):
        self.verify(sign(self.claims), email=USER.upper())

    def rejects(self, token, **overrides):
        with self.assertRaises(access_jwt.InvalidToken):
            self.verify(token, **overrides)

    def test_rejects_tampered_payload(self):
        head, _, signature = sign(self.claims).split(".")
        forged = b64(json.dumps(dict(self.claims, email="attacker@example.com")).encode())
        self.rejects(f"{head}.{forged}.{signature}", email="attacker@example.com")

    def test_rejects_wrong_audience_issuer_user_and_time(self):
        self.rejects(sign(dict(self.claims, aud=["b" * 64])))
        self.rejects(sign(dict(self.claims, iss="https://other.cloudflareaccess.com")))
        self.rejects(sign(self.claims), email="someone@example.com")
        self.rejects(sign(dict(self.claims, exp=self.now - 120)))
        self.rejects(sign(dict(self.claims, nbf=self.now + 600)))

    def test_rejects_unsigned_and_unknown_keys(self):
        head = b64(json.dumps({"alg": "none", "kid": "key-1"}).encode())
        self.rejects(f"{head}.{b64(json.dumps(self.claims).encode())}.")
        self.rejects(sign(self.claims, kid="other"))
        self.rejects("not-a-token")

    def test_team_names(self):
        self.assertEqual(access_jwt.team_domain("Example"), "example.cloudflareaccess.com")
        self.assertEqual(access_jwt.team_domain("https://example.cloudflareaccess.com/"),
                         "example.cloudflareaccess.com")
        with self.assertRaises(ValueError):
            access_jwt.team_domain("evil.com/x")

    def test_refetches_keys_after_rotation_with_cooldown(self):
        calls = []
        clock = [1000.0]

        def fetch(domain):
            calls.append(domain)
            return certs(domain)

        keys = access_jwt.KeySet(fetch=fetch, clock=lambda: clock[0])
        keys.key("example.cloudflareaccess.com", "key-1")
        clock[0] += access_jwt.REFRESH_COOLDOWN_SECONDS + 1
        with self.assertRaises(access_jwt.InvalidToken):
            keys.key("example.cloudflareaccess.com", "new")
        with self.assertRaises(access_jwt.InvalidToken):
            keys.key("example.cloudflareaccess.com", "new")
        self.assertEqual(len(calls), 2)  # Unknown kid fetched once, then cooled down.
        clock[0] += access_jwt.CERTS_TTL_SECONDS + 1
        keys.key("example.cloudflareaccess.com", "key-1")
        self.assertEqual(len(calls), 3)


if __name__ == "__main__":
    unittest.main()
