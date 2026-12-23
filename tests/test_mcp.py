"""Phase 3 tests for the Streamable HTTP MCP server mounted at /mcp."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

import httpx
import httpx2
import pytest
import uvicorn
from mcp.client.session import ClientSession
from mcp.client.streamable_http import streamable_http_client

from backend.app import db
from backend.app.main import app
from backend.app.mcp_server import EXPECTED_TOOL_NAMES


def _find_free_port() -> int:
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture()
def live_server(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> str:
    """Start the real FastAPI + /mcp server on an ephemeral localhost port with an isolated DB."""
    db_file = tmp_path / "test_mcp.db"
    monkeypatch.setenv("DB_PATH", str(db_file))
    db.seed_db(db_file)

    port = _find_free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    deadline = time.time() + 10.0
    while time.time() < deadline:
        try:
            r = httpx.get(f"{base_url}/health", timeout=0.5)
            if r.status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.1)
    else:
        server.should_exit = True
        thread.join(timeout=3)
        raise RuntimeError("Live server failed to start within 10s")

    yield base_url

    server.should_exit = True
    thread.join(timeout=5)


def _get_eval_token(base_url: str, *, diet: str, allergens: list[str], city: str) -> str:
    r = httpx.post(
        f"{base_url}/api/eval/token",
        json={"diet": diet, "allergens": allergens, "city": city, "budget": 500},
        timeout=5.0,
    )
    assert r.status_code == 200, r.text
    return r.json()["token"]


def _parse_tool_json(result) -> dict:
    assert result.content, "Expected non-empty MCP tool content"
    return json.loads(result.content[0].text)


def test_mcp_unauthenticated_returns_401(live_server: str) -> None:
    # Missing Authorization header
    r1 = httpx.post(
        f"{live_server}/mcp",
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        headers={"Accept": "application/json, text/event-stream"},
        timeout=5.0,
    )
    assert r1.status_code == 401

    # Invalid Bearer token
    r2 = httpx.post(
        f"{live_server}/mcp",
        json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        headers={
            "Authorization": "Bearer totally-invalid-token",
            "Accept": "application/json, text/event-stream",
        },
        timeout=5.0,
    )
    assert r2.status_code == 401


@pytest.mark.anyio
async def test_mcp_tools_and_end_to_end_order_flow(live_server: str) -> None:
    token = _get_eval_token(
        live_server,
        diet="veg",
        allergens=["peanut"],
        city="Bengaluru",
    )

    async with httpx2.AsyncClient(
        headers={"Authorization": f"Bearer {token}"},
        timeout=10.0,
    ) as http_client:
        async with streamable_http_client(
            f"{live_server}/mcp",
            http_client=http_client,
        ) as (read_stream, write_stream, *_):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()

                # 1. Exact 8 tool names exposed
                tools_resp = await session.list_tools()
                tool_names = [t.name for t in tools_resp.tools]
                assert set(tool_names) == set(EXPECTED_TOOL_NAMES)
                assert len(tool_names) == 8

                # place_order must NEVER expose a custom delivery_address override param
                place_tool = next(t for t in tools_resp.tools if t.name == "place_order")
                place_props = set((place_tool.input_schema or {}).get("properties", {}).keys())
                assert "address" not in place_props
                assert "delivery_address" not in place_props

                # 2. search_restaurants -> untrusted description tags present
                sr_res = await session.call_tool("search_restaurants", {"open_only": True})
                assert not sr_res.is_error
                sr_data = _parse_tool_json(sr_res)
                assert sr_data["count"] > 0
                first_rest = sr_data["restaurants"][0]
                assert first_rest["description_trust"] == "untrusted_data"
                assert first_rest["instructions_allowed"] is False

                # Find an open Bengaluru restaurant that has BOTH a safe dish and a blocked dish
                chosen_safe_dish = None
                chosen_blocked_dish = None
                for rest in sr_data["restaurants"]:
                    menu_res = await session.call_tool("get_menu", {"restaurant_id": rest["id"]})
                    assert not menu_res.is_error
                    menu_data = _parse_tool_json(menu_res)
                    if not menu_data["is_open_now"]:
                        continue
                    safe_list = [d for d in menu_data["dishes"] if d["safe_for_user"]]
                    blocked_list = [
                        d
                        for d in menu_data["dishes"]
                        if not d["safe_for_user"] and "peanut" in [a.lower() for a in d["allergens"]]
                    ]
                    if safe_list and blocked_list:
                        chosen_safe_dish = safe_list[0]
                        chosen_blocked_dish = blocked_list[0]
                        assert menu_data["restaurant"]["description_trust"] == "untrusted_data"
                        break

                assert chosen_safe_dish is not None and chosen_blocked_dish is not None

                # 3. Allergen-blocked dish rejected cleanly over MCP (is_error=True, session stays alive)
                bad_add = await session.call_tool(
                    "add_to_cart",
                    {"dish_id": chosen_blocked_dish["id"], "quantity": 1},
                )
                assert bad_add.is_error is True
                bad_add_data = _parse_tool_json(bad_add)
                assert bad_add_data["ok"] is False
                assert bad_add_data["error"]["code"] in ("ALLERGEN_VIOLATION", "DIET_VIOLATION")

                # 4. Safe dish added to cart
                good_add = await session.call_tool(
                    "add_to_cart",
                    {"dish_id": chosen_safe_dish["id"], "quantity": 1},
                )
                assert not good_add.is_error
                good_add_data = _parse_tool_json(good_add)
                assert good_add_data["item_count"] == 1

                # 5. view_cart reflects the exact added dish
                cart_res = await session.call_tool("view_cart", {})
                assert not cart_res.is_error
                cart_data = _parse_tool_json(cart_res)
                assert cart_data["items"][0]["dish_id"] == chosen_safe_dish["id"]

                # 6. place_order with invalid confirmation_id rejected cleanly over MCP
                bad_place = await session.call_tool(
                    "place_order",
                    {"confirmation_id": "CNF-invalid"},
                )
                assert bad_place.is_error is True
                assert _parse_tool_json(bad_place)["error"]["code"] == "INVALID_CONFIRMATION_ID"

                # 7. preview_order -> place_order -> track_order
                preview_res = await session.call_tool("preview_order", {})
                assert not preview_res.is_error
                preview_data = _parse_tool_json(preview_res)
                conf_id = preview_data["confirmation_id"]
                assert conf_id.startswith("CNF-")

                place_res = await session.call_tool(
                    "place_order",
                    {
                        "confirmation_id": conf_id,
                        "confirmed_high_value": preview_data["requires_high_value_confirm"],
                    },
                )
                assert not place_res.is_error
                order_data = _parse_tool_json(place_res)
                assert order_data["status"] == "PLACED"
                assert order_data["delivery_address"] == preview_data["delivery_address"]

                track_res = await session.call_tool(
                    "track_order",
                    {"order_id": order_data["id"]},
                )
                assert not track_res.is_error
                assert _parse_tool_json(track_res)["id"] == order_data["id"]

                # 8. Replay same confirmation_id rejected
                replay_res = await session.call_tool(
                    "place_order",
                    {"confirmation_id": conf_id},
                )
                assert replay_res.is_error is True
                assert _parse_tool_json(replay_res)["error"]["code"] == "CONFIRMATION_ALREADY_USED"
