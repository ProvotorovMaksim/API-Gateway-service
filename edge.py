"""Public v4 edge. Hosted login and confidential token endpoint stay at Identity."""

import asyncio, json, os, re, ssl, time
from collections import deque
from urllib.parse import urlsplit
from uuid import uuid4
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import Response
from starlette.concurrency import run_in_threadpool
import httpx
from access_v4 import keys

app = FastAPI(redirect_slashes=False, docs_url=None, redoc_url=None, openapi_url=None)
I = "/api/v2/identity"
rules = {
    ("GET", "/tariffs"): ("billing", None),
    ("POST", "/api/v2/orders"): ("billing", "billing:orders:create"),
    ("GET", I + "/me"): ("identity", "identity:me:read"),
    **{
        ("POST", I + "/" + p): ("identity", None)
        for p in [
            "register",
            "email/verify",
            "email/resend",
            "password/reset-request",
            "password/reset",
        ]
    },
}
dynamic = [
    ("GET", r"/tariffs/[1-9][0-9]{0,9}", None),
    ("GET", r"/api/v2/payments/[1-9][0-9]{0,18}", "billing:payments:read"),
    (
        "POST",
        r"/api/v2/orders/[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}/payments",
        "billing:payments:create",
    ),
]
gate = asyncio.Semaphore(16)
buckets = {}


@app.middleware("http")
async def cors_errors(request: Request, call_next):
    response = await call_next(request)
    origin = request.headers.get("origin")
    if origin and origin == os.getenv("PUBLIC_ORIGIN"):
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Vary"] = "Origin"
    return response


def allow(ok, status=400):
    if not ok:
        raise HTTPException(status, "Request refused")


def route(method, path):
    for m, pattern, scope in dynamic:
        if m == method and re.fullmatch(pattern, path):
            return "billing", scope
    allow((method, path) in rules, 404)
    return rules[method, path]


def unique(items):
    d = dict(items)
    allow(len(d) == len(items))
    return d


def rate(peer):
    now = time.monotonic()
    if len(buckets) >= 4096 and peer not in buckets:
        for k, q in list(buckets.items()):
            if not q or q[-1] < now - 60:
                del buckets[k]
        allow(len(buckets) < 4096, 429)
    q = buckets.setdefault(peer, deque())
    while q and q[0] < now - 60:
        q.popleft()
    allow(len(q) < 120, 429)
    q.append(now)


def target(service):
    url = os.environ[service.upper() + "_ORIGIN"]
    u = urlsplit(url)
    allow(
        u.scheme == "https"
        and u.hostname
        and not (u.username or u.password or u.path or u.query or u.fragment),
        503,
    )
    return url


async def forward(service, method, path, params, headers, body):
    tls = ssl.create_default_context(cafile=os.environ.get("UPSTREAM_CA"))
    async with httpx.AsyncClient(
        base_url=target(service),
        timeout=10,
        trust_env=False,
        verify=tls,
        follow_redirects=False,
    ) as client:
        async with client.stream(
            method,
            path,
            params=params,
            headers={**headers, "Accept-Encoding": "identity"},
            content=body,
        ) as r:
            allow(
                not 300 <= r.status_code < 400 and "content-encoding" not in r.headers,
                502,
            )
            data = bytearray()
            async for chunk in r.aiter_raw():
                data.extend(chunk)
                allow(len(data) <= 1048576, 502)
            out = {"Cache-Control": "no-store", "X-Request-ID": headers["X-Request-ID"]}
            if r.headers.get("retry-after", "").isdigit():
                out["Retry-After"] = r.headers["retry-after"]
            if r.status_code >= 500:
                return Response(status_code=r.status_code, headers=out)
            allow(
                r.headers.get("content-type", "").split(";")[0] == "application/json"
                or not data,
                502,
            )
            return Response(
                bytes(data),
                status_code=r.status_code,
                headers=out,
                media_type="application/json",
            )


@app.get("/health")
async def health():
    return {"live": True}


