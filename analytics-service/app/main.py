from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import date, timedelta
from typing import Any

import asyncio
import httpx
import grpc
from cachetools import TTLCache
from fastapi import FastAPI, HTTPException, Query

from .central_api import CentralApiClient, CentralApiUnavailable, safe_json
from .date_utils import Month, each_day, iter_months, parse_iso_datetime_to_date, parse_yyyy_mm_dd, shift_year
from .settings import settings
from .rentpi_pb2 import RecommendationResponse, Recommendation
from .rentpi_pb2_grpc import AnalyticsServiceServicer, add_AnalyticsServiceServicer_to_server


_recommendations_cache: TTLCache[str, Any] = TTLCache(maxsize=256, ttl=10 * 60)


def _central_unavailable_detail(last_retry_after: int) -> dict[str, Any]:
    return {
        "error": "Central API unavailable after 3 retries",
        "lastRetryAfter": last_retry_after,
        "suggestion": "Try again in ~2 minutes",
    }


class AnalyticsGrpc(AnalyticsServiceServicer):
    def __init__(self, central: CentralApiClient):
        self.central = central

    async def GetRecommendations(self, request, context):
        try:
            target = parse_yyyy_mm_dd(request.date)
        except ValueError:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, "date must be YYYY-MM-DD")

        limit = request.limit if request.limit > 0 else 10
        if limit > 50:
            limit = 50

        try:
            res = await _get_recommendations_logic(self.central, target, limit)
            recs = [
                Recommendation(
                    product_id=r["productId"],
                    name=r["name"],
                    category=r["category"],
                    score=r["score"]
                )
                for r in res["recommendations"]
            ]
            return RecommendationResponse(date=res["date"], recommendations=recs)
        except CentralApiUnavailable as exc:
            context.abort(grpc.StatusCode.UNAVAILABLE, "Central API unavailable")
        except Exception as e:
            context.abort(grpc.StatusCode.INTERNAL, str(e))


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with httpx.AsyncClient(timeout=httpx.Timeout(connect=5.0, read=60.0, write=60.0, pool=60.0)) as http:
        central = CentralApiClient(
            base_url=settings.central_api_url,
            token=settings.central_api_token,
            http=http,
        )
        app.state.central = central
        
        server = grpc.aio.server()
        add_AnalyticsServiceServicer_to_server(AnalyticsGrpc(central), server)
        server.add_insecure_port("[::]:50051")
        await server.start()
        
        yield
        
        await server.stop(None)


app = FastAPI(title="RentPi Analytics Service", lifespan=lifespan)
from prometheus_fastapi_instrumentator import Instrumentator
Instrumentator().instrument(app).expose(app)

@app.get("/status")
async def status() -> dict:
    return {"service": settings.service_name, "status": "OK"}


async def _month_daily_counts(central: CentralApiClient, month: Month) -> dict[date, int]:
    resp = await central.request(
        "GET",
        "/api/data/rentals/stats",
        params={"group_by": "date", "month": str(month)},
    )
    if resp.status_code != 200:
        raise HTTPException(status_code=resp.status_code, detail=safe_json(resp))

    rows = list(resp.json().get("data") or [])
    out: dict[date, int] = {}
    for row in rows:
        try:
            d = date.fromisoformat(str(row.get("date")))
        except Exception:
            continue
        out[d] = int(row.get("count") or 0)
    return out


@app.get("/analytics/peak-window")
async def peak_window(
    from_: str = Query(alias="from"),
    to: str = Query(),
) -> Any:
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

    start_date = start_month.first_day()
    end_date = end_month.last_day()
    all_dates = each_day(start_date, end_date)
    if len(all_dates) < 7:
        raise HTTPException(status_code=400, detail="Not enough data for a 7-day window")

    central: CentralApiClient = app.state.central
    counts: dict[date, int] = {}
    try:
        for m in months:
            counts.update(await _month_daily_counts(central, m))
    except CentralApiUnavailable as exc:
        raise HTTPException(status_code=503, detail=_central_unavailable_detail(exc.last_retry_after))

    series = [counts.get(d, 0) for d in all_dates]

    window_sum = sum(series[:7])
    best_sum = window_sum
    best_idx = 0
    for i in range(7, len(series)):
        window_sum += series[i] - series[i - 7]
        if window_sum > best_sum:
            best_sum = window_sum
            best_idx = i - 6

    best_from = all_dates[best_idx]
    best_to = best_from + timedelta(days=6)
    return {
        "from": from_,
        "to": to,
        "peakWindow": {"from": best_from.isoformat(), "to": best_to.isoformat(), "totalRentals": best_sum},
    }


