from __future__ import annotations

import json
import re
from contextlib import asynccontextmanager
from datetime import datetime, timezone, date
from typing import Any

import httpx
from fastapi import FastAPI, HTTPException, Header
from motor.motor_asyncio import AsyncIOMotorClient
from pydantic import BaseModel, Field

from .central_api import CentralApiClient, CentralApiUnavailable, safe_json
from .settings import settings
import grpc
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage
from .rentpi_pb2 import RecommendationRequest
from .rentpi_pb2_grpc import AnalyticsServiceStub


RENTPI_KEYWORDS = [
    "rental",
    "rentals",
    "product",
    "products",
    "category",
    "price",
    "discount",
    "available",
    "availability",
    "renter",
    "owner",
    "rentpi",
    "booking",
    "gear",
    "surge",
    "peak",
    "trending",
    "recommend",
]


def _is_on_topic(message: str) -> bool:
    lower = message.lower()
    return any(kw in lower for kw in RENTPI_KEYWORDS)


def _now() -> datetime:
    return datetime.now(tz=timezone.utc)


def _central_unavailable_detail(last_retry_after: int) -> dict[str, Any]:
    return {
        "error": "Central API unavailable after 3 retries",
        "lastRetryAfter": last_retry_after,
        "suggestion": "Try again in ~2 minutes",
    }


class ChatRequest(BaseModel):
    sessionId: str = Field(min_length=1, max_length=200)
    message: str = Field(min_length=1, max_length=4000)


class ChatReply(BaseModel):
    sessionId: str
    reply: str


def _extract_dates(message: str) -> list[str]:
    return re.findall(r"\b\d{4}-\d{2}-\d{2}\b", message)


def _extract_months(message: str) -> list[str]:
    # Avoid matching YYYY-MM from YYYY-MM-DD by using negative lookahead
    return re.findall(r"\b\d{4}-\d{2}\b(?!-)" , message)


def _extract_first_int(message: str) -> int | None:
    m = re.search(r"\b(\d{1,9})\b", message)
    if not m:
        return None
    try:
        return int(m.group(1))
    except Exception:
        return None


def _fallback_title(first_message: str) -> str:
    words = [w for w in re.split(r"\s+", first_message.strip()) if w]
    title = " ".join(words[:5])
    title = re.sub(r"[^A-Za-z0-9\s]", "", title).strip()
    return title or "RentPi Chat"


async def _ensure_indexes(app: FastAPI) -> None:
    sessions = app.state.mongo_db.sessions
    messages = app.state.mongo_db.messages
    await sessions.create_index("sessionId", unique=True)
    await sessions.create_index("lastMessageAt")
    await messages.create_index([("sessionId", 1), ("timestamp", 1)])


@asynccontextmanager
async def lifespan(app: FastAPI):
    mongo_client = AsyncIOMotorClient(settings.mongo_uri, serverSelectionTimeoutMS=5000)
    mongo_db = mongo_client.get_default_database()

    async with httpx.AsyncClient(timeout=httpx.Timeout(connect=5.0, read=60.0, write=60.0, pool=60.0)) as http:
        app.state.http = http
        app.state.central = CentralApiClient(base_url=settings.central_api_url, token=settings.central_api_token, http=http)
        app.state.mongo_client = mongo_client
        app.state.mongo_db = mongo_db

        channel = grpc.aio.insecure_channel("analytics-service:50051")
        app.state.analytics_grpc = AnalyticsServiceStub(channel)
        app.state.grpc_channel = channel

        await _ensure_indexes(app)
        yield

    await app.state.grpc_channel.close()
    mongo_client.close()


app = FastAPI(title="RentPi Agentic Service", lifespan=lifespan)
from prometheus_fastapi_instrumentator import Instrumentator
Instrumentator().instrument(app).expose(app)

@app.get("/status")
async def status() -> dict:
    return {"service": settings.service_name, "status": "OK"}


async def _load_history(session_id: str) -> tuple[str | None, list[dict[str, Any]]]:
    sessions = app.state.mongo_db.sessions
    messages = app.state.mongo_db.messages

    session = await sessions.find_one({"sessionId": session_id})
    name = session.get("name") if session else None

    rows = await messages.find({"sessionId": session_id}).sort("timestamp", 1).to_list(length=5000)
    return name, rows


def _build_llm(api_key: str) -> ChatGoogleGenerativeAI:
    return ChatGoogleGenerativeAI(
        model="gemini-2.5-flash",
        google_api_key=api_key,
        temperature=0.2,
    )


