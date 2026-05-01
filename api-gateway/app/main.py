import asyncio
import os
from typing import Dict, Iterable, Tuple

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware


SERVICE_NAME = "api-gateway"


def _split_csv(value: str) -> list[str]:
    return [part.strip() for part in value.split(",") if part.strip()]


USER_SERVICE_URL = os.getenv("USER_SERVICE_URL", "http://user-service:8001")
RENTAL_SERVICE_URL = os.getenv("RENTAL_SERVICE_URL", "http://rental-service:8002")
ANALYTICS_SERVICE_URL = os.getenv("ANALYTICS_SERVICE_URL", "http://analytics-service:8003")
AGENTIC_SERVICE_URL = os.getenv("AGENTIC_SERVICE_URL", "http://agentic-service:8004")

DOWNSTREAM: Dict[str, str] = {
    "user-service": USER_SERVICE_URL,
    "rental-service": RENTAL_SERVICE_URL,
    "analytics-service": ANALYTICS_SERVICE_URL,
    "agentic-service": AGENTIC_SERVICE_URL,
}

PROXY_PREFIXES: Dict[str, str] = {
    "/users": USER_SERVICE_URL,
    "/rentals": RENTAL_SERVICE_URL,
    "/analytics": ANALYTICS_SERVICE_URL,
    "/chat": AGENTIC_SERVICE_URL,
}


app = FastAPI(title="RentPi API Gateway")
from prometheus_fastapi_instrumentator import Instrumentator
Instrumentator().instrument(app).expose(app)

cors_origins = os.getenv("CORS_ALLOW_ORIGINS", "*")
allow_origins = ["*"] if cors_origins.strip() == "*" else _split_csv(cors_origins)
app.add_middleware(
    CORSMiddleware,
    allow_origins=allow_origins,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
async def root() -> dict:
    return {"service": SERVICE_NAME, "status": "OK"}


@app.get("/status")
async def status() -> dict:
    timeout = httpx.Timeout(connect=1.0, read=1.5, write=1.5, pool=1.5)
    async with httpx.AsyncClient(timeout=timeout) as client:

        async def check(name: str, base_url: str) -> Tuple[str, str]:
            try:
                resp = await client.get(f"{base_url}/status")
                if resp.status_code != 200:
                    return name, "UNHEALTHY"
                data = resp.json()
                return name, str(data.get("status", "OK"))
            except Exception:
                return name, "UNREACHABLE"

        results = await asyncio.gather(*(check(name, url) for name, url in DOWNSTREAM.items()))

    downstream = {name: status for name, status in results}
    return {"service": SERVICE_NAME, "status": "OK", "downstream": downstream}


def _choose_upstream(path: str) -> str | None:
    for prefix, upstream in PROXY_PREFIXES.items():
        if path == prefix or path.startswith(prefix + "/"):
            return upstream
    return None


def _filtered_request_headers(headers: Iterable[tuple[str, str]]) -> dict[str, str]:
    excluded = {
        "host",
        "content-length",
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailers",
        "transfer-encoding",
        "upgrade",
    }
    return {k: v for k, v in headers if k.lower() not in excluded}


def _filtered_response_headers(headers: httpx.Headers) -> dict[str, str]:
    excluded = {"content-length", "connection", "transfer-encoding"}
    out: dict[str, str] = {}
    for k, v in headers.items():
        if k.lower() in excluded:
            continue
        if k.lower().startswith("access-control-"):
            continue
        out[k] = v
    return out


@app.api_route(
    "/{full_path:path}",
    methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
)
async def proxy(full_path: str, request: Request) -> Response:
    path = "/" + full_path
    if path in {"/", "/status"}:
        return Response(status_code=404)

    upstream = _choose_upstream(path)
    if upstream is None:
        return Response(
            content=b"{\"error\":\"Unknown route\"}",
            status_code=404,
            media_type="application/json",
        )

    url = f"{upstream}{path}"
    headers = _filtered_request_headers(request.headers.items())
    body = await request.body()

    timeout = httpx.Timeout(connect=3.0, read=30.0, write=30.0, pool=30.0)
    async with httpx.AsyncClient(timeout=timeout) as client:
        try:
            upstream_resp = await client.request(
                request.method,
                url,
                params=dict(request.query_params),
                content=body,
                headers=headers,
            )
        except httpx.RequestError:
            return Response(
                content=b"{\"error\":\"Upstream service unreachable\"}",
                status_code=502,
                media_type="application/json",
            )

    return Response(
        content=upstream_resp.content,
        status_code=upstream_resp.status_code,
        headers=_filtered_response_headers(upstream_resp.headers),
        media_type=upstream_resp.headers.get("content-type"),
    )
