"""Authentication, password hashing, opaque Bearer tokens, and eval token API."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, status

from .db import get_db
from .models import (
    SUPPORTED_CITIES,
    AuthResponse,
    EvalTokenRequest,
    EvalTokenResponse,
    UserCreate,
    UserLogin,
    UserPublic,
)

router = APIRouter(tags=["auth"])

SCRYPT_N = int(os.getenv("SCRYPT_N", "16384"))
SCRYPT_R = int(os.getenv("SCRYPT_R", "8"))
SCRYPT_P = int(os.getenv("SCRYPT_P", "1"))
AUTH_TOKEN_TTL_HOURS = int(os.getenv("AUTH_TOKEN_TTL_HOURS", "24"))
EVAL_TOKEN_TTL_HOURS = int(os.getenv("EVAL_TOKEN_TTL_HOURS", "4"))


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Password hashing (stdlib scrypt + per-user random salt + constant-time eq)
# ---------------------------------------------------------------------------


def hash_password(password: str) -> str:
    """Hash a plaintext password using scrypt with a 16-byte random salt."""
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
    )
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored scrypt hash."""
    try:
        scheme, n_s, r_s, p_s, salt_hex, hash_hex = stored_hash.split("$")
        if scheme != "scrypt":
            return False
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(hash_hex)
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n_s),
            r=int(r_s),
            p=int(p_s),
        )
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


# ---------------------------------------------------------------------------
# Opaque DB Bearer tokens (raw token returned once; SHA-256 hash stored)
# ---------------------------------------------------------------------------


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def create_access_token(
    conn: sqlite3.Connection,
    user_id: str,
    ttl_hours: int = AUTH_TOKEN_TTL_HOURS,
) -> str:
    """Generate and persist a revocable opaque Bearer token for ``user_id``."""
    raw_token = secrets.token_urlsafe(32)
    token_hash = _hash_token(raw_token)
    now = _utcnow()
    expires = now + timedelta(hours=ttl_hours)
    conn.execute(
        """
        INSERT INTO auth_tokens (token_hash, user_id, created_at, expires_at, revoked)
        VALUES (?, ?, ?, ?, 0)
        """,
        (token_hash, user_id, _iso(now), _iso(expires)),
    )
    return raw_token


def _row_to_user_public(row: sqlite3.Row) -> UserPublic:
    return UserPublic(
        id=row["id"],
        email=row["email"],
        name=row["name"],
        diet=row["diet"],
        allergens=json.loads(row["allergens_json"]),
        city=row["city"],
        address=row["address"],
        lat=float(row["lat"]),
        lng=float(row["lng"]),
        budget=row["budget"],
        is_eval=bool(row["is_eval"]),
        created_at=datetime.fromisoformat(row["created_at"]),
    )


def get_user_by_token(raw_token: str) -> UserPublic | None:
    """Resolve a raw Bearer token to its active, non-expired UserPublic."""
    if not raw_token:
        return None
    token_hash = _hash_token(raw_token)
    with get_db() as conn:
        row = conn.execute(
            """
            SELECT u.*, t.expires_at, t.revoked
            FROM auth_tokens t
            JOIN users u ON u.id = t.user_id
            WHERE t.token_hash = ?
            """,
            (token_hash,),
        ).fetchone()
    if row is None or row["revoked"]:
        return None
    expires_at = datetime.fromisoformat(row["expires_at"])
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if _utcnow() >= expires_at:
        return None
    return _row_to_user_public(row)


def _extract_bearer_token(authorization: str | None) -> str:
    if not authorization:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Authorization header",
            headers={"WWW-Authenticate": "Bearer"},
        )
    parts = authorization.split()
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1]:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid Authorization header format; expected 'Bearer <token>'",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return parts[1]


def get_current_user(
    authorization: str | None = Header(default=None, alias="Authorization"),
) -> UserPublic:
    """FastAPI dependency returning the authenticated user or raising 401."""
    raw_token = _extract_bearer_token(authorization)
    user = get_user_by_token(raw_token)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


# ---------------------------------------------------------------------------
# Internal helper for creating a user row
# ---------------------------------------------------------------------------


