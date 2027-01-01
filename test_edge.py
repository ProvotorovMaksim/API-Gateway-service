import asyncio, httpx, edge


def test_routes(monkeypatch):
    calls = []

    class Keys:
        def read(self, t, aud):
            assert aud == "billing"
            return dict(scope="billing:orders:create", token_kind=t)

    async def forward(*args):
        calls.append(args)
        return edge.Response(status_code=202, headers={"Retry-After": "5"})

    monkeypatch.setattr(edge, "keys", Keys)
    monkeypatch.setattr(edge, "forward", forward)

    async def run():
        async with httpx.AsyncClient(
            base_url="https://gateway.test", transport=httpx.ASGITransport(app=edge.app)
        ) as h:
            for p in [
                "/api/grafana",
                "/internal/metrics",
                "/oauth/token",
                "/api/v2/orders/",
                "/api/v2/ordersX",
                "/api/v2/%6frders",
                "/api/v2/identity/login",
                "/api/v2/orders?x=1&x=2",
            ]:
                assert (await h.post(p, json={})).status_code >= 400
            p = "/api/v2/orders"
            headers = {
                "X-User-Id": "1",
                "X-Forwarded-For": "localhost",
                "X-Scopes": "admin",
                "Authorization": "service",
                "Idempotency-Key": "sample",
            }
            assert (await h.post(p, headers=headers, json={})).status_code == 403
            headers["Authorization"] = "user"
            assert (
                await h.post(
                    p,
                    headers={**headers, "content-type": "application/json"},
                    content=b'{"a":1,"a":2}',
                )
            ).status_code == 400
            r = await h.post(p, headers=headers, json={})
            assert r.status_code == 202 and r.headers["retry-after"] == "5"
            assert len(calls) == 1 and set(calls[0][4]) == {
                "Authorization",
                "Idempotency-Key",
                "Content-Type",
                "X-Request-ID",
            }

    asyncio.run(run())


def test_ingress_boundaries(monkeypatch):
    calls = []

    async def failing(*args):
        calls.append(args)
        raise httpx.ReadTimeout("internal address")

    monkeypatch.setattr(edge, "buckets", {})
    monkeypatch.setattr(edge, "forward", failing)
    monkeypatch.setenv("PUBLIC_ORIGIN", "https://shop.test")

    async def run():
        async with httpx.AsyncClient(
            base_url="https://edge.test", transport=httpx.ASGITransport(app=edge.app)
        ) as h:
            path = "/api/v2/identity/register"
            for name in ("origin", "authorization", "idempotency-key", "x-request-id"):
                r = await h.post(path, headers=[(name, "a"), (name, "b")], json={})
                assert r.status_code == 400
            for headers in ({"cookie": "a=b"}, {"origin": "https://other.test"}):
                r = await h.post(path, headers=headers, json={})
                assert r.status_code in (400, 403)
                assert "access-control-allow-origin" not in r.headers
            assert (await h.post(path, json={"data": "a" * 16384})).status_code == 413
            assert (await h.get("/tariffs?product_id=1&product_id=1")).status_code == 400
            assert not calls
            r = await h.post(path, json={}, headers={"authorization": "untrusted"})
            assert r.status_code == 503 and "internal" not in r.text
            assert len(calls) == 1 and "Authorization" not in calls[0][4]
            edge.buckets.clear()
            for _ in range(120):
                edge.rate("127.0.0.1")
            r = await h.get("/tariffs?product_id=1", headers={"X-Forwarded-For": "192.0.2.1"})
            assert r.status_code == 429 and len(calls) == 1

    asyncio.run(run())
