from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any

import httpx
from fastapi import Depends, FastAPI, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .central_api import CentralApiClient, CentralApiError, CentralApiUnavailable
from .db import SessionLocal, engine
from .models import Base, User
from .security import create_access_token, decode_token, hash_password, verify_password
from .settings import settings


security = HTTPBearer(auto_error=False)


class RegisterRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    password: str = Field(min_length=6, max_length=200)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=200)


def _discount_percent(security_score: int) -> int:
    if 80 <= security_score <= 100:
        return 20
    if 60 <= security_score <= 79:
        return 15
    if 40 <= security_score <= 59:
        return 10
    if 20 <= security_score <= 39:
        return 5
    return 0


async def get_current_user_payload(
    creds: HTTPAuthorizationCredentials | None = Depends(security),
) -> dict[str, Any]:
    if creds is None or creds.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Missing Bearer token")
    try:
        return decode_token(creds.credentials)
    except ValueError:
        raise HTTPException(status_code=401, detail="Invalid token")


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with httpx.AsyncClient(timeout=httpx.Timeout(connect=5.0, read=30.0, write=30.0, pool=30.0)) as http:
        app.state.central = CentralApiClient(
            base_url=settings.central_api_url,
            token=settings.central_api_token,
            http=http,
        )
        yield


app = FastAPI(title="RentPi User Service", lifespan=lifespan)
from prometheus_fastapi_instrumentator import Instrumentator
Instrumentator().instrument(app).expose(app)

@app.get("/status")
async def status() -> dict:
    return {"service": settings.service_name, "status": "OK"}


@app.post("/users/register")
async def register(req: RegisterRequest) -> dict:
    async with SessionLocal() as session:
        existing = await session.scalar(select(User).where(User.email == req.email.lower()))
        if existing is not None:
            raise HTTPException(status_code=409, detail="Email already registered")

        user = User(
            name=req.name.strip(),
            email=req.email.lower(),
            password_hash=hash_password(req.password),
        )
        session.add(user)
        try:
            await session.commit()
        except IntegrityError:
            await session.rollback()
            raise HTTPException(status_code=409, detail="Email already registered")
        await session.refresh(user)

    token = create_access_token(user_id=user.id, name=user.name, email=user.email)
    return {"token": token, "user": {"id": user.id, "name": user.name, "email": user.email}}


@app.post("/users/login")
async def login(req: LoginRequest) -> dict:
    async with SessionLocal() as session:
        user = await session.scalar(select(User).where(User.email == req.email.lower()))

    if user is None or not verify_password(req.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid credentials")

    token = create_access_token(user_id=user.id, name=user.name, email=user.email)
    return {"token": token, "user": {"id": user.id, "name": user.name, "email": user.email}}


@app.get("/users/me")
async def me(payload: dict[str, Any] = Depends(get_current_user_payload)) -> dict:
    return {
        "id": int(payload.get("sub")),
        "name": payload.get("name"),
        "email": payload.get("email"),
    }


@app.get("/users/{user_id}/discount")
async def discount(user_id: int) -> dict:
    central: CentralApiClient = app.state.central
    try:
        user = await central.get_user(user_id)
        score = int(user.get("securityScore") or 0)
        return {"userId": user_id, "securityScore": score, "discountPercent": _discount_percent(score)}
    except CentralApiUnavailable as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "error": "Central API unavailable after 3 retries",
                "lastRetryAfter": exc.last_retry_after,
                "suggestion": "Try again in ~2 minutes",
            },
        )
    except CentralApiError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
