"""Resource server. Only configured HTTPS issuer supplies verification keys."""

import json, os, re, ssl, threading, time
from functools import lru_cache
from urllib.parse import urlsplit
import httpx, jwt
from fastapi import HTTPException


def require(x, code=401):
    if not x:
        raise HTTPException(code, "Access denied")


class KeySet:
    def __init__(self, issuer, ca=None):
        u = urlsplit(issuer)
        require(
            u.scheme == "https"
            and u.hostname
            and not (u.username or u.password or u.query or u.fragment or u.path),
            503,
        )
        self.issuer = issuer
        self.tls = ssl.create_default_context(cafile=ca)
        self.lock = threading.Lock()
        self.keys = {}
        self.updated = self.attempt = -1e9
        self.failures = self.unknown = 0

    def fetch(self):
        with httpx.Client(
            timeout=3, verify=self.tls, trust_env=False, follow_redirects=False
        ) as c:
            with c.stream(
                "GET",
                self.issuer + "/.well-known/jwks.json",
                headers={"Accept-Encoding": "identity"},
            ) as r:
                require(
                    r.status_code == 200 and "content-encoding" not in r.headers, 503
                )
                data = bytearray()
                for part in r.iter_raw():
                    data.extend(part)
                    require(len(data) <= 32768, 503)
        return json.loads(data)["keys"]

    def get(self, kid=None):
        with self.lock:
            now = time.monotonic()
            denied = os.getenv("REVOKED_KIDS", "").split()
            require(kid not in denied)
            if now - self.updated >= 60 or (kid and kid not in self.keys):
                if now - self.attempt >= 5:
                    self.attempt = now
                    try:
                        entries = self.fetch()
                        require(0 < len(entries) <= 8)
                        new = {}
                        for k in entries:
                            require(
                                set(k) == {"kty", "kid", "n", "e", "alg", "use"}
                                and (k["kty"], k["alg"], k["use"])
                                == ("RSA", "RS256", "sig")
                            )
                            require(
                                re.fullmatch("[a-zA-Z0-9_-]{1,64}", k["kid"])
                                and k["kid"] not in new
                            )
                            key = jwt.algorithms.RSAAlgorithm.from_jwk(k)
                            require(key.key_size >= 2048)
                            new[k["kid"]] = key
                        self.keys = new
                        self.updated = now
                    except Exception:
                        self.failures += 1
            require(now - self.updated < 60 and set(self.keys) - set(denied), 503)
            if kid is None:
                return
            if kid not in self.keys:
                self.unknown += 1
                raise HTTPException(401)
            return self.keys[kid]

    def read(self, header, aud):
        require(header.startswith("Bearer ") and len(header) < 8192)
        raw = header[7:]
        try:
            h = jwt.get_unverified_header(raw)
            require(
                set(h) == {"kid", "alg", "typ"}
                and h["typ"] == "at+jwt"
                and h["alg"] == "RS256"
                and re.fullmatch("[a-zA-Z0-9_-]{1,64}", h["kid"])
            )
            a = jwt.decode(
                raw,
                self.get(h["kid"]),
                algorithms=["RS256"],
                issuer=self.issuer,
                audience=aud,
                options={
                    "strict_aud": True,
                    "require": "iss aud sub iat exp jti client_id token_kind scope".split(),
                },
            )
            require(
                type(a["iat"]) is type(a["exp"]) is int
                and 0 < a["exp"] - a["iat"] <= 300
                and a["jti"]
            )
            client = a["client_id"]
            require(
                re.fullmatch("[a-z0-9-]{1,64}", client)
                and re.fullmatch(r"[a-z:-]+( [a-z:-]+)*", a["scope"])
            )
            kind = a["token_kind"]
            require(kind in ("user", "admin", "service", "delegated_user"))
            if kind == "service":
                require(a["sub"] == "svc:" + client)
            else:
                require(
                    re.fullmatch("[1-9][0-9]{0,9}", a["sub"])
                    and int(a["sub"]) <= 2147483647
                )
            if kind == "delegated_user":
                require(a.get("act") == {"sub": "svc:" + client})
            else:
                require("act" not in a)
            products = a.get("products", [])
            require(
                isinstance(products, list)
                and all(type(i) is int and i > 0 for i in products)
            )
            return a
        except (jwt.PyJWTError, ValueError, TypeError, KeyError, OverflowError):
            raise HTTPException(401) from None


@lru_cache(maxsize=1)
def keys():
    return KeySet(os.environ["JWT_ISSUER"], os.getenv("JWT_CA_FILE"))
