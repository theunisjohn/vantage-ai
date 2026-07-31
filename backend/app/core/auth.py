import base64
import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import Depends, HTTPException, status, Cookie, Header
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.context import CryptContext

from .config import get_settings
from app.core.logger import get_logger

logger = get_logger("AUTH")

_settings = get_settings()

SECRET_KEY = _settings.jwt_secret_key
ALGORITHM = _settings.jwt_algorithm
ACCESS_TOKEN_EXPIRE_MINUTES = _settings.access_token_expire_minutes
REFRESH_TOKEN_EXPIRE_DAYS = _settings.refresh_token_expire_days
REFRESH_TOKEN_MAX_LIFETIME_DAYS = _settings.refresh_token_max_lifetime_days
REFRESH_TOKEN_ABSOLUTE_LIMIT = _settings.refresh_token_absolute_limit

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="token")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode()).hexdigest()


# ---------------------------------------------------------------------------
# API keys (programmatic /api/<slug> access)
# ---------------------------------------------------------------------------

API_KEY_PREFIX = "vk_"


def generate_api_key() -> tuple[str, str, str]:
    """Return ``(raw, hash, prefix)`` for a fresh API key. The raw value is
    shown to the admin exactly once; only the sha256 hash is persisted. The
    prefix is a non-secret label for display in the UI."""
    raw = API_KEY_PREFIX + secrets.token_urlsafe(32)
    return raw, _hash_token(raw), raw[: len(API_KEY_PREFIX) + 8]


# ---------------------------------------------------------------------------
# Password
# ---------------------------------------------------------------------------

def _prehash(password: str) -> str:
    return base64.b64encode(hashlib.sha256(password.encode()).digest()).decode()


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(_prehash(plain_password), hashed_password)


def get_password_hash(password: str) -> str:
    return pwd_context.hash(_prehash(password))


# ---------------------------------------------------------------------------
# JWT
# ---------------------------------------------------------------------------

def create_access_token(data: dict, expires_minutes: int | None = None) -> str:
    payload = data.copy()
    minutes = expires_minutes or ACCESS_TOKEN_EXPIRE_MINUTES
    payload["exp"] = _utcnow() + timedelta(minutes=minutes)
    payload["type"] = "access"
    return jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)


def create_refresh_token(data: dict) -> tuple[str, str]:
    jti = uuid4().hex
    payload = data.copy()
    expire = _utcnow() + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)
    payload.update({"exp": expire, "type": "refresh", "jti": jti})
    raw_token = jwt.encode(payload, SECRET_KEY, algorithm=ALGORITHM)
    return raw_token, jti


def decode_refresh_token(refresh_token: str) -> dict:
    try:
        payload = jwt.decode(refresh_token, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid or expired refresh token")
    if payload.get("type") != "refresh":
        raise HTTPException(status_code=401, detail="Invalid token type")
    return payload


# ---------------------------------------------------------------------------
# FastAPI dependency guards
# ---------------------------------------------------------------------------

def get_current_user(access_token: str = Cookie(None)):
    if not access_token:
        raise HTTPException(status_code=401, detail="Not authenticated")
    try:
        payload = jwt.decode(access_token, SECRET_KEY, algorithms=[ALGORITHM])
    except JWTError:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    if payload.get("type") != "access":
        raise HTTPException(status_code=401, detail="Invalid token type")
    return payload


def require_group(group_name: str):
    async def group_checker(current_user=Depends(get_current_user)):
        if group_name not in current_user["groups"]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"User not in required group: {group_name}",
            )
        return current_user
    return group_checker


# ---------------------------------------------------------------------------
# Role-level guards
# ---------------------------------------------------------------------------

def require_minimum_role(max_clearance_level: int):
    async def role_checker(current_user=Depends(get_current_user)):
        user_clearance = current_user.get("clearance_level")
        if user_clearance is None or user_clearance > max_clearance_level:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Insufficient clearance. Required level: {max_clearance_level} or lower.",
            )
        return current_user
    return role_checker


# ---------------------------------------------------------------------------
# API-key dependency (public /api/<slug> surface)
# ---------------------------------------------------------------------------

async def get_api_user(x_api_key: str | None = Header(None, alias="X-API-Key")):
    """Authenticate a request by its ``X-API-Key`` header and return a
    ``current_user``-shaped dict so the existing chat services work unchanged.

    Clearance is synthesised as 4 (consumer): the API caller must NOT bypass
    the publish gate that builders (clearance <= 3) skip. Group/role ACLs are
    empty because the chat path gates on publish + workspace config, not groups.
    """
    # Imported lazily to avoid a core->orm import cycle at module load.
    from sqlalchemy import select
    from ..core.database import AsyncSessionLocal
    from ..orm.models.auth import User
    from ..orm.repository.database import (
        get_user_collection_ids,
        get_user_max_classification,
    )

    if not x_api_key:
        raise HTTPException(status_code=401, detail="Missing API key")

    hashed = _hash_token(x_api_key)
    async with AsyncSessionLocal() as db:
        user = (
            await db.execute(select(User).where(User.api_key_hash == hashed))
        ).scalar_one_or_none()
        # Generic 401 — don't reveal whether the key exists vs. is disabled.
        if user is None:
            raise HTTPException(status_code=401, detail="Invalid API key")
        if user.status != "active" or not user.allow_api:
            raise HTTPException(status_code=403, detail="API access is disabled for this user")
        # Carry the real max classification + collection grants so API
        # retrieval is scoped by RLS exactly like UI chat.
        max_classification = await get_user_max_classification(db, user.id)
        collection_ids = await get_user_collection_ids(db, user.id)
        return {
            "sub": str(user.id),
            "email": user.email,
            "full_name": user.full_name,
            "groups": [],
            "roles": [],
            "clearance_level": 4,
            "max_classification": max_classification,
            "collection_ids": collection_ids,
            "is_root": False,
        }