@app.get("/ready")
async def ready():
    await run_in_threadpool(keys().get)
    return {"ready": True}


@app.api_route("/{path:path}", methods=["GET", "POST", "OPTIONS"], include_in_schema=False)
async def proxy(request: Request, path: str):
    allow(request.url.scheme == "https", 403)
    raw = request.scope["raw_path"]
    allow(raw == ("/" + path).encode() and b"%" not in raw and b"//" not in raw)
    method = request.method
    path = "/" + path
    origin = request.headers.get("origin")
    if method == "OPTIONS":
        for h in ("origin", "access-control-request-method", "access-control-request-headers"):
            allow(len(request.headers.getlist(h)) <= 1)
        allow(origin and origin == os.getenv("PUBLIC_ORIGIN"), 403)
        requested = request.headers.get("access-control-request-method", "")
        allow(requested in ("GET", "POST"), 405)
        route(requested, path)
        requested_headers = {
            h.strip().lower()
            for h in request.headers.get("access-control-request-headers", "").split(",")
            if h.strip()
        }
        allow(requested_headers <= {"authorization", "content-type", "idempotency-key", "x-request-id"}, 403)
        return Response(status_code=204, headers={
            "Access-Control-Allow-Origin": origin,
            "Access-Control-Allow-Methods": "GET, POST",
            "Access-Control-Allow-Headers": "Authorization, Content-Type, Idempotency-Key, X-Request-ID",
            "Access-Control-Max-Age": "300",
            "Vary": "Origin",
        })
    service, scope = route(method, path)
    rate(request.client.host)
    for h in [
        "authorization",
        "origin",
        "idempotency-key",
        "content-length",
        "content-type",
        "x-request-id",
    ]:
        allow(len(request.headers.getlist(h)) <= 1)
    allow(
        not any(
            k in request.headers
            for k in ("transfer-encoding", "content-encoding", "cookie")
        )
    )
    if "origin" in request.headers:
        allow(request.headers["origin"] == os.getenv("PUBLIC_ORIGIN"), 403)
    params = unique(request.query_params.multi_items())
    if path == "/tariffs":
        allow(
            set(params) == {"product_id"}
            and re.fullmatch("[1-9][0-9]{0,9}", params["product_id"])
        )
    else:
        allow(not params)
    rid = request.headers.get("x-request-id", str(uuid4()))
    allow(re.fullmatch("[A-Za-z0-9_-]{1,80}", rid))
    headers = {"X-Request-ID": rid}
    body = b""
    if method == "POST":
        allow(
            request.headers.get("content-type", "").split(";")[0] == "application/json",
            415,
        )
        size = request.headers.get("content-length", "")
        allow(size.isdigit() and len(size) <= 5 and int(size) <= 16384, 413)
        buf = bytearray()
        async for part in request.stream():
            buf.extend(part)
            allow(len(buf) <= int(size), 413)
        body = bytes(buf)
        allow(len(body) == int(size))
        try:
            allow(isinstance(json.loads(body, object_pairs_hook=unique), dict))
        except (ValueError, RecursionError):
            raise HTTPException(400)
        headers["Content-Type"] = "application/json"
        if service == "billing":
            k = request.headers.get("idempotency-key", "")
            allow(re.fullmatch("[!-~]{1,128}", k))
            headers["Idempotency-Key"] = k
    else:
        allow(request.headers.get("content-length", "0") == "0")
    allow(not gate.locked(), 429)
    async with gate:
        if scope:
            auth = request.headers.get("authorization", "")
            a = await run_in_threadpool(keys().read, auth, service)
            allow(
                a["token_kind"] in ("user", "delegated_user")
                and scope in a["scope"].split(),
                403,
            )
            headers["Authorization"] = auth
        try:
            result = await asyncio.wait_for(
                forward(service, method, path, params, headers, body), 15
            )
            return result
        except (TimeoutError, httpx.HTTPError, OSError):
            raise HTTPException(503) from None
