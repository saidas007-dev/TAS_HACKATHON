from __future__ import annotations

import asyncio
import random
from dataclasses import dataclass
from typing import Any

import httpx


@dataclass(frozen=True)
class CentralApiError(Exception):
    status_code: int
    message: str
    payload: Any | None = None


@dataclass(frozen=True)
class CentralApiUnavailable(Exception):
    last_retry_after: int


class CentralApiClient:
    def __init__(self, *, base_url: str, token: str, http: httpx.AsyncClient):
        self._base_url = base_url.rstrip("/")
        self._token = token
        self._http = http

    async def request(self, method: str, path: str, *, params: dict[str, Any] | None = None) -> httpx.Response:
        headers = {"Authorization": f"Bearer {self._token}"}
        attempts = 0
        last_retry_after = 0

        while True:
            resp = await self._http.request(method, f"{self._base_url}{path}", headers=headers, params=params)
            if resp.status_code != 429:
                return resp

            attempts += 1
            try:
                body = resp.json()
            except Exception:
                body = {}

            retry_after = int(body.get("retryAfterSeconds") or 1)
            last_retry_after = retry_after
            if attempts > 3:
                raise CentralApiUnavailable(last_retry_after=last_retry_after)

            if attempts == 1:
                wait_s = retry_after
            else:
                base = retry_after * (2 ** (attempts - 1))
                wait_s = int(round(base * random.uniform(0.8, 1.2)))

            print(f"[retry {attempts}/3] waiting {wait_s}s before retrying {method.upper()} {path}")
            await asyncio.sleep(wait_s)

    async def get_user(self, user_id: int) -> dict[str, Any]:
        resp = await self.request("GET", f"/api/data/users/{user_id}")
        if resp.status_code == 404:
            raise CentralApiError(status_code=404, message="User not found")
        if resp.status_code != 200:
            raise CentralApiError(status_code=resp.status_code, message="Central API error", payload=_safe_json(resp))
        return resp.json()


def _safe_json(resp: httpx.Response) -> Any:
    try:
        return resp.json()
    except Exception:
        return {"raw": resp.text}