async def _grounding_context(message: str) -> dict[str, Any]:
    lower = message.lower()
    http: httpx.AsyncClient = app.state.http
    central: CentralApiClient = app.state.central

    # Most rented category
    if "category" in lower and ("most" in lower or "top" in lower) and ("rental" in lower or "rentals" in lower):
        resp = await central.request("GET", "/api/data/rentals/stats", params={"group_by": "category"})
        if resp.status_code != 200:
            return {"error": "Central API error", "details": safe_json(resp)}
        return {"type": "category_stats", "data": resp.json()}

    # Availability
    if "availability" in lower or "available" in lower:
        pid = _extract_first_int(message)
        dates = _extract_dates(message)
        if pid is None or len(dates) < 2:
            return {
                "type": "availability",
                "error": "Need productId and two dates like YYYY-MM-DD YYYY-MM-DD",
            }
        resp = await http.get(
            f"{settings.rental_service_url}/rentals/products/{pid}/availability",
            params={"from": dates[0], "to": dates[1]},
        )
        if resp.status_code != 200:
            return {"type": "availability", "error": "Rental service error", "details": resp.json()}
        return {"type": "availability", "data": resp.json()}

    # Recommendations / trending
    if "recommend" in lower or "trending" in lower or "season" in lower:
        dates = _extract_dates(message)
        d = dates[0] if dates else date.today().isoformat()
        try:
            grpc_client: AnalyticsServiceStub = app.state.analytics_grpc
            resp = await grpc_client.GetRecommendations(RecommendationRequest(date=d, limit=5))
            recs = [{"productId": r.product_id, "name": r.name, "category": r.category, "score": r.score} for r in resp.recommendations]
            return {"type": "recommendations", "data": {"date": resp.date, "recommendations": recs}}
        except grpc.RpcError as e:
            return {"type": "recommendations", "error": f"Analytics gRPC error: {e.details()}"}

    # Peak window
    if "peak" in lower or "rush" in lower or "7-day" in lower:
        months = _extract_months(message)
        if len(months) < 2:
            return {"type": "peak_window", "error": "Provide from/to months like 2024-01 2024-06"}
        resp = await http.get(
            f"{settings.analytics_service_url}/analytics/peak-window",
            params={"from": months[0], "to": months[1]},
        )
        if resp.status_code != 200:
            return {"type": "peak_window", "error": "Analytics service error", "details": resp.json()}
        return {"type": "peak_window", "data": resp.json()}

    # Surge days
    if "surge" in lower:
        months = _extract_months(message)
        if not months:
            return {"type": "surge_days", "error": "Provide a month like 2024-03"}
        resp = await http.get(
            f"{settings.analytics_service_url}/analytics/surge-days",
            params={"month": months[0]},
        )
        if resp.status_code != 200:
            return {"type": "surge_days", "error": "Analytics service error", "details": resp.json()}
        return {"type": "surge_days", "data": resp.json()}

    return {"type": "unknown", "note": "No grounding route matched"}


def _deterministic_reply(context: dict[str, Any]) -> str:
    if context.get("error"):
        return f"I couldn't fetch the required data: {context.get('error')}."

    t = context.get("type")
    if t == "category_stats":
        rows = list((context.get("data") or {}).get("data") or [])
        if not rows:
            return "I couldn't find any category rental stats right now."
        rows.sort(key=lambda r: (-int(r.get("rental_count") or 0), str(r.get("category") or "")))
        top = rows[0]
        return f"{top.get('category')} led with {top.get('rental_count')} rentals."

    if t == "availability":
        data = context.get("data")
        if not data:
            return str(context.get("error") or "I need a productId and a from/to date range.")
        if data.get("available"):
            return "That product is available for the requested dates."
        return "That product is not available for the requested dates."

    if t == "recommendations":
        data = context.get("data") or {}
        recs = data.get("recommendations") or []
        if not recs:
            return "No seasonal recommendations found for that date window."
        names = ", ".join(str(r.get("name")) for r in recs[:5])
        return f"Top seasonal picks: {names}."

    if t == "peak_window":
        data = context.get("data") or {}
        peak = data.get("peakWindow") or {}
        if not peak:
            return "I couldn't compute the peak window from the available data."
        return f"Peak 7-day window: {peak.get('from')} to {peak.get('to')} with {peak.get('totalRentals')} rentals."

    if t == "surge_days":
        data = context.get("data") or {}
        rows = data.get("data") or []
        if not rows:
            return "No surge-day data available for that month."
        sample = next((r for r in rows if r.get("nextSurgeDate")), None)
        if not sample:
            return "No future surge days found within that month."
        return f"Example: after {sample.get('date')}, next surge is {sample.get('nextSurgeDate')} ({sample.get('daysUntil')} days later)."

    return "Ask me about categories, availability, peak windows, surge days, or recommendations."


