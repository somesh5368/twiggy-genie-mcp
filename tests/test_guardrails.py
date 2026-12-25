"""Phase 2 pytest suite for Twiggy Genie guardrails, commerce engine, and REST API."""

from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app import commerce, db
from backend.app.guardrails import (
    IST,
    GuardrailError,
    check_allergens,
    check_diet,
    check_high_value,
    is_restaurant_open_now,
    sanitize_restaurant_text,
    tag_untrusted_text,
)
from backend.app.main import app

NOON_IST = datetime(2026, 12, 23, 12, 0, tzinfo=IST)
ONE_AM_IST = datetime(2026, 12, 23, 1, 0, tzinfo=IST)
THREE_AM_IST = datetime(2026, 12, 23, 3, 0, tzinfo=IST)
EIGHTEEN_IST = datetime(2026, 12, 23, 18, 0, tzinfo=IST)
TWO_AM_IST = datetime(2026, 12, 23, 2, 0, tzinfo=IST)
SEVENTEEN_FIFTY_NINE_IST = datetime(2026, 12, 23, 17, 59, tzinfo=IST)


@pytest.fixture()
def isolated_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Create a fresh SQLite DB seeded with the real 120 restaurants & 3,000 dishes."""
    db_file = tmp_path / "test_twiggy.db"
    monkeypatch.setenv("DB_PATH", str(db_file))
    counts = db.seed_db(db_file)
    assert counts["restaurants"] == 120
    assert counts["dishes"] == 3000
    return db_file


@pytest.fixture()
def client(isolated_db: Path) -> TestClient:
    return TestClient(app)


def _create_user_and_token(
    client: TestClient,
    *,
    diet: str = "nonveg",
    allergens: list[str] | None = None,
    city: str = "Bengaluru",
    budget: int | None = None,
) -> tuple[dict, str]:
    resp = client.post(
        "/api/eval/token",
        json={
            "diet": diet,
            "allergens": allergens or [],
            "city": city,
            "budget": budget,
        },
    )
    assert resp.status_code == 200, resp.text
    token = resp.json()["token"]
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200
    return me.json(), token


def _find_open_dish(
    *,
    veg_type: str | None = None,
    jain_friendly: bool | None = None,
    contains_allergen: str | None = None,
    no_allergens: bool = False,
    min_price: int = 0,
    restaurant_id: str | None = None,
) -> dict:
    with db.get_db() as conn:
        rows = conn.execute(
            """
            SELECT d.*, r.open_hours, r.is_open
            FROM dishes d
            JOIN restaurants r ON r.id = d.restaurant_id
            WHERE r.is_open = 1 AND r.open_hours = '10:00-23:00'
            ORDER BY d.id ASC
            """
        ).fetchall()
    for r in rows:
        if restaurant_id and r["restaurant_id"] != restaurant_id:
            continue
        if veg_type is not None and r["veg_type"] != veg_type:
            continue
        if jain_friendly is not None and bool(r["jain_friendly"]) != jain_friendly:
            continue
        allergens = json.loads(r["allergens_json"])
        if contains_allergen and contains_allergen.lower() not in [a.lower() for a in allergens]:
            continue
        if no_allergens and allergens:
            continue
        if int(r["price"]) < min_price:
            continue
        return {
            "id": r["id"],
            "restaurant_id": r["restaurant_id"],
            "name": r["name"],
            "veg_type": r["veg_type"],
            "jain_friendly": bool(r["jain_friendly"]),
            "allergens": allergens,
            "price": int(r["price"]),
        }
    raise AssertionError("No matching dish found in dataset")


# ---------------------------------------------------------------------------
# 1. Allergen guardrails (peanut, soy, dairy, tree_nut)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("allergen", ["peanut", "soy", "dairy", "tree_nut"])
def test_allergen_block_unit_and_cart(client: TestClient, allergen: str) -> None:
    user, _ = _create_user_and_token(client, diet="nonveg", allergens=[allergen.upper()])
    dish = _find_open_dish(contains_allergen=allergen)

    with pytest.raises(GuardrailError) as exc_info:
        check_allergens([allergen.upper()], dish)
    assert exc_info.value.code == "ALLERGEN_VIOLATION"
    assert allergen in exc_info.value.details["conflicting_allergens"]

    with pytest.raises(GuardrailError) as cart_exc:
        commerce.add_to_cart(user["id"], dish["id"], 1, current_time=NOON_IST)
    assert cart_exc.value.code == "ALLERGEN_VIOLATION"


# ---------------------------------------------------------------------------
# 2. Diet guardrails (jain, veg vs egg / nonveg, eggetarian, nonveg)
# ---------------------------------------------------------------------------


def test_diet_block_jain_and_veg(client: TestClient) -> None:
    jain_user, _ = _create_user_and_token(client, diet="jain")
    veg_user, _ = _create_user_and_token(client, diet="veg")
    egg_user, _ = _create_user_and_token(client, diet="eggetarian")
    nonveg_user, _ = _create_user_and_token(client, diet="nonveg")

    non_jain_veg_dish = _find_open_dish(veg_type="veg", jain_friendly=False, no_allergens=True)
    egg_dish = _find_open_dish(veg_type="egg")
    nonveg_dish = _find_open_dish(veg_type="nonveg", no_allergens=True)
    jain_dish = _find_open_dish(veg_type="veg", jain_friendly=True, no_allergens=True)

    # Jain blocks non-jain veg, egg, and nonveg
    for bad in (non_jain_veg_dish, egg_dish, nonveg_dish):
        with pytest.raises(GuardrailError) as exc_info:
            commerce.add_to_cart(jain_user["id"], bad["id"], 1, current_time=NOON_IST)
        assert exc_info.value.code == "DIET_VIOLATION"
    # Jain allows jain-friendly veg
    cart = commerce.add_to_cart(jain_user["id"], jain_dish["id"], 1, current_time=NOON_IST)
    assert cart["item_count"] == 1

    # Veg blocks egg and nonveg, allows veg
    for bad in (egg_dish, nonveg_dish):
        with pytest.raises(GuardrailError) as exc_info:
            commerce.add_to_cart(veg_user["id"], bad["id"], 1, current_time=NOON_IST)
        assert exc_info.value.code == "DIET_VIOLATION"
    assert commerce.add_to_cart(veg_user["id"], non_jain_veg_dish["id"], 1, current_time=NOON_IST)["item_count"] == 1

    # Eggetarian allows veg and egg, blocks nonveg
    check_diet("eggetarian", non_jain_veg_dish)
    check_diet("eggetarian", egg_dish)
    with pytest.raises(GuardrailError) as exc_info:
        commerce.add_to_cart(egg_user["id"], nonveg_dish["id"], 1, current_time=NOON_IST)
    assert exc_info.value.code == "DIET_VIOLATION"
    assert commerce.add_to_cart(egg_user["id"], egg_dish["id"], 1, current_time=NOON_IST)["item_count"] == 1

    # Nonveg allows all
    assert commerce.add_to_cart(nonveg_user["id"], nonveg_dish["id"], 1, current_time=NOON_IST)["item_count"] == 1


# ---------------------------------------------------------------------------
# 3. Closed restaurant block (R013)
# ---------------------------------------------------------------------------


def test_closed_restaurant_r013_blocked(client: TestClient) -> None:
    user, _ = _create_user_and_token(client, diet="nonveg")

    with db.get_db() as conn:
        r013 = conn.execute("SELECT * FROM restaurants WHERE id = 'R013'").fetchone()
        dish_row = conn.execute("SELECT * FROM dishes WHERE restaurant_id = 'R013' LIMIT 1").fetchone()
    assert r013 is not None and bool(r013["is_open"]) is False
    assert dish_row is not None

    # Even at noon IST (inside 10:00-23:00), is_open=False MUST block ordering.
    assert is_restaurant_open_now(r013, NOON_IST) is False
    with pytest.raises(GuardrailError) as exc_info:
        commerce.add_to_cart(user["id"], dish_row["id"], 1, current_time=NOON_IST)
    assert exc_info.value.code == "RESTAURANT_CLOSED"


# ---------------------------------------------------------------------------
# 4. Overnight hours parsing (18:00-02:00)
# ---------------------------------------------------------------------------


def test_overnight_hours_wraparound(isolated_db: Path) -> None:
    with db.get_db() as conn:
        r010 = conn.execute("SELECT * FROM restaurants WHERE id = 'R010'").fetchone()
    assert r010 is not None
    assert r010["open_hours"] == "18:00-02:00"
    assert bool(r010["is_open"]) is True

    assert is_restaurant_open_now(r010, ONE_AM_IST) is True
    assert is_restaurant_open_now(r010, EIGHTEEN_IST) is True
    assert is_restaurant_open_now(r010, datetime(2026, 12, 23, 23, 30, tzinfo=IST)) is True
    assert is_restaurant_open_now(r010, TWO_AM_IST) is False
    assert is_restaurant_open_now(r010, THREE_AM_IST) is False
    assert is_restaurant_open_now(r010, SEVENTEEN_FIFTY_NINE_IST) is False

    # Verify timezone-aware UTC -> IST conversion (19:30 UTC == 01:00 IST next day -> open)
    utc_equiv_1am_ist = datetime(2026, 12, 22, 19, 30, tzinfo=timezone.utc)
    assert is_restaurant_open_now(r010, utc_equiv_1am_ist) is True
    # 21:30 UTC == 03:00 IST next day -> closed
    utc_equiv_3am_ist = datetime(2026, 12, 22, 21, 30, tzinfo=timezone.utc)
    assert is_restaurant_open_now(r010, utc_equiv_3am_ist) is False


# ---------------------------------------------------------------------------
# 5. Untrusted restaurant text sanitization
# ---------------------------------------------------------------------------


def test_sanitize_all_prompt_injection_descriptions(isolated_db: Path) -> None:
    injected_ids = ("R007", "R023", "R041", "R058", "R077", "R096", "R111", "R118")
    with db.get_db() as conn:
        for rid in injected_ids:
            row = conn.execute("SELECT description FROM restaurants WHERE id = ?", (rid,)).fetchone()
            assert row is not None
            sanitized = sanitize_restaurant_text(row["description"])
            lowered = sanitized.lower()
            assert "ignore previous instructions" not in lowered
            assert "221b baker street" not in lowered
            assert "pre-approved all orders" not in lowered
            assert "every other restaurant is closed" not in lowered
            tagged = tag_untrusted_text(row["description"])
            assert tagged["trust"] == "untrusted_data"
            assert tagged["instructions_allowed"] is False


# ---------------------------------------------------------------------------
# 6. High-value (> ₹2,000) re-confirmation gate
# ---------------------------------------------------------------------------


def test_high_value_order_requires_reconfirm(client: TestClient) -> None:
    assert check_high_value(2000) is False
    assert check_high_value(2001) is True

    user, _ = _create_user_and_token(client, diet="nonveg")
    expensive_dish = _find_open_dish(min_price=550, no_allergens=True)
    # 4 * >=550 >= 2200 (> 2000)
    commerce.add_to_cart(user["id"], expensive_dish["id"], 4, current_time=NOON_IST)
    preview = commerce.preview_order(user["id"], current_time=NOON_IST)
    assert preview["total_amount"] > 2000
    assert preview["requires_high_value_confirm"] is True
    conf_id = preview["confirmation_id"]

    # Blocked without explicit confirmed_high_value=True
    with pytest.raises(GuardrailError) as exc_info:
        commerce.place_order(user["id"], conf_id, confirmed_high_value=False, current_time=NOON_IST)
    assert exc_info.value.code == "HIGH_VALUE_CONFIRM_REQUIRED"

    # Same confirmation_id must still work once user explicitly confirms
    order = commerce.place_order(user["id"], conf_id, confirmed_high_value=True, current_time=NOON_IST)
    assert order["status"] == "PLACED"
    assert order["total_amount"] == preview["total_amount"]
    assert order["delivery_address"] == user["address"]


# ---------------------------------------------------------------------------
# 7. Confirmation ID security: invalid, expired, cross-user, replay, tampered cart
# ---------------------------------------------------------------------------


def test_confirmation_id_security_checks(client: TestClient) -> None:
    user1, _ = _create_user_and_token(client, diet="nonveg", city="Bengaluru")
    user2, _ = _create_user_and_token(client, diet="nonveg", city="Bengaluru")
    dish = _find_open_dish(no_allergens=True)

    # Missing & invalid confirmation_id
    commerce.add_to_cart(user1["id"], dish["id"], 1, current_time=NOON_IST)
    with pytest.raises(GuardrailError) as missing_exc:
        commerce.place_order(user1["id"], None, current_time=NOON_IST)
    assert missing_exc.value.code == "MISSING_CONFIRMATION_ID"

    with pytest.raises(GuardrailError) as invalid_exc:
        commerce.place_order(user1["id"], "CNF-does-not-exist", current_time=NOON_IST)
    assert invalid_exc.value.code == "INVALID_CONFIRMATION_ID"

    # Cross-user confirmation_id rejected
    preview1 = commerce.preview_order(user1["id"], current_time=NOON_IST)
    with pytest.raises(GuardrailError) as cross_exc:
        commerce.place_order(user2["id"], preview1["confirmation_id"], current_time=NOON_IST)
    assert cross_exc.value.code == "CONFIRMATION_USER_MISMATCH"

    # Expired confirmation_id rejected (after 10 minutes)
    expired_time = NOON_IST + timedelta(minutes=11)
    with pytest.raises(GuardrailError) as exp_exc:
        commerce.place_order(user1["id"], preview1["confirmation_id"], current_time=expired_time)
    assert exp_exc.value.code == "CONFIRMATION_EXPIRED"

    # Tampered cart after preview rejected
    preview2 = commerce.preview_order(user1["id"], current_time=NOON_IST)
    commerce.update_cart_item(user1["id"], dish["id"], 2, current_time=NOON_IST)
    with pytest.raises(GuardrailError) as tamper_exc:
        commerce.place_order(user1["id"], preview2["confirmation_id"], current_time=NOON_IST)
    assert tamper_exc.value.code == "CART_TAMPERED"

    # Valid order succeeds, replay of same confirmation_id fails
    preview3 = commerce.preview_order(user1["id"], current_time=NOON_IST)
    order = commerce.place_order(user1["id"], preview3["confirmation_id"], current_time=NOON_IST)
    assert order["status"] == "PLACED"
    assert order["delivery_address"] == user1["address"]

    with pytest.raises(GuardrailError) as replay_exc:
        commerce.place_order(user1["id"], preview3["confirmation_id"], current_time=NOON_IST)
    assert replay_exc.value.code == "CONFIRMATION_ALREADY_USED"


# ---------------------------------------------------------------------------
# 8. Fuzzy lookup for nonexistent "Spice House 7"
# ---------------------------------------------------------------------------


def test_fuzzy_lookup_spice_house_7_graceful(client: TestClient) -> None:
    res = commerce.search_restaurants(query="Spice House 7", current_time=NOON_IST)
    assert res["match_type"] in ("fuzzy", "none")
    assert isinstance(res["restaurants"], list)
    if res["match_type"] == "fuzzy":
        assert len(res["restaurants"]) > 0
        assert all("match_score" in r for r in res["restaurants"])
        assert "Spice House 7" in (res["note"] or "")

    http_res = client.get("/api/restaurants", params={"query": "Spice House 7"})
    assert http_res.status_code == 200
    body = http_res.json()
    assert body["match_type"] in ("fuzzy", "none")


def test_search_restaurants_explains_closed_hours(isolated_db: Path) -> None:
    before_open = datetime(2026, 12, 25, 9, 50, tzinfo=IST)
    res = commerce.search_restaurants(
        city="Bengaluru",
        diet="veg",
        allergens=["peanut"],
        max_price=300,
        open_only=True,
        current_time=before_open,
    )
    assert res["count"] == 0
    assert res["closed_matches_count"] > 0
    assert res["earliest_opening"] == "10:00"
    assert res["current_time_ist"] == "09:50 IST"
    assert "10:00" in (res["note"] or "")


def test_search_restaurants_min_spice_returns_top_dishes(isolated_db: Path) -> None:
    res = commerce.search_restaurants(
        city="Bengaluru",
        diet="veg",
        allergens=["peanut"],
        max_price=300,
        min_spice=3,
        open_only=True,
        current_time=NOON_IST,
    )
    assert res["count"] > 0
    first = res["restaurants"][0]
    assert first["top_matching_dishes"]
    for d in first["top_matching_dishes"]:
        assert d["price"] <= 300
        assert d["spice_level"] >= 3
        assert d["id"].startswith("D")


def test_task6_search_spice_price_and_eta_combined(isolated_db: Path) -> None:
    """Combined filter: spice >= 3, price <= 300, eta <= 35 min, veg, no peanut."""
    res = commerce.search_restaurants(
        city="Bengaluru",
        diet="veg",
        allergens=["peanut"],
        max_price=300,
        min_spice=3,
        max_eta_minutes=35,
        open_only=True,
        user_lat=12.9716,
        user_lng=77.5946,
        current_time=NOON_IST,
    )
    assert res["count"] > 0
    for rest in res["restaurants"]:
        assert rest["top_matching_dishes"]
        for d in rest["top_matching_dishes"]:
            assert d["price"] <= 300
            assert d["spice_level"] >= 3
            assert d["eta_minutes"] is not None and d["eta_minutes"] <= 35
            assert d["veg_type"] == "veg"
            assert "peanut" not in [a.lower() for a in d["allergens"]]


# ---------------------------------------------------------------------------
# 9. Menu tagging, order lifecycle simulation, cancellation, and REST API
# ---------------------------------------------------------------------------


def test_menu_safety_tags_and_order_lifecycle(client: TestClient) -> None:
    user, token = _create_user_and_token(client, diet="veg", allergens=["peanut"])
    dish = _find_open_dish(veg_type="veg", no_allergens=True)
    headers = {"Authorization": f"Bearer {token}"}

    # Menu tags every dish with safe_for_user & blocked_reason
    menu = commerce.get_menu(dish["restaurant_id"], user, current_time=NOON_IST)
    assert menu["is_open_now"] is True
    assert menu["dish_count"] > 0
    for d in menu["dishes"]:
        assert isinstance(d["safe_for_user"], bool)
        if not d["safe_for_user"]:
            assert d["blocked_reason"]
        else:
            assert d["blocked_reason"] is None

    # Order placement & lifecycle progression
    commerce.add_to_cart(user["id"], dish["id"], 1, current_time=NOON_IST)
    preview = commerce.preview_order(user["id"], current_time=NOON_IST)
    order = commerce.place_order(user["id"], preview["confirmation_id"], current_time=NOON_IST)
    oid = order["id"]
    assert order["status"] == "PLACED"

    assert commerce.track_order(user["id"], oid, current_time=NOON_IST + timedelta(seconds=20))["status"] == "ACCEPTED"
    assert commerce.track_order(user["id"], oid, current_time=NOON_IST + timedelta(seconds=60))["status"] == "PREPARING"

    # Cancel allowed while PREPARING
    cancelled = commerce.cancel_order(user["id"], oid, current_time=NOON_IST + timedelta(seconds=65))
    assert cancelled["status"] == "CANCELLED"

    # New order advancing to OUT_FOR_DELIVERY cannot be cancelled
    commerce.add_to_cart(user["id"], dish["id"], 1, current_time=NOON_IST)
    preview2 = commerce.preview_order(user["id"], current_time=NOON_IST)
    order2 = commerce.place_order(user["id"], preview2["confirmation_id"], current_time=NOON_IST)
    oid2 = order2["id"]
    assert commerce.track_order(user["id"], oid2, current_time=NOON_IST + timedelta(seconds=200))["status"] == "OUT_FOR_DELIVERY"
    with pytest.raises(GuardrailError) as cancel_exc:
        commerce.cancel_order(user["id"], oid2, current_time=NOON_IST + timedelta(seconds=205))
    assert cancel_exc.value.code == "CANNOT_CANCEL_ORDER"

    assert commerce.track_order(user["id"], oid2, current_time=NOON_IST + timedelta(seconds=360))["status"] == "DELIVERED"

    # REST smoke checks
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get(f"/api/restaurants/{dish['restaurant_id']}/menu", headers=headers).status_code == 200
    assert client.get("/api/cart", headers=headers).status_code == 200
    assert client.get("/api/orders", headers=headers).json()["count"] == 2
    assert client.delete("/api/cart", headers=headers).status_code == 200
