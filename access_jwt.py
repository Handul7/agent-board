"""Verify Cloudflare Access JWTs without third-party packages.

The dashboard listener only trusts a request from Cloudflare after checking the
RS256 signature against the team's published keys, the application audience,
the issuer, the validity window and the signed-in email.
"""

import base64
import hashlib
import hmac
import json
import re
import threading
import time
import urllib.request

CERTS_TTL_SECONDS = 3600
REFRESH_COOLDOWN_SECONDS = 60
CLOCK_SKEW_SECONDS = 60
TEAM = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
AUD = re.compile(r"[a-f0-9]{64}")
# DER prefix of DigestInfo for SHA-256 (RFC 8017, section 9.2).
SHA256_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")


class InvalidToken(Exception):
    pass


def team_domain(team):
    value = (team or "").strip().lower().removeprefix("https://").rstrip("/")
    value = value.removesuffix(".cloudflareaccess.com")
    if not TEAM.fullmatch(value):
        raise ValueError("Cloudflare Zero Trust 팀 이름을 확인해 주세요.")
    return f"{value}.cloudflareaccess.com"


def valid_aud(aud):
    return isinstance(aud, str) and bool(AUD.fullmatch(aud))


def _b64(segment):
    if not isinstance(segment, str) or not re.fullmatch(r"[A-Za-z0-9_-]*", segment):
        raise InvalidToken("bad encoding")
    return base64.urlsafe_b64decode(segment + "=" * (-len(segment) % 4))


def _integer(segment):
    return int.from_bytes(_b64(segment), "big")


def rs256_valid(message, signature, n, e):
    """RSASSA-PKCS1-v1_5 verification with SHA-256."""
    size = (n.bit_length() + 7) // 8
    if len(signature) != size or size < 256:  # Require RSA-2048 or stronger.
        return False
    value = int.from_bytes(signature, "big")
    if value >= n:
        return False
    decoded = pow(value, e, n).to_bytes(size, "big")
    digest = SHA256_PREFIX + hashlib.sha256(message).digest()
    padding = size - len(digest) - 3
    if padding < 8:
        return False
    expected = b"\x00\x01" + b"\xff" * padding + b"\x00" + digest
    return hmac.compare_digest(decoded, expected)


class KeySet:
    """Caches the team's signing keys and refetches when an unknown key ID appears."""

    def __init__(self, fetch=None, clock=time.time):
        self._fetch = fetch or self._download
        self._clock = clock
        self._lock = threading.Lock()
        self._keys = {}
        self._domain = None
        self._loaded = 0.0
        self._attempted = 0.0

    @staticmethod
    def _download(domain):
        request = urllib.request.Request(f"https://{domain}/cdn-cgi/access/certs",
                                         headers={"User-Agent": "agent-board"})
        with urllib.request.urlopen(request, timeout=5) as response:
            return json.loads(response.read(1 << 20))

    def _load(self, domain):
        document = self._fetch(domain)
        keys = {}
        for item in (document or {}).get("keys", []):
            if (isinstance(item, dict) and item.get("kty") == "RSA" and item.get("alg", "RS256") == "RS256"
                    and isinstance(item.get("kid"), str)):
                keys[item["kid"]] = (_integer(item["n"]), _integer(item["e"]))
        if not keys:
            raise InvalidToken("no signing keys")
        self._keys, self._domain, self._loaded = keys, domain, self._clock()

    def key(self, domain, kid):
        with self._lock:
            now = self._clock()
            stale = domain != self._domain or now - self._loaded > CERTS_TTL_SECONDS
            missing = kid not in self._keys
            if (stale or missing) and now - self._attempted > (0 if stale else REFRESH_COOLDOWN_SECONDS):
                self._attempted = now
                try:
                    self._load(domain)
                except (OSError, ValueError, KeyError, TypeError, InvalidToken):
                    if domain != self._domain:
                        raise InvalidToken("signing keys unavailable") from None
            if domain != self._domain or kid not in self._keys:
                raise InvalidToken("unknown signing key")
            return self._keys[kid]


def verify(token, team, aud, email, keys, now=None):
    """Return the verified claims, or raise InvalidToken."""
    if not isinstance(token, str) or token.count(".") != 2 or len(token) > 8192:
        raise InvalidToken("malformed token")
    domain = team_domain(team)
    if not valid_aud(aud):
        raise InvalidToken("audience is not configured")
    head, body, signature = token.split(".")
    try:
        header = json.loads(_b64(head))
        claims = json.loads(_b64(body))
    except ValueError:
        raise InvalidToken("malformed token") from None
    if not isinstance(header, dict) or header.get("alg") != "RS256" or not isinstance(header.get("kid"), str):
        raise InvalidToken("unsupported algorithm")
    n, e = keys.key(domain, header["kid"])
    if not rs256_valid(f"{head}.{body}".encode("ascii"), _b64(signature), n, e):
        raise InvalidToken("bad signature")
    if not isinstance(claims, dict):
        raise InvalidToken("malformed claims")
    now = time.time() if now is None else now
    audience = claims.get("aud")
    audiences = audience if isinstance(audience, list) else [audience]
    if aud not in audiences:
        raise InvalidToken("wrong audience")
    if claims.get("iss") != f"https://{domain}":
        raise InvalidToken("wrong issuer")
    expires, not_before = claims.get("exp"), claims.get("nbf", claims.get("iat", 0))
    if type(expires) not in (int, float) or expires + CLOCK_SKEW_SECONDS < now:
        raise InvalidToken("expired")
    if type(not_before) in (int, float) and not_before - CLOCK_SKEW_SECONDS > now:
        raise InvalidToken("not yet valid")
    signed_email = claims.get("email")
    if not isinstance(signed_email, str) or not isinstance(email, str) or \
            signed_email.casefold() != email.casefold():
        raise InvalidToken("wrong user")
    return claims
