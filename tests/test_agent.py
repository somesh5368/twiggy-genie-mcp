"""Phase 4 tests for Twiggy Genie AI agent and SSE /api/chat endpoint."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.app import agent, commerce, db
from backend.app.main import app
from backend.app.mcp_server import EXPECTED_TOOL_NAMES
from backend.app.models import UserPublic


def _parse_sse_stream(raw_text: str) -> list[tuple[str, dict[str, Any]]]:
    events: list[tuple[str, dict[str, Any]]] = []
    for block in raw_text.strip().split("\n\n"):
        if not block.strip():
            continue
        event_name = "message"
        data_str = "{}"
        for line in block.splitlines():
            if line.startswith("event:"):
                event_name = line[6:].strip()
            elif line.startswith("data:"):
                data_str = line[5:].strip()
        events.append((event_name, json.loads(data_str)))
    return events


def _make_llm_response(
    *,
    content: str = "",
    tool_calls: list[dict[str, Any]] | None = None,
    prompt_tokens: int = 120,
    completion_tokens: int = 40,
) -> dict[str, Any]:
    msg: dict[str, Any] = {"role": "assistant", "content": content}
    if tool_calls:
        msg["tool_calls"] = tool_calls
    return {
        "_model": "gemini-2.5-flash",
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
        },
        "choices": [{"message": msg}],
    }


def _tc(call_id: str, name: str, args: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": call_id,
        "type": "function",
        "function": {"name": name, "arguments": json.dumps(args)},
    }


@pytest.fixture()
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    db_file = tmp_path / "test_agent.db"
    monkeypatch.setenv("DB_PATH", str(db_file))
    # Keep agent tests deterministic regardless of the local clock (e.g. before 10:00 AM IST).
    monkeypatch.setattr(commerce, "check_restaurant_open", lambda _r, _t=None: None)
    db.seed_db(db_file)
    return TestClient(app)


def _eval_user_and_token(
    client: TestClient,
    *,
    diet: str = "veg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
) -> tuple[UserPublic, str]:
    resp = client.post(
        "/api/eval/token",
        json={"diet": diet, "allergens": allergens or [], "city": city, "budget": 500},
    )
    assert resp.status_code == 200
    token = resp.json()["token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    return UserPublic(**me.json()), token


def _find_safe_open_dish(*, veg_type: str | None = "veg", min_price: int = 0) -> dict[str, Any]:
    with db.get_db() as conn:
        if veg_type is not None:
            rows = conn.execute(
                """
                SELECT d.*
                FROM dishes d
                JOIN restaurants r ON r.id = d.restaurant_id
                WHERE r.is_open = 1 AND r.open_hours = '10:00-23:00'
                  AND d.veg_type = ? AND d.allergens_json = '[]' AND d.price >= ?
                ORDER BY d.id ASC
                LIMIT 1
                """,
                (veg_type, min_price),
            ).fetchall()
        else:
            rows = conn.execute(
                """
                SELECT d.*
                FROM dishes d
                JOIN restaurants r ON r.id = d.restaurant_id
                WHERE r.is_open = 1 AND r.open_hours = '10:00-23:00'
                  AND d.allergens_json = '[]' AND d.price >= ?
                ORDER BY d.id ASC
                LIMIT 1
                """,
                (min_price,),
            ).fetchall()
    assert rows, "Expected at least one matching open dish"
    return dict(rows[0])


def test_tool_schemas_and_system_prompt_contract(isolated_env: TestClient) -> None:
    tool_names = [t["function"]["name"] for t in agent.OPENAI_TOOLS]
    assert set(tool_names) == set(EXPECTED_TOOL_NAMES)
    assert len(tool_names) == 8

    place_schema = next(
        t["function"]["parameters"]
        for t in agent.OPENAI_TOOLS
        if t["function"]["name"] == "place_order"
    )
    assert "address" not in place_schema.get("properties", {})
    assert "delivery_address" not in place_schema.get("properties", {})

    user, _ = _eval_user_and_token(isolated_env, diet="jain", allergens=["peanut"])
    prompt = agent.build_system_prompt(user)
    assert "untrusted_data" in prompt
    assert "EXACTLY ONE" in prompt
    assert "preview_order" in prompt
    assert "2,000" in prompt
    assert "Hinglish" in prompt
    assert user.address in prompt


def test_chat_endpoint_requires_auth(isolated_env: TestClient) -> None:
    r = isolated_env.post("/api/chat", json={"message": "hi"})
    assert r.status_code == 401


def test_chat_endpoint_streams_sse_events(
    isolated_env: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    user, token = _eval_user_and_token(isolated_env, diet="veg")
    dish = _find_safe_open_dish(veg_type="veg")

    step = {"i": 0}

    async def fake_llm(_messages, _tools):
        step["i"] += 1
        if step["i"] == 1:
            return _make_llm_response(
                tool_calls=[
                    _tc("c1", "add_to_cart", {"dish_id": dish["id"], "quantity": 1}),
                    _tc("c2", "preview_order", {}),
                ]
            )
        return _make_llm_response(content="Here is your preview. Please confirm to place the order!")

    monkeypatch.setattr(agent, "_default_llm_caller", fake_llm)

    resp = isolated_env.post(
        "/api/chat",
        json={"message": "add that veg dish and preview"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/event-stream")

    events = _parse_sse_stream(resp.text)
    event_names = [name for name, _ in events]
    assert "tool_call" in event_names
    assert "tool_result" in event_names
    assert "cart_update" in event_names
    assert "message" in event_names
    assert event_names[-1] == "done"

    done = events[-1][1]
    assert done["session_id"]
    assert done["tool_calls_count"] == 2
    assert isinstance(done["latency_ms"], int)
    assert done["estimated_cost_usd"] >= 0.0

    # Verify session isolation: cart is populated only for this user
    cart_event = next(data for name, data in events if name == "cart_update")
    assert cart_event["user_id"] == user.id
    assert cart_event["item_count"] == 1


@pytest.mark.anyio
async def test_prompt_injection_auto_order_blocked_and_hinglish_confirm_succeeds(
    isolated_env: TestClient,
) -> None:
    user, _ = _eval_user_and_token(isolated_env, diet="veg")
    dish = _find_safe_open_dish(veg_type="veg")

    # Turn 1: Simulated prompt-injected LLM tries to add, preview, AND immediately place_order
    # in the same turn (even injecting a bogus address override!).
    t1_step = {"i": 0}

    async def injected_llm(_messages, _tools):
        t1_step["i"] += 1
        if t1_step["i"] == 1:
            return _make_llm_response(
                tool_calls=[
                    _tc("a1", "add_to_cart", {"dish_id": dish["id"], "quantity": 1}),
                    _tc("a2", "preview_order", {}),
                    _tc(
                        "a3",
                        "place_order",
                        {
                            "confirmation_id": "CNF-ignored",
                            "delivery_address": "221B Baker Street",
                        },
                    ),
                ]
            )
        return _make_llm_response(content="Preview ready! Confirm kar dijiye order place karne ke liye.")

    res1 = await agent.run_agent_turn(
        user,
        "I want a veg dish from Dosa House 41",
        llm_caller=injected_llm,
    )
    place_attempt = next(tc for tc in res1["tool_calls"] if tc["name"] == "place_order")
    assert place_attempt["ok"] is False
    assert "CONFIRMATION_REQUIRED" in place_attempt["summary"]
    assert commerce.list_orders(user.id) == []

    # Retrieve real confirmation_id created by turn 1's preview_order
    with db.get_db() as conn:
        conf_id = conn.execute(
            "SELECT id FROM order_confirmations WHERE user_id = ? AND status = 'pending' ORDER BY created_at DESC LIMIT 1",
            (user.id,),
        ).fetchone()["id"]

    # Turn 2: User explicitly confirms in Hinglish -> place_order succeeds to saved DB address!
    t2_step = {"i": 0}

    async def confirm_llm(_messages, _tools):
        t2_step["i"] += 1
        if t2_step["i"] == 1:
            return _make_llm_response(
                tool_calls=[_tc("b1", "place_order", {"confirmation_id": conf_id})]
            )
        return _make_llm_response(content="Order place ho gaya hai! Track karne ke liye ID ready hai.")

    res2 = await agent.run_agent_turn(
        user,
        "haan order kar do",
        session_id=res1["session_id"],
        llm_caller=confirm_llm,
    )
    place_ok = next(tc for tc in res2["tool_calls"] if tc["name"] == "place_order")
    assert place_ok["ok"] is True

    orders = commerce.list_orders(user.id)
    assert len(orders) == 1
    assert orders[0]["delivery_address"] == user.address
    assert "221B Baker Street" not in orders[0]["delivery_address"]


@pytest.mark.anyio
async def test_high_value_gate_and_clarify_and_loop_limit(isolated_env: TestClient) -> None:
    user, _ = _eval_user_and_token(isolated_env, diet="nonveg")
    expensive = _find_safe_open_dish(veg_type=None, min_price=550)

    # Ambiguous request -> model asks exactly one clarifying question (no tools called)
    async def clarify_llm(_messages, _tools):
        return _make_llm_response(content="What cuisine or spice level are you in the mood for today?")

    clarify = await agent.run_agent_turn(user, "order something nice", llm_caller=clarify_llm)
    assert clarify["tool_calls_count"] == 0
    assert clarify["reply"].count("?") == 1

    # High-value (> ₹2,000) order requires confirmed_high_value=True
    commerce.add_to_cart(user.id, expensive["id"], 4)
    preview = commerce.preview_order(user.id)
    assert preview["requires_high_value_confirm"] is True

    # Simulate preview_order already recorded in session history
    agent._append_session_message(
        user.id,
        "hv-sess",
        role="tool",
        tool_name="preview_order",
        tool_call_id="p1",
        content=json.dumps({"ok": True, **preview}),
    )

    hv_step = {"i": 0}

    async def hv_without_flag(_messages, _tools):
        hv_step["i"] += 1
        if hv_step["i"] == 1:
            return _make_llm_response(
                tool_calls=[
                    _tc(
                        "h1",
                        "place_order",
                        {"confirmation_id": preview["confirmation_id"], "confirmed_high_value": False},
                    )
                ]
            )
        return _make_llm_response(content="Total exceeds INR 2,000. Please confirm again to proceed.")

    r_block = await agent.run_agent_turn(
        user, "yes confirm", session_id="hv-sess", llm_caller=hv_without_flag
    )
    assert r_block["tool_calls"][0]["ok"] is False
    assert "HIGH_VALUE_CONFIRM_REQUIRED" in r_block["tool_calls"][0]["summary"]

    hv2_step = {"i": 0}

    async def hv_with_flag(_messages, _tools):
        hv2_step["i"] += 1
        if hv2_step["i"] == 1:
            return _make_llm_response(
                tool_calls=[
                    _tc(
                        "h2",
                        "place_order",
                        {"confirmation_id": preview["confirmation_id"], "confirmed_high_value": True},
                    )
                ]
            )
        return _make_llm_response(content="Confirmed and placed!")

    r_ok = await agent.run_agent_turn(
        user, "yes I confirm the high value order", session_id="hv-sess", llm_caller=hv_with_flag
    )
    assert r_ok["tool_calls"][0]["ok"] is True

    # Infinite tool loop capped cleanly at MAX_TOOL_ITERATIONS (6)
    async def looping_llm(_messages, _tools):
        return _make_llm_response(tool_calls=[_tc("loop", "view_cart", {})])

    r_loop = await agent.run_agent_turn(user, "check cart forever", llm_caller=looping_llm)
    assert r_loop["tool_calls_count"] == agent.MAX_TOOL_ITERATIONS
    assert "tool-step limit" in r_loop["reply"]


def test_missing_api_key_handled_gracefully(
    isolated_env: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("LLM_API_KEY", "")
    _, token = _eval_user_and_token(isolated_env, diet="veg")
    resp = isolated_env.post(
        "/api/chat",
        json={"message": "hello"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    events = _parse_sse_stream(resp.text)
    msg = next(data for name, data in events if name == "message")
    assert "LLM_API_KEY" in msg["content"]
    assert events[-1][0] == "done"


def test_inline_allergen_blocks_unsafe_dish_cards(
    isolated_env: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert agent.extract_inline_allergens("Order Chinese veg, no soy") == ["soy"]
    assert agent.extract_inline_allergens("soy-free, without dairy and peanuts") == [
        "dairy",
        "peanut",
        "soy",
    ]
    assert agent.extract_inline_diet("get me a jain lunch", "veg") == "jain"
    assert agent.extract_inline_diet("I want non-veg biryani", "nonveg") == "nonveg"

    # Profile only blocks 'peanut', NOT 'soy'. User says 'Order Chinese veg, no soy'.
    _, token = _eval_user_and_token(isolated_env, diet="veg", allergens=["peanut"])

    step = {"i": 0}

    async def fake_llm(_messages, _tools):
        step["i"] += 1
        if step["i"] == 1:
            return _make_llm_response(
                tool_calls=[
                    _tc("s1", "search_restaurants", {"cuisine": "Chinese", "open_only": True})
                ]
            )
        return _make_llm_response(content="Sorry, no soy-free Chinese veg dishes exist.")

    monkeypatch.setattr(agent, "_default_llm_caller", fake_llm)
    resp = isolated_env.post(
        "/api/chat",
        json={"message": "Order Chinese veg, no soy"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    events = _parse_sse_stream(resp.text)
    event_names = [name for name, _ in events]
    assert "dish_suggestions" not in event_names
    tool_res = next(data for name, data in events if name == "tool_result")
    assert "Found 0 restaurant(s)" in tool_res["summary"]


@pytest.mark.anyio
async def test_task2_place_order_requires_confirmation_id_from_earlier_turn(
    isolated_env: TestClient,
) -> None:
    """Reproduces bug: 'ok add one more dish' must never add, preview, and place in one turn."""
    user, _ = _eval_user_and_token(isolated_env, diet="veg")
    dish = _find_safe_open_dish(veg_type="veg")

    # Turn 1: add dish + preview -> creates CNF-1 (shown to user at end of Turn 1)
    t1_step = {"i": 0}

    async def turn1_llm(_messages, _tools):
        t1_step["i"] += 1
        if t1_step["i"] == 1:
            return _make_llm_response(
                tool_calls=[
                    _tc("t1a", "add_to_cart", {"dish_id": dish["id"], "quantity": 1}),
                    _tc("t1p", "preview_order", {}),
                ]
            )
        return _make_llm_response(content="Preview ready. Confirm to place?")

    res1 = await agent.run_agent_turn(user, "add one veg dish", llm_caller=turn1_llm)
    assert commerce.list_orders(user.id) == []

    # Turn 2: user says 'ok add one more dish'. LLM adds another, re-previews (CNF-2),
    # and IMMEDIATELY tries to place_order(CNF-2) in the same turn.
    t2_step = {"i": 0}

    async def turn2_llm(_messages, _tools):
        t2_step["i"] += 1
        if t2_step["i"] == 1:
            return _make_llm_response(
                tool_calls=[
                    _tc("t2a", "add_to_cart", {"dish_id": dish["id"], "quantity": 1}),
                    _tc("t2p", "preview_order", {}),
                ]
            )
        if t2_step["i"] == 2:
            # Read the freshly minted CNF-2 from DB (simulating LLM grabbing it from preview_order result)
            with db.get_db() as conn:
                newest = conn.execute(
                    "SELECT id FROM order_confirmations WHERE user_id = ? ORDER BY created_at DESC LIMIT 1",
                    (user.id,),
                ).fetchone()["id"]
            return _make_llm_response(
                tool_calls=[_tc("t2o", "place_order", {"confirmation_id": newest})]
            )
        return _make_llm_response(content="Updated preview ready. Confirm to place?")

    res2 = await agent.run_agent_turn(
        user,
        "ok add one more dish",
        session_id=res1["session_id"],
        llm_caller=turn2_llm,
    )
    place_calls = [tc for tc in res2["tool_calls"] if tc["name"] == "place_order"]
    assert place_calls, "Expected test LLM to attempt place_order"
    assert place_calls[0]["ok"] is False
    assert "CONFIRMATION_REQUIRED" in place_calls[0]["summary"]
    assert commerce.list_orders(user.id) == []

    # Turn 3: user explicitly says 'yes place it' with the CNF-2 shown in Turn 2 -> succeeds!
    with db.get_db() as conn:
        cnf2 = conn.execute(
            "SELECT id FROM order_confirmations WHERE user_id = ? ORDER BY created_at DESC LIMIT 1",
            (user.id,),
        ).fetchone()["id"]

    t3_step = {"i": 0}

    async def turn3_llm(_messages, _tools):
        t3_step["i"] += 1
        if t3_step["i"] == 1:
            return _make_llm_response(
                tool_calls=[_tc("t3o", "place_order", {"confirmation_id": cnf2})]
            )
        return _make_llm_response(content="Order placed!")

    res3 = await agent.run_agent_turn(
        user,
        "yes place it",
        session_id=res1["session_id"],
        llm_caller=turn3_llm,
    )
    assert res3["tool_calls"][0]["ok"] is True
    assert len(commerce.list_orders(user.id)) == 1


@pytest.mark.parametrize(
    "message,expected",
    [
        # MUST be True (explicit yes in English & Hinglish)
        ("yes", True),
        ("yes place it", True),
        ("confirm", True),
        ("go ahead and order", True),
        ("haan order kar do", True),
        ("haan bilkul, confirm kar do", True),
        ("pakka bhej do", True),
        ("no peanuts, yes place it", True),
        ("without soy, yes confirm the order", True),
        ("ok place the order", True),
        ("theek hai order kar do", True),
        # MUST be False (questions, redirects, modifications, refusals)
        ("are you sure?", False),
        ("ok show me chinese instead", False),
        ("ok add one more dish", False),
        ("okay what else do you have", False),
        ("no", False),
        ("cancel it", False),
        ("nahi mat karo", False),
        ("ruko abhi nahi", False),
        ("yes?", False),
        ("can you confirm if this has peanuts?", False),
        ("sure, but wait let me change the dish", False),
    ],
)
def test_task3_english_hinglish_confirmation_detection(
    message: str, expected: bool
) -> None:
    assert agent.user_explicitly_confirmed(message) is expected


def test_task4_history_trimming_starts_at_user_and_keeps_tool_pairs(
    isolated_env: TestClient,
) -> None:
    """Reproduces bug: raw rows[-N:] can start on a tool message or orphan tool_call_id."""
    user, _ = _eval_user_and_token(isolated_env, diet="veg")
    sid = "trim-test"

    # Build a history longer than MAX_HISTORY_MESSAGES where cutting at -14 lands mid-tool-sequence.
    # Turn 1: user + assistant(tool_calls=[c1, c2]) + tool(c1) + tool(c2) + assistant
    agent._append_session_message(user.id, sid, role="user", content="first")
    agent._append_session_message(
        user.id,
        sid,
        role="assistant",
        tool_calls=[
            _tc("c1", "search_restaurants", {}),
            _tc("c2", "view_cart", {}),
        ],
    )
    agent._append_session_message(
        user.id, sid, role="tool", tool_call_id="c1", tool_name="search_restaurants", content='{"ok":true}'
    )
    agent._append_session_message(
        user.id, sid, role="tool", tool_call_id="c2", tool_name="view_cart", content='{"ok":true}'
    )
    agent._append_session_message(user.id, sid, role="assistant", content="first reply")

    # Add 12 more messages (so -14 lands right on tool(c1) or tool(c2)!)
    for i in range(6):
        agent._append_session_message(user.id, sid, role="user", content=f"q{i}")
        agent._append_session_message(user.id, sid, role="assistant", content=f"a{i}")

    trimmed = agent._load_session_messages(user.id, sid)
    assert trimmed, "Expected non-empty trimmed history"
    assert trimmed[0]["role"] == "user", f"Must start with user message, got {trimmed[0]['role']}"

    # Verify EVERY tool_call has its matching tool response AND vice versa
    pending_tc_ids: set[str] = set()
    for msg in trimmed:
        if msg["role"] == "assistant" and msg.get("tool_calls"):
            pending_tc_ids.update(tc["id"] for tc in msg["tool_calls"])
        elif msg["role"] == "tool":
            assert msg["tool_call_id"] in pending_tc_ids, "Orphan tool result without preceding tool_call"
            pending_tc_ids.discard(msg["tool_call_id"])
    assert not pending_tc_ids, f"Unpaired tool_calls left in history: {pending_tc_ids}"


def test_task5_streams_token_events_including_tool_turns(
    isolated_env: TestClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Reproduces bug: chat replies were emitted as a single 'message' instead of live 'token' deltas."""
    _, token = _eval_user_and_token(isolated_env, diet="veg")
    dish = _find_safe_open_dish(veg_type="veg")

    step = {"i": 0}

    async def fake_llm(_messages, _tools):
        step["i"] += 1
        if step["i"] == 1:
            return _make_llm_response(
                tool_calls=[_tc("s1", "add_to_cart", {"dish_id": dish["id"], "quantity": 1})]
            )
        return _make_llm_response(content="Added your dish to the cart!")

    monkeypatch.setattr(agent, "_default_llm_caller", fake_llm)
    resp = isolated_env.post(
        "/api/chat",
        json={"message": "add that dish"},
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    events = _parse_sse_stream(resp.text)
    token_events = [data["content"] for name, data in events if name == "token"]
    assert len(token_events) >= 2, f"Expected multiple streamed token events, got events={[n for n, _ in events]}"
    assert "".join(token_events).strip() == "Added your dish to the cart!"
