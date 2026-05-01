from __future__ import annotations

import heapq
from contextlib import asynccontextmanager
from datetime import date, timedelta
from typing import Any

import httpx
from cachetools import TTLCache
from fastapi import FastAPI, HTTPException, Query, Request

from .central_api import CentralApiClient, CentralApiUnavailable, safe_json
from .date_utils import Month, add_days, date_range_days, iter_months, parse_iso_datetime_to_date, parse_yyyy_mm_dd
from .settings import settings


_categories_cache: TTLCache[str, list[str]] = TTLCache(maxsize=1, ttl=60 * 60)


def _central_unavailable_detail(last_retry_after: int) -> dict[str, Any]:
    return {
        "error": "Central API unavailable after 3 retries",
        "lastRetryAfter": last_retry_after,
        "suggestion": "Try again in ~2 minutes",
    }


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with httpx.AsyncClient(timeout=httpx.Timeout(connect=5.0, read=60.0, write=60.0, pool=60.0)) as http:
        app.state.central = CentralApiClient(
            base_url=settings.central_api_url,
            token=settings.central_api_token,
            http=http,
        )
        yield


app = FastAPI(title="RentPi Rental Service", lifespan=lifespan)
from prometheus_fastapi_instrumentator import Instrumentator
Instrumentator().instrument(app).expose(app)

@app.get("/status")
async def status() -> dict:
    return {"service": settings.service_name, "status": "OK"}


async def _get_valid_categories(central: CentralApiClient) -> list[str]:
    cached = _categories_cache.get("categories")
    if cached is not None:
        return cached

    resp = await central.request("GET", "/api/data/categories")
    if resp.status_code != 200:
        raise HTTPException(status_code=resp.status_code, detail=safe_json(resp))

    categories = list(resp.json().get("categories") or [])
    _categories_cache["categories"] = categories
    return categories


@app.get("/rentals/products")
async def list_products(request: Request) -> Any:
    central: CentralApiClient = app.state.central
    params = dict(request.query_params)
    category = params.get("category")
    if category:
        try:
            valid = await _get_valid_categories(central)
        except CentralApiUnavailable as exc:
            raise HTTPException(status_code=503, detail=_central_unavailable_detail(exc.last_retry_after))
        if category not in valid:
            raise HTTPException(
                status_code=400,
                detail={
                    "error": f"Invalid category '{category}'",
                    "validCategories": valid,
                },
            )

    try:
        resp = await central.request("GET", "/api/data/products", params=params)
    except CentralApiUnavailable as exc:
        raise HTTPException(status_code=503, detail=_central_unavailable_detail(exc.last_retry_after))

    if resp.status_code != 200:
        raise HTTPException(status_code=resp.status_code, detail={"error": "Central API error", "details": safe_json(resp)})
    return resp.json()


@app.get("/rentals/categories")
async def categories() -> Any:
    central: CentralApiClient = app.state.central
    try:
        valid = await _get_valid_categories(central)
    except CentralApiUnavailable as exc:
        raise HTTPException(status_code=503, detail=_central_unavailable_detail(exc.last_retry_after))
    return {"categories": valid}


@app.get("/rentals/products/{product_id}")
async def get_product(product_id: int, request: Request) -> Any:
    central: CentralApiClient = app.state.central
    try:
        resp = await central.request("GET", f"/api/data/products/{product_id}", params=dict(request.query_params))
    except CentralApiUnavailable as exc:
        raise HTTPException(status_code=503, detail=_central_unavailable_detail(exc.last_retry_after))

    if resp.status_code != 200:
        raise HTTPException(status_code=resp.status_code, detail={"error": "Central API error", "details": safe_json(resp)})
    return resp.json()


