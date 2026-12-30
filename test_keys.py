import concurrent.futures, json
import jwt, pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from access_v4 import KeySet
from fastapi import HTTPException


def public(kid):
    k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    fields = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(k.public_key()))
    return dict(
        kid=kid, alg="RS256", use="sig", **{f: fields[f] for f in ("kty", "n", "e")}
    )


def test_rotation(monkeypatch):
    a, b = public("a"), public("b")
    server = KeySet("https://identity.test")
    published = [a]
    calls = []

    def fetch():
        calls.append(True)
        return published

    monkeypatch.setattr(server, "fetch", fetch)

    def unknown(i):
        with pytest.raises(HTTPException) as e:
            server.get(str(i))
        assert e.value.status_code == 401

    with concurrent.futures.ThreadPoolExecutor(5) as pool:
        list(pool.map(unknown, range(100)))
    assert len(calls) == 1
    first = server.get("a")
    published.append(b)
    server.attempt -= 6
    server.get("b")
    assert server.get("a").public_numbers() == first.public_numbers()
    monkeypatch.setenv("REVOKED_KIDS", "a")
    with pytest.raises(HTTPException):
        server.get("a")
    server.get("b")
    server.updated -= 61
    server.attempt -= 6
    monkeypatch.setattr(server, "fetch", lambda: (_ for _ in ()).throw(TimeoutError()))
    with pytest.raises(HTTPException) as e:
        server.get("b")
    assert e.value.status_code == 503 and server.failures == 1


def test_issuer():
    for bad in [
        "http://identity.test",
        "https://identity.test/keys",
        "https://user@identity.test",
    ]:
        with pytest.raises(HTTPException):
            KeySet(bad)