@app.get("/analytics/surge-days")
async def surge_days(month: str) -> Any:
    try:
        m = Month.parse(month)
    except ValueError:
        raise HTTPException(status_code=400, detail="month must be YYYY-MM")

    start = m.first_day()
    end = m.last_day()
    days = each_day(start, end)

    central: CentralApiClient = app.state.central
    try:
        month_counts = await _month_daily_counts(central, m)
    except CentralApiUnavailable as exc:
        raise HTTPException(status_code=503, detail=_central_unavailable_detail(exc.last_retry_after))

    counts = [month_counts.get(d, 0) for d in days]

    next_idx: list[int | None] = [None] * len(days)
    stack: list[int] = []
    for i, c in enumerate(counts):
        while stack and c > counts[stack[-1]]:
            prev = stack.pop()
            next_idx[prev] = i
        stack.append(i)

    data: list[dict[str, Any]] = []
    for i, d in enumerate(days):
        j = next_idx[i]
        if j is None:
            data.append({"date": d.isoformat(), "count": counts[i], "nextSurgeDate": None, "daysUntil": None})
        else:
            data.append(
                {
                    "date": d.isoformat(),
                    "count": counts[i],
                    "nextSurgeDate": days[j].isoformat(),
                    "daysUntil": (days[j] - d).days,
                }
            )

    return {"month": month, "data": data}


async def _fetch_rentals_in_window(central: CentralApiClient, start: date, end: date) -> list[dict[str, Any]]:
    all_rows: list[dict[str, Any]] = []
    page = 1
    limit = 100
    while True:
        resp = await central.request(
            "GET",
            "/api/data/rentals",
            params={
                "from": start.isoformat(),
                "to": end.isoformat(),
                "page": page,
                "limit": limit,
            },
        )
        if resp.status_code != 200:
            raise HTTPException(status_code=resp.status_code, detail=safe_json(resp))
        body = resp.json()
        rows = list(body.get("data") or [])
        all_rows.extend(rows)
        if len(rows) < limit:
            break
        page += 1
    return all_rows


async def _get_recommendations_logic(central: CentralApiClient, target: date, limit: int) -> dict[str, Any]:
    cache_key = f"{target.isoformat()}:{limit}"
    cached = _recommendations_cache.get(cache_key)
    if cached is not None:
        return cached

    window_start = target - timedelta(days=7)
    window_end = target + timedelta(days=7)

    product_counts: dict[int, int] = {}

    for years_back in (1, 2):
        start = shift_year(window_start, years_back)
        end = shift_year(window_end, years_back)
        rentals = await _fetch_rentals_in_window(central, start, end)
        for r in rentals:
            try:
                rental_start = parse_iso_datetime_to_date(r.get("rentalStart"))
            except Exception:
                continue
            if rental_start < start or rental_start > end:
                continue
            try:
                pid = int(r.get("productId"))
            except Exception:
                continue
            product_counts[pid] = product_counts.get(pid, 0) + 1

    if not product_counts:
        result = {"date": target.isoformat(), "recommendations": []}
        _recommendations_cache[cache_key] = result
        return result

    top = sorted(product_counts.items(), key=lambda kv: (-kv[1], kv[0]))[:limit]
    top_ids = [pid for pid, _ in top]

    # Enrich with product name/category using batch endpoint
    product_map: dict[int, dict[str, Any]] = {}
    for i in range(0, len(top_ids), 50):
        chunk = top_ids[i : i + 50]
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
            product_map[pid] = p

    recs: list[dict[str, Any]] = []
    for pid, score in top:
        p = product_map.get(pid)
        if not p:
            continue
        recs.append(
            {
                "productId": pid,
                "name": p.get("name"),
                "category": p.get("category"),
                "score": score,
            }
        )

    result = {"date": target.isoformat(), "recommendations": recs}
    _recommendations_cache[cache_key] = result
    return result


@app.get("/analytics/recommendations")
async def recommendations(date: str, limit: int = 10) -> Any:
    if limit <= 0 or limit > 50:
        raise HTTPException(status_code=400, detail="limit must be a positive integer (max 50)")
    try:
        target = parse_yyyy_mm_dd(date)
    except ValueError:
        raise HTTPException(status_code=400, detail="date must be YYYY-MM-DD")

    central: CentralApiClient = app.state.central
    try:
        return await _get_recommendations_logic(central, target, limit)
    except CentralApiUnavailable as exc:
        raise HTTPException(status_code=503, detail=_central_unavailable_detail(exc.last_retry_after))