async def _fetch_all_rentals(
    central: CentralApiClient,
    *,
    product_id: int | None = None,
    renter_id: int | None = None,
    params: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    all_rows: list[dict[str, Any]] = []
    page = 1
    limit = 100

    while True:
        p: dict[str, Any] = {"page": page, "limit": limit}
        if params:
            p.update(params)
        if product_id is not None:
            p["product_id"] = product_id
        if renter_id is not None:
            p["renter_id"] = renter_id

        resp = await central.request("GET", "/api/data/rentals", params=p)
        if resp.status_code != 200:
            raise HTTPException(status_code=resp.status_code, detail={"error": "Central API error", "details": safe_json(resp)})
        body = resp.json()
        rows = list(body.get("data") or [])
        all_rows.extend(rows)
        if len(rows) < limit:
            break
        page += 1

    return all_rows


def _merge_intervals(intervals: list[tuple[date, date]]) -> list[tuple[date, date]]:
    if not intervals:
        return []
    intervals.sort(key=lambda x: x[0])
    merged: list[list[date]] = [[intervals[0][0], intervals[0][1]]]
    for start, end in intervals[1:]:
        last = merged[-1]
        if start <= last[1]:
            last[1] = max(last[1], end)
        else:
            merged.append([start, end])
    return [(s, e) for s, e in merged]


@app.get("/rentals/products/{product_id}/availability")
async def availability(
    product_id: int,
    from_: str = Query(alias="from"),
    to: str = Query(),
) -> Any:
    try:
        req_start = parse_yyyy_mm_dd(from_)
        req_end_inclusive = parse_yyyy_mm_dd(to)
    except ValueError:
        raise HTTPException(status_code=400, detail="from/to must be YYYY-MM-DD")

    if req_start > req_end_inclusive:
        raise HTTPException(status_code=400, detail="from must not be after to")

    central: CentralApiClient = app.state.central
    try:
        rentals = await _fetch_all_rentals(central, product_id=product_id)
    except CentralApiUnavailable as exc:
        raise HTTPException(status_code=503, detail=_central_unavailable_detail(exc.last_retry_after))

    intervals: list[tuple[date, date]] = []
    for r in rentals:
        start = parse_iso_datetime_to_date(r["rentalStart"])
        end_excl = parse_iso_datetime_to_date(r["rentalEnd"])
        intervals.append((start, end_excl))

    merged = _merge_intervals(intervals)

    req_end_excl = req_end_inclusive + timedelta(days=1)

    overlapping_busy: list[tuple[date, date]] = []
    for start, end_excl in merged:
        if start < req_end_excl and end_excl > req_start:
            overlapping_busy.append((start, end_excl))

    available = len(overlapping_busy) == 0

    free_windows: list[tuple[date, date]] = []
    cursor = req_start
    for start, end_excl in overlapping_busy:
        if start > cursor:
            free_windows.append((cursor, min(start, req_end_excl)))
        cursor = max(cursor, end_excl)
        if cursor >= req_end_excl:
            break
    if cursor < req_end_excl:
        free_windows.append((cursor, req_end_excl))

    def fmt_range(start: date, end_excl: date) -> dict[str, str]:
        # Display as inclusive end (end_excl - 1 day)
        return {
            "start": start.isoformat(),
            "end": (end_excl - timedelta(days=1)).isoformat(),
        }

    return {
        "productId": product_id,
        "from": req_start.isoformat(),
        "to": req_end_inclusive.isoformat(),
        "available": available,
        "busyPeriods": [fmt_range(s, e) for s, e in overlapping_busy],
        "freeWindows": [fmt_range(s, e) for s, e in free_windows if date_range_days(s, e) > 0],
    }


@app.get("/rentals/kth-busiest-date")
async def kth_busiest_date(
    from_: str = Query(alias="from"),
    to: str = Query(),
    k: int = Query(),
) -> Any:
    if k <= 0:
        raise HTTPException(status_code=400, detail="k must be a positive integer")

    try:
        start_month = Month.parse(from_)
        end_month = Month.parse(to)
    except ValueError:
        raise HTTPException(status_code=400, detail="from/to must be YYYY-MM")

    if (start_month.year, start_month.month) > (end_month.year, end_month.month):
        raise HTTPException(status_code=400, detail="from must not be after to")

    months = iter_months(start_month, end_month)
    if len(months) > 12:
        raise HTTPException(status_code=400, detail="Max range is 12 months")

    central: CentralApiClient = app.state.central
    heap: list[tuple[int, int, str]] = []  # (count, -ordinal, date)

    try:
        for m in months:
            resp = await central.request(
                "GET",
                "/api/data/rentals/stats",
                params={"group_by": "date", "month": str(m)},
            )
            if resp.status_code != 200:
                raise HTTPException(status_code=resp.status_code, detail=safe_json(resp))
            rows = list(resp.json().get("data") or [])
            for row in rows:
                date_str = str(row.get("date"))
                count = int(row.get("count") or 0)
                try:
                    ordinal = date.fromisoformat(date_str).toordinal()
                except ValueError:
                    continue
                item = (count, -ordinal, date_str)
                if len(heap) < k:
                    heapq.heappush(heap, item)
                else:
                    if item > heap[0]:
                        heapq.heapreplace(heap, item)
    except CentralApiUnavailable as exc:
        raise HTTPException(status_code=503, detail=_central_unavailable_detail(exc.last_retry_after))

    if len(heap) < k:
        raise HTTPException(status_code=404, detail="k exceeds available dates")

    count, _neg_ord, date_str = heap[0]
    return {"from": from_, "to": to, "k": k, "date": date_str, "rentalCount": count}


@app.get("/rentals/users/{user_id}/top-categories")
async def top_categories(user_id: int, k: int = 5) -> Any:
    if k <= 0:
        raise HTTPException(status_code=400, detail="k must be a positive integer")

    central: CentralApiClient = app.state.central
    try:
        rentals = await _fetch_all_rentals(central, renter_id=user_id)
    except CentralApiUnavailable as exc:
        raise HTTPException(status_code=503, detail=_central_unavailable_detail(exc.last_retry_after))

    if not rentals:
        return {"userId": user_id, "topCategories": []}

    product_ids = [int(r.get("productId")) for r in rentals if r.get("productId") is not None]
    unique_product_ids = sorted(set(product_ids))

    # Fetch product details via batch endpoint (max 50 IDs per call)
    product_to_category: dict[int, str] = {}
    try:
        for i in range(0, len(unique_product_ids), 50):
            chunk = unique_product_ids[i : i + 50]
            resp = await central.request(
                "GET",
                "/api/data/products/batch",
                params={"ids": ",".join(str(x) for x in chunk)},
            )
            if resp.status_code != 200:
                raise HTTPException(status_code=resp.status_code, detail=safe_json(resp))
            body = resp.json()
            for p in body.get("data") or []:
                try:
                    pid = int(p.get("id"))
                except Exception:
                    continue
                category = p.get("category")
                if isinstance(category, str):
                    product_to_category[pid] = category
    except CentralApiUnavailable as exc:
        raise HTTPException(status_code=503, detail=_central_unavailable_detail(exc.last_retry_after))

    counts: dict[str, int] = {}
    for pid in product_ids:
        category = product_to_category.get(pid)
        if category is None:
            continue
        counts[category] = counts.get(category, 0) + 1

    # Top-k via min-heap (count asc, category desc as tie-break so worst pops)
    heap: list[tuple[int, str]] = []
    for category, count in counts.items():
        item = (count, category)
        if len(heap) < k:
            heapq.heappush(heap, item)
        else:
            if item > heap[0]:
                heapq.heapreplace(heap, item)

    top = sorted(heap, key=lambda x: (-x[0], x[1]))
    return {
        "userId": user_id,
        "topCategories": [{"category": cat, "rentalCount": cnt} for cnt, cat in top],
    }


@app.get("/rentals/products/{product_id}/free-streak")
async def free_streak(product_id: int, year: int) -> Any:
    if year < 1900 or year > 2100:
        raise HTTPException(status_code=400, detail="year must be a reasonable 4-digit year")

    year_start = date(year, 1, 1)
    year_end_excl = date(year + 1, 1, 1)

    central: CentralApiClient = app.state.central
    try:
        rentals = await _fetch_all_rentals(central, product_id=product_id)
    except CentralApiUnavailable as exc:
        raise HTTPException(status_code=503, detail=_central_unavailable_detail(exc.last_retry_after))

    intervals: list[tuple[date, date]] = []
    for r in rentals:
        start = parse_iso_datetime_to_date(r["rentalStart"])
        end_excl = parse_iso_datetime_to_date(r["rentalEnd"])
        # Clip to year
        start = max(start, year_start)
        end_excl = min(end_excl, year_end_excl)
        if start < end_excl:
            intervals.append((start, end_excl))

    busy = _merge_intervals(intervals)

    best_start = year_start
    best_end_excl = year_start
    best_days = 0

    cursor = year_start
    for start, end_excl in busy:
        if start > cursor:
            days = date_range_days(cursor, start)
            if days > best_days:
                best_days = days
                best_start = cursor
                best_end_excl = start
        cursor = max(cursor, end_excl)
        if cursor >= year_end_excl:
            break

    if cursor < year_end_excl:
        days = date_range_days(cursor, year_end_excl)
        if days > best_days:
            best_days = days
            best_start = cursor
            best_end_excl = year_end_excl

    if best_days <= 0:
        to_inclusive = best_start
    else:
        to_inclusive = best_end_excl - timedelta(days=1)

    return {
        "productId": product_id,
        "year": year,
        "longestFreeStreak": {
            "from": best_start.isoformat(),
            "to": to_inclusive.isoformat(),
            "days": best_days,
        },
    }


@app.get("/rentals/merged-feed")
async def merged_feed(productIds: str, limit: int = 30) -> Any:
    try:
        ids = [int(x) for x in productIds.split(",") if x.strip()]
    except ValueError:
        raise HTTPException(status_code=400, detail="productIds must be comma-separated integers")

    ids = list(dict.fromkeys(ids))  # dedupe, preserve order
    if not (1 <= len(ids) <= 10):
        raise HTTPException(status_code=400, detail="productIds must contain 1-10 integers")
    if limit <= 0 or limit > 100:
        raise HTTPException(status_code=400, detail="limit must be a positive integer <= 100")

    central: CentralApiClient = app.state.central

    class Cursor:
        def __init__(self, product_id: int):
            self.product_id = product_id
            self.page = 1
            self.limit = 100
            self.buffer: list[dict[str, Any]] = []
            self.idx = 0
            self.done = False

        async def ensure_buffer(self) -> None:
            if self.done:
                return
            if self.idx < len(self.buffer):
                return
            resp = await central.request(
                "GET",
                "/api/data/rentals",
                params={"product_id": self.product_id, "page": self.page, "limit": self.limit},
            )
            if resp.status_code != 200:
                raise HTTPException(status_code=resp.status_code, detail=safe_json(resp))
            body = resp.json()
            self.buffer = list(body.get("data") or [])
            self.idx = 0
            if len(self.buffer) < self.limit:
                self.done = True
            self.page += 1

        async def next_item(self) -> dict[str, Any] | None:
            await self.ensure_buffer()
            if self.idx >= len(self.buffer):
                return None
            item = self.buffer[self.idx]
            self.idx += 1
            return item

    try:
        cursors = {pid: Cursor(pid) for pid in ids}
        heap: list[tuple[str, int, dict[str, Any]]] = []  # (rentalStart, productId, record)
        for pid, cur in cursors.items():
            item = await cur.next_item()
            if item is None:
                continue
            heapq.heappush(heap, (str(item.get("rentalStart")), pid, item))

        feed: list[dict[str, Any]] = []
        while heap and len(feed) < limit:
            rental_start, pid, item = heapq.heappop(heap)
            feed.append(
                {
                    "rentalId": int(item.get("id")),
                    "productId": int(item.get("productId")),
                    "rentalStart": parse_iso_datetime_to_date(item.get("rentalStart")).isoformat(),
                    "rentalEnd": parse_iso_datetime_to_date(item.get("rentalEnd")).isoformat(),
                }
            )
            nxt = await cursors[pid].next_item()
            if nxt is not None:
                heapq.heappush(heap, (str(nxt.get("rentalStart")), pid, nxt))
    except CentralApiUnavailable as exc:
        raise HTTPException(status_code=503, detail=_central_unavailable_detail(exc.last_retry_after))

    return {"productIds": ids, "limit": limit, "feed": feed}
