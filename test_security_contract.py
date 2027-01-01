import json
import time
import uuid

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi import HTTPException

import edge
from access_v4 import KeySet


def _keyset():
    private = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return private, private.public_key()


def _claims(**overrides):
    now = int(time.time())
    result = {
        "iss": "https://identity.test",
        "aud": "billing",
        "sub": "2",
        "iat": now,
        "exp": now + 300,
        "jti": str(uuid.uuid4()),
        "client_id": "e-commerce",
        "token_kind": "user",
        "scope": "billing:orders:create",
        "products": [1],
    }
    result.update(overrides)
    return result


def test_rs256_only_and_claim_contract(monkeypatch):
    private, public = _keyset()
    server = KeySet("https://identity.test")
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(public)
    raw_fields = json.loads(jwk)
    fields = {
        name: raw_fields[name] for name in ("kty", "n", "e")
    }
    fields.update(kid="first-v4", alg="RS256", use="sig")
    monkeypatch.setattr(server, "fetch", lambda: [fields])

    good = jwt.encode(
        _claims(), private, algorithm="RS256", headers={"kid": "first-v4", "typ": "at+jwt"}
    )
    assert server.read("Bearer " + good, "billing")["sub"] == "2"

    hs = jwt.encode(
        _claims(), "synthetic-hs256-negative-test-key-32", algorithm="HS256", headers={"kid": "first-v4", "typ": "at+jwt"}
    )
    with pytest.raises(HTTPException) as exc:
        server.read("Bearer " + hs, "billing")
    assert exc.value.status_code == 401

    for bad in (
        jwt.encode(_claims(aud="other"), private, algorithm="RS256", headers={"kid": "first-v4", "typ": "at+jwt"}),
        jwt.encode(_claims(exp=int(time.time()) - 1), private, algorithm="RS256", headers={"kid": "first-v4", "typ": "at+jwt"}),
    ):
        with pytest.raises(HTTPException) as exc:
            server.read("Bearer " + bad, "billing")
        assert exc.value.status_code == 401


def test_upstream_requires_https(monkeypatch):
    monkeypatch.setenv("BILLING_ORIGIN", "http://billing:8443")
    with pytest.raises(HTTPException) as exc:
        edge.target("billing")
    assert exc.value.status_code == 503