def _insert_user(
    conn: sqlite3.Connection,
    *,
    email: str,
    name: str,
    password_hash: str,
    diet: str,
    allergens: list[str],
    city: str,
    address: str | None,
    lat: float | None,
    lng: float | None,
    budget: int | None,
    is_eval: bool = False,
) -> UserPublic:
    city_defaults = SUPPORTED_CITIES[city]
    resolved_address = (address or "").strip() or str(city_defaults["address"])
    resolved_lat = float(lat) if lat is not None else float(city_defaults["lat"])
    resolved_lng = float(lng) if lng is not None else float(city_defaults["lng"])

    user_id = f"U-{uuid.uuid4().hex[:12]}"
    created_at = _iso(_utcnow())
    allergens_json = json.dumps(allergens, separators=(",", ":"))

    conn.execute(
        """
        INSERT INTO users (
            id, email, name, password_hash, diet, allergens_json,
            city, address, lat, lng, budget, is_eval, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            user_id,
            email,
            name,
            password_hash,
            diet,
            allergens_json,
            city,
            resolved_address,
            resolved_lat,
            resolved_lng,
            budget,
            1 if is_eval else 0,
            created_at,
        ),
    )

    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    assert row is not None
    return _row_to_user_public(row)


# ---------------------------------------------------------------------------
# API Endpoints
# ---------------------------------------------------------------------------


@router.post(
    "/api/auth/signup",
    response_model=AuthResponse,
    status_code=status.HTTP_201_CREATED,
)
def signup(payload: UserCreate) -> AuthResponse:
    """Register a new user account and return a Bearer token."""
    pw_hash = hash_password(payload.password)
    try:
        with get_db() as conn:
            user = _insert_user(
                conn,
                email=payload.email,
                name=payload.name,
                password_hash=pw_hash,
                diet=payload.diet,
                allergens=payload.allergens,
                city=payload.city,
                address=payload.address,
                lat=payload.lat,
                lng=payload.lng,
                budget=payload.budget,
                is_eval=False,
            )
            token = create_access_token(conn, user.id, ttl_hours=AUTH_TOKEN_TTL_HOURS)
    except sqlite3.IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists",
        ) from exc

    return AuthResponse(token=token, user=user)


@router.post("/api/auth/login", response_model=AuthResponse)
def login(payload: UserLogin) -> AuthResponse:
    """Authenticate an existing user and issue a new Bearer token."""
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE email = ?",
            (payload.email,),
        ).fetchone()
        if row is None or not verify_password(payload.password, row["password_hash"]):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password",
                headers={"WWW-Authenticate": "Bearer"},
            )
        user = _row_to_user_public(row)
        token = create_access_token(conn, user.id, ttl_hours=AUTH_TOKEN_TTL_HOURS)

    return AuthResponse(token=token, user=user)


@router.get("/api/auth/me", response_model=UserPublic)
def me(current_user: UserPublic = Depends(get_current_user)) -> UserPublic:
    """Return the profile of the currently authenticated user."""
    return current_user


@router.post("/api/eval/token", response_model=EvalTokenResponse)
def eval_token(payload: EvalTokenRequest) -> EvalTokenResponse:
    """Create a fresh isolated eval user in the requested city and return a Bearer token.

    Required hackathon contract:
    Accepts ``{"diet": ..., "allergens": [...], "city": "...", "budget": 500}``
    and returns ``{"token": "..."}``.
    """
    unique_id = uuid.uuid4().hex
    eval_email = f"eval-{unique_id}@eval.twiggy-genie.local"
    eval_password_hash = hash_password(secrets.token_urlsafe(32))

    with get_db() as conn:
        user = _insert_user(
            conn,
            email=eval_email,
            name=f"Eval User ({payload.city})",
            password_hash=eval_password_hash,
            diet=payload.diet,
            allergens=payload.allergens,
            city=payload.city,
            address=None,
            lat=None,
            lng=None,
            budget=payload.budget,
            is_eval=True,
        )
        token = create_access_token(conn, user.id, ttl_hours=EVAL_TOKEN_TTL_HOURS)

    return EvalTokenResponse(token=token)
