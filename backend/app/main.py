"""FastAPI application entrypoint for Twiggy Genie (Phase 3)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from fastapi import Depends, FastAPI, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from starlette.types import ASGIApp, Receive, Scope, Send

from . import commerce
from .agent import stream_agent_turn
from .auth import get_current_user, router as auth_router
from .db import seed_db
from .guardrails import GuardrailError
from .mcp_server import create_streamable_http_app, mcp_asgi_app, mcp_server
from .models import CartItemAdd, UserPublic


class CartItemQuantityUpdate(BaseModel):
    quantity: int = Field(ge=0, le=50)


class PlaceOrderRequest(BaseModel):
    confirmation_id: str | None = Field(default=None)
    confirmed_high_value: bool = Field(default=False)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    session_id: str | None = Field(default=None, max_length=128)


class _NormalizeMCPPathMiddleware:
    """Rewrite exact ``/mcp`` to ``/mcp/`` so clients never hit a 307 redirect."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope.get("path") == "/mcp":
            updated = dict(scope)
            updated["path"] = "/mcp/"
            updated["raw_path"] = b"/mcp/"
            await self.app(updated, receive, send)
            return
        await self.app(scope, receive, send)


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    seed_db()
    mcp_asgi_app.set_app(create_streamable_http_app())
    async with mcp_server.session_manager.run():
        yield


app = FastAPI(
    title="Twiggy Genie API",
    version="0.3.0",
    description="Deterministic food-ordering commerce API + remote MCP server (/mcp).",
    lifespan=lifespan,
)

# Order matters: CORSMiddleware is added last so it runs outermost for OPTIONS preflight.
app.add_middleware(_NormalizeMCPPathMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.exception_handler(GuardrailError)
async def _guardrail_exception_handler(
    _request: Request,
    exc: GuardrailError,
) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content=exc.to_dict())


app.include_router(auth_router)


# ---------------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------------


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    return {"status": "ok"}


# ---------------------------------------------------------------------------
# Restaurants & Menu
# ---------------------------------------------------------------------------


@app.get("/api/restaurants", tags=["restaurants"])
def list_restaurants(
    city: str | None = Query(default=None),
    cuisine: str | None = Query(default=None),
    query: str | None = Query(default=None),
    min_rating: float | None = Query(default=None, ge=0.0, le=5.0),
    max_price: int | None = Query(default=None, gt=0),
    min_spice: int | None = Query(default=None, ge=0, le=5),
    max_eta_minutes: int | None = Query(default=None, gt=0),
    diet: str | None = Query(default=None),
    allergens: list[str] | None = Query(default=None),
    open_only: bool = Query(default=False),
) -> dict[str, Any]:
    return commerce.search_restaurants(
        city=city,
        cuisine=cuisine,
        query=query,
        min_rating=min_rating,
        max_price=max_price,
        min_spice=min_spice,
        max_eta_minutes=max_eta_minutes,
        diet=diet,
        allergens=allergens,
        open_only=open_only,
    )


@app.get("/api/restaurants/{restaurant_id}/menu", tags=["restaurants"])
def restaurant_menu(
    restaurant_id: str,
    current_user: UserPublic = Depends(get_current_user),
) -> dict[str, Any]:
    return commerce.get_menu(restaurant_id, current_user)


# ---------------------------------------------------------------------------
# Cart (isolated per authenticated user, keyed strictly by dish_id)
# ---------------------------------------------------------------------------


@app.get("/api/cart", tags=["cart"])
def get_cart(current_user: UserPublic = Depends(get_current_user)) -> dict[str, Any]:
    return commerce.view_cart(current_user.id)


@app.post("/api/cart/items", tags=["cart"])
def add_cart_item(
    payload: CartItemAdd,
    current_user: UserPublic = Depends(get_current_user),
) -> dict[str, Any]:
    return commerce.add_to_cart(current_user.id, payload.dish_id, payload.quantity)


@app.patch("/api/cart/items/{dish_id}", tags=["cart"])
def update_cart_item(
    dish_id: str,
    payload: CartItemQuantityUpdate,
    current_user: UserPublic = Depends(get_current_user),
) -> dict[str, Any]:
    return commerce.update_cart_item(current_user.id, dish_id, payload.quantity)


@app.delete("/api/cart", tags=["cart"])
def delete_cart(current_user: UserPublic = Depends(get_current_user)) -> dict[str, Any]:
    return commerce.clear_cart(current_user.id)


# ---------------------------------------------------------------------------
# Orders: preview -> place -> track -> cancel
# ---------------------------------------------------------------------------


@app.post("/api/orders/preview", tags=["orders"])
def preview_order_endpoint(
    current_user: UserPublic = Depends(get_current_user),
) -> dict[str, Any]:
    return commerce.preview_order(current_user.id)


@app.post("/api/orders", tags=["orders"])
def place_order_endpoint(
    payload: PlaceOrderRequest,
    current_user: UserPublic = Depends(get_current_user),
) -> dict[str, Any]:
    return commerce.place_order(
        current_user.id,
        payload.confirmation_id,
        confirmed_high_value=payload.confirmed_high_value,
    )


@app.get("/api/orders", tags=["orders"])
def list_orders_endpoint(
    current_user: UserPublic = Depends(get_current_user),
) -> dict[str, Any]:
    orders = commerce.list_orders(current_user.id)
    return {"orders": orders, "count": len(orders)}


@app.get("/api/orders/{order_id}", tags=["orders"])
def track_order_endpoint(
    order_id: str,
    current_user: UserPublic = Depends(get_current_user),
) -> dict[str, Any]:
    return commerce.track_order(current_user.id, order_id)


@app.post("/api/orders/{order_id}/cancel", tags=["orders"])
def cancel_order_endpoint(
    order_id: str,
    current_user: UserPublic = Depends(get_current_user),
) -> dict[str, Any]:
    return commerce.cancel_order(current_user.id, order_id)


# ---------------------------------------------------------------------------
# AI Chat Agent (SSE streaming)
# ---------------------------------------------------------------------------


@app.post("/api/chat", tags=["agent"])
async def chat_endpoint(
    payload: ChatRequest,
    current_user: UserPublic = Depends(get_current_user),
) -> StreamingResponse:
    event_stream = stream_agent_turn(
        current_user,
        payload.message,
        session_id=payload.session_id,
    )
    return StreamingResponse(
        event_stream,
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# Mount official Streamable HTTP MCP server at /mcp (protected by Bearer auth middleware).
app.mount("/mcp", mcp_asgi_app)
