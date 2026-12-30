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