@app.post("/chat", response_model=ChatReply)
async def chat(
    req: ChatRequest,
    x_llm_api_key: str | None = Header(default=None),
    x_gemini_api_key: str | None = Header(default=None),
) -> Any:
    api_key = (x_llm_api_key or x_gemini_api_key or settings.gemini_api_key or "").strip() or None

    if not _is_on_topic(req.message):
        reply = "Sorry — I can only help with RentPi rentals, products, categories, trends, discounts, and availability."
        await _persist_message(req.sessionId, req.message, reply)
        return {"sessionId": req.sessionId, "reply": reply}

    session_name, history_rows = await _load_history(req.sessionId)
    is_new_session = session_name is None

    try:
        context = await _grounding_context(req.message)
    except CentralApiUnavailable as exc:
        raise HTTPException(status_code=503, detail=_central_unavailable_detail(exc.last_retry_after))

    sessions = app.state.mongo_db.sessions
    messages = app.state.mongo_db.messages

    # Save user message immediately
    now = _now()
    await messages.insert_one({"sessionId": req.sessionId, "role": "user", "content": req.message, "timestamp": now})

    system = (
        "You are the RentPi assistant. Use ONLY the provided JSON data context for any numbers. "
        "If data is missing or an upstream service failed, say so explicitly. Be concise and helpful."
    )
    
    lc_messages = [SystemMessage(content=system)]

    for r in history_rows[-50:]:
        if r.get("role") == "user":
            lc_messages.append(HumanMessage(content=str(r["content"])))
        elif r.get("role") == "assistant":
            lc_messages.append(AIMessage(content=str(r["content"])))

    lc_messages.append(
        HumanMessage(
            content=(
                "DATA_CONTEXT_JSON:\n"
                + json.dumps(context, ensure_ascii=False, default=str)
                + "\n\nUSER_MESSAGE:\n"
                + req.message
            )
        )
    )

    try:
        if api_key is None or context.get("error"):
            reply = _deterministic_reply(context)
        else:
            llm = _build_llm(api_key)
            response = await llm.ainvoke(lc_messages)
            reply = str(response.content).strip() or _deterministic_reply(context)
    except Exception:
        reply = _deterministic_reply({"error": "LLM call failed"})

    await messages.insert_one({"sessionId": req.sessionId, "role": "assistant", "content": reply, "timestamp": _now()})

    # Create / update session document
    if is_new_session:
        name = await _generate_session_title(req.message, api_key=api_key)
        await sessions.insert_one(
            {
                "sessionId": req.sessionId,
                "name": name,
                "createdAt": now,
                "lastMessageAt": _now(),
            }
        )
    else:
        await sessions.update_one({"sessionId": req.sessionId}, {"$set": {"lastMessageAt": _now()}})

    return {"sessionId": req.sessionId, "reply": reply}


async def _generate_session_title(first_message: str, *, api_key: str | None) -> str:
    system = "You generate short chat titles."
    prompt = (
        "Given this first user message, reply with ONLY a short 3-5 word title for this conversation. "
        "No punctuation.\n\n" + first_message
    )
    if api_key is None:
        return _fallback_title(first_message)

    try:
        llm = _build_llm(api_key)
        response = await llm.ainvoke([SystemMessage(content=system), HumanMessage(content=prompt)])
        title = str(response.content).strip()
        title = re.sub(r"[\r\n]+", " ", title).strip()
        title = re.sub(r"[^A-Za-z0-9\s]", "", title).strip()
        return title or _fallback_title(first_message)
    except Exception:
        return _fallback_title(first_message)


async def _persist_message(session_id: str, user_message: str, assistant_reply: str) -> None:
    sessions = app.state.mongo_db.sessions
    messages = app.state.mongo_db.messages
    now = _now()
    existing = await sessions.find_one({"sessionId": session_id})
    is_new = existing is None
    await messages.insert_one({"sessionId": session_id, "role": "user", "content": user_message, "timestamp": now})
    await messages.insert_one({"sessionId": session_id, "role": "assistant", "content": assistant_reply, "timestamp": _now()})
    if is_new:
        name = _fallback_title(user_message)
        await sessions.insert_one({"sessionId": session_id, "name": name, "createdAt": now, "lastMessageAt": _now()})
    else:
        await sessions.update_one({"sessionId": session_id}, {"$set": {"lastMessageAt": _now()}})


@app.get("/chat/sessions")
async def list_sessions() -> Any:
    sessions = app.state.mongo_db.sessions
    rows = await sessions.find({}).sort("lastMessageAt", -1).to_list(length=200)
    return {
        "sessions": [
            {
                "sessionId": r.get("sessionId"),
                "name": r.get("name"),
                "lastMessageAt": r.get("lastMessageAt").isoformat().replace("+00:00", "Z") if r.get("lastMessageAt") else None,
            }
            for r in rows
        ]
    }


@app.get("/chat/{sessionId}/history")
async def chat_history(sessionId: str) -> Any:
    sessions = app.state.mongo_db.sessions
    messages = app.state.mongo_db.messages
    session = await sessions.find_one({"sessionId": sessionId})
    if not session:
        raise HTTPException(status_code=404, detail="Session not found")

    rows = await messages.find({"sessionId": sessionId}).sort("timestamp", 1).to_list(length=5000)
    return {
        "sessionId": sessionId,
        "name": session.get("name"),
        "messages": [
            {
                "role": r.get("role"),
                "content": r.get("content"),
                "timestamp": r.get("timestamp").isoformat().replace("+00:00", "Z") if r.get("timestamp") else None,
            }
            for r in rows
        ],
    }


@app.delete("/chat/{sessionId}")
async def delete_session(sessionId: str) -> Any:
    sessions = app.state.mongo_db.sessions
    messages = app.state.mongo_db.messages
    await messages.delete_many({"sessionId": sessionId})
    res = await sessions.delete_one({"sessionId": sessionId})
    if res.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Session not found")
    return {"deleted": True, "sessionId": sessionId}
