"""Twiggy Commerce Engine: discovery, ETA, cart, two-step confirmation, and orders.

Speed / ETA assumption:
- Straight-line distance is computed with the Haversine formula (Earth radius
  6,371.0 km).
- Average urban road delivery speed in Indian metro traffic is assumed to be
  ``AVG_DELIVERY_SPEED_KMH = 20.0`` km/h (3 min/km) plus a fixed
  ``DISPATCH_BUFFER_MINUTES = 5`` minutes for rider assignment/pickup.
- Total travel time is ``max(5, ceil(distance_km / 20.0 * 60) + 5)`` minutes.
- Dish/cart ETA is ``max_prep_minutes + travel_minutes`` (parallel kitchen prep).

All dishes are keyed strictly by exact ``dish_id`` (``D0001``–``D3000``), never by name.
Delivery address/coordinates are ALWAYS read from the user's saved DB profile.
"""

from __future__ import annotations

import difflib
import hashlib
import json
import math
import secrets
import sqlite3
import uuid
from collections.abc import Iterable
from datetime import datetime, timedelta, timezone
from typing import Any

from .db import get_db
from .guardrails import (
    IST,
    GuardrailError,
    check_allergens,
    check_diet,
    check_high_value,
    check_restaurant_open,
    is_restaurant_open_now,
    sanitize_restaurant_text,
)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

EARTH_RADIUS_KM = 6371.0
AVG_DELIVERY_SPEED_KMH = 20.0
DISPATCH_BUFFER_MINUTES = 5
MIN_TRAVEL_MINUTES = 5

# Promotional zero delivery fee keeps totals transparent and strictly equal to
# sum(unit_price * quantity) in the hackathon sandbox.
DELIVERY_FEE_INR = 0

CONFIRMATION_TTL_MINUTES = 10
MAX_ITEM_QUANTITY = 50
FUZZY_MATCH_THRESHOLD = 0.55

ORDER_LIFECYCLE = (
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
)
CANCELLABLE_STATUSES = frozenset({"PLACED", "ACCEPTED", "PREPARING"})

# Elapsed seconds thresholds from placement time for the order lifecycle simulator.
LIFECYCLE_THRESHOLDS_SECONDS: tuple[tuple[int, str], ...] = (
    (300, "DELIVERED"),
    (180, "OUT_FOR_DELIVERY"),
    (45, "PREPARING"),
    (15, "ACCEPTED"),
    (0, "PLACED"),
)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_utc(dt: datetime | None) -> datetime:
    if dt is None:
        return _utcnow()
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _iso(dt: datetime) -> str:
    return _ensure_utc(dt).isoformat()


# ---------------------------------------------------------------------------
# Distance & ETA
# ---------------------------------------------------------------------------


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in kilometers between two WGS84 coordinates."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)

    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return round(EARTH_RADIUS_KM * c, 2)


def estimate_travel_minutes(distance_km: float) -> int:
    """Convert distance (km) to delivery travel minutes using 20 km/h urban speed + 5 min buffer."""
    ride_minutes = math.ceil((distance_km / AVG_DELIVERY_SPEED_KMH) * 60.0)
    return max(MIN_TRAVEL_MINUTES, ride_minutes + DISPATCH_BUFFER_MINUTES)


def estimate_eta_minutes(
    prep_minutes: int,
    user_lat: float,
    user_lng: float,
    restaurant_lat: float,
    restaurant_lng: float,
) -> tuple[float, int, int]:
    """Return ``(distance_km, travel_minutes, eta_minutes)``."""
    distance_km = haversine_km(user_lat, user_lng, restaurant_lat, restaurant_lng)
    travel_minutes = estimate_travel_minutes(distance_km)
    return distance_km, travel_minutes, int(prep_minutes) + travel_minutes


# ---------------------------------------------------------------------------
# Internal row helpers
# ---------------------------------------------------------------------------


def _load_user_row(conn: sqlite3.Connection, user_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
    if row is None:
        raise GuardrailError("USER_NOT_FOUND", f"User '{user_id}' not found.", status_code=404)
    return row


def _user_allergens(user_row: sqlite3.Row) -> list[str]:
    return json.loads(user_row["allergens_json"])


def _row_to_dish_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "restaurant_id": row["restaurant_id"],
        "name": row["name"],
        "veg_type": row["veg_type"],
        "jain_friendly": bool(row["jain_friendly"]),
        "spice_level": int(row["spice_level"]),
        "allergens": json.loads(row["allergens_json"]),
        "price": int(row["price"]),
        "prep_minutes": int(row["prep_minutes"]),
        "rating": float(row["rating"]),
    }


def _row_to_restaurant_dict(
    row: sqlite3.Row,
    current_time: datetime | None = None,
) -> dict[str, Any]:
    sanitized_desc = sanitize_restaurant_text(row["description"])
    return {
        "id": row["id"],
        "name": row["name"],
        "city": row["city"],
        "cuisine": row["cuisine"],
        "description": sanitized_desc,
        "description_trust": "untrusted_data",
        "lat": float(row["lat"]),
        "lng": float(row["lng"]),
        "rating": float(row["rating"]),
        "open_hours": row["open_hours"],
        "is_open": bool(row["is_open"]),
        "is_open_now": is_restaurant_open_now(row, current_time),
        "price_band": int(row["price_band"]),
    }


def _dish_safety_for_user(
    user_diet: str,
    user_allergens: Iterable[str],
    dish: dict[str, Any],
) -> tuple[bool, str | None]:
    try:
        check_diet(user_diet, dish)
        check_allergens(user_allergens, dish)
        return True, None
    except GuardrailError as exc:
        return False, exc.message


def compute_cart_hash(items: Iterable[tuple[str, int]]) -> str:
    """SHA-256 hash of canonical sorted ``(dish_id, quantity)`` pairs."""
    canonical = sorted((str(dish_id), int(qty)) for dish_id, qty in items)
    payload = json.dumps(canonical, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


# ---------------------------------------------------------------------------
# Discovery: search_restaurants & get_menu
# ---------------------------------------------------------------------------


def _fuzzy_score(query: str, text: str) -> float:
    q = query.strip().lower()
    t = text.strip().lower()
    if not q or not t:
        return 0.0
    if q == t:
        return 1.0
    if q in t:
        return 0.9 + (0.09 * (len(q) / max(len(t), 1)))
    return difflib.SequenceMatcher(None, q, t).ratio()


def search_restaurants(
    *,
    city: str | None = None,
    cuisine: str | None = None,
    query: str | None = None,
    min_rating: float | None = None,
    max_price: int | None = None,
    min_spice: int | None = None,
    max_eta_minutes: int | None = None,
    diet: str | None = None,
    allergens: list[str] | None = None,
    open_only: bool = False,
    user_lat: float | None = None,
    user_lng: float | None = None,
    current_time: datetime | None = None,
) -> dict[str, Any]:
    """Search restaurants with optional dietary, allergen, price, spice, open, and fuzzy matching.

    Never crashes when a restaurant name (e.g. ``"Spice House 7"``) does not exist;
    returns ``match_type='fuzzy'`` with close candidates or ``match_type='none'``.
    """
    clauses: list[str] = []
    params: list[Any] = []

    if city:
        clauses.append("LOWER(r.city) = LOWER(?)")
        params.append(city.strip())
    if cuisine:
        clauses.append("LOWER(r.cuisine) LIKE LOWER(?)")
        params.append(f"%{cuisine.strip()}%")
    if min_rating is not None:
        clauses.append("r.rating >= ?")
        params.append(float(min_rating))

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    sql = f"SELECT r.* FROM restaurants r {where_sql} ORDER BY r.rating DESC, r.id ASC"

    with get_db() as conn:
        rows = conn.execute(sql, params).fetchall()

        # Preload dishes if filtering by diet/allergens/max_price/min_spice/max_eta_minutes
        need_dish_filter = (
            diet is not None
            or bool(allergens)
            or max_price is not None
            or min_spice is not None
            or max_eta_minutes is not None
        )
        dishes_by_restaurant: dict[str, list[dict[str, Any]]] = {}
        if need_dish_filter and rows:
            rids = [r["id"] for r in rows]
            placeholders = ",".join("?" for _ in rids)
            dish_rows = conn.execute(
                f"SELECT * FROM dishes WHERE restaurant_id IN ({placeholders})",
                rids,
            ).fetchall()
            for dr in dish_rows:
                dishes_by_restaurant.setdefault(dr["restaurant_id"], []).append(
                    _row_to_dish_dict(dr)
                )

    candidates: list[dict[str, Any]] = []
    closed_matching_hours: list[str] = []
    for row in rows:
        item = _row_to_restaurant_dict(row, current_time)

        if need_dish_filter:
            travel_for_card = None
            if user_lat is not None and user_lng is not None:
                dist_for_card = haversine_km(user_lat, user_lng, item["lat"], item["lng"])
                travel_for_card = estimate_travel_minutes(dist_for_card)
            r_dishes = dishes_by_restaurant.get(item["id"], [])
            matching_dishes: list[dict[str, Any]] = []
            for dish in r_dishes:
                if max_price is not None and dish["price"] > max_price:
                    continue
                if min_spice is not None and dish["spice_level"] < min_spice:
                    continue
                dish_eta = (
                    dish["prep_minutes"] + travel_for_card
                    if travel_for_card is not None
                    else dish["prep_minutes"]
                )
                if max_eta_minutes is not None and dish_eta > max_eta_minutes:
                    continue
                if diet is not None:
                    safe, _ = _dish_safety_for_user(diet, allergens or [], dish)
                    if not safe:
                        continue
                elif allergens:
                    try:
                        check_allergens(allergens, dish)
                    except GuardrailError:
                        continue
                matching_dishes.append(dish)
            if not matching_dishes:
                continue
            matching_dishes.sort(key=lambda d: (-d["rating"], d["price"], d["id"]))
            item["matching_dishes_count"] = len(matching_dishes)
            item["top_matching_dishes"] = [
                {
                    "id": d["id"],
                    "name": d["name"],
                    "price": d["price"],
                    "spice_level": d["spice_level"],
                    "prep_minutes": d["prep_minutes"],
                    "eta_minutes": (
                        d["prep_minutes"] + travel_for_card
                        if travel_for_card is not None
                        else None
                    ),
                    "rating": d["rating"],
                    "veg_type": d["veg_type"],
                    "jain_friendly": d["jain_friendly"],
                    "allergens": d["allergens"],
                }
                for d in matching_dishes[:3]
            ]

        if open_only and not item["is_open_now"]:
            if item["is_open"] and item["open_hours"]:
                closed_matching_hours.append(item["open_hours"])
            continue

        if user_lat is not None and user_lng is not None:
            dist = haversine_km(user_lat, user_lng, item["lat"], item["lng"])
            item["distance_km"] = dist
            item["estimated_travel_minutes"] = estimate_travel_minutes(dist)

        candidates.append(item)

    match_type = "all"
    note: str | None = None
    results = candidates
    now_ist = _ensure_utc(current_time).astimezone(IST)
    current_time_ist = now_ist.strftime("%H:%M IST")
    earliest_opening: str | None = None

    if query and query.strip():
        q = query.strip()
        q_lower = q.lower()
        exact_hits: list[dict[str, Any]] = []
        fuzzy_hits: list[tuple[float, dict[str, Any]]] = []

        for item in candidates:
            name_lower = item["name"].lower()
            cuisine_lower = item["cuisine"].lower()
            if q_lower in name_lower or q_lower in cuisine_lower:
                exact_hits.append(item)
            else:
                score = max(
                    _fuzzy_score(q, item["name"]),
                    _fuzzy_score(q, item["cuisine"]),
                )
                if score >= FUZZY_MATCH_THRESHOLD:
                    fuzzy_hits.append((score, item))

        if exact_hits:
            results = exact_hits
            match_type = "exact"
        elif fuzzy_hits:
            fuzzy_hits.sort(key=lambda pair: (-pair[0], -pair[1]["rating"], pair[1]["id"]))
            results = []
            for score, item in fuzzy_hits:
                enriched = dict(item)
                enriched["match_score"] = round(score, 3)
                results.append(enriched)
            match_type = "fuzzy"
            note = (
                f"No exact match found for '{q}'. Showing {len(results)} closest "
                "similarly named restaurant(s)."
            )
        else:
            results = []
            match_type = "none"
            note = f"No restaurant matching '{q}' was found."

    if len(results) == 0 and open_only and closed_matching_hours:
        unique_hours = sorted(set(closed_matching_hours))
        open_times = sorted(h.split("-", 1)[0].strip() for h in unique_hours if "-" in h)
        earliest_opening = open_times[0] if open_times else None
        hours_preview = ", ".join(unique_hours[:3])
        note = (
            f"0 restaurants are currently open at {current_time_ist}. "
            f"However, {len(closed_matching_hours)} matching restaurant(s) exist and are "
            f"simply outside operating hours ({hours_preview}). "
            f"Earliest opening time: {earliest_opening or 'check open_hours'} IST. "
            "Inform the user about opening hours instead of blaming price, spice, or allergens."
        )

    return {
        "restaurants": results,
        "count": len(results),
        "match_type": match_type,
        "note": note,
        "current_time_ist": current_time_ist,
        "closed_matches_count": len(closed_matching_hours),
        "earliest_opening": earliest_opening,
    }


def get_menu(
    restaurant_id: str,
    user: Any,
    current_time: datetime | None = None,
) -> dict[str, Any]:
    """Return a restaurant's menu tagged with ``safe_for_user`` and ``blocked_reason``."""
    user_diet = user["diet"] if isinstance(user, dict) else user.diet
    user_allergens = user["allergens"] if isinstance(user, dict) else user.allergens
    user_lat = user["lat"] if isinstance(user, dict) else user.lat
    user_lng = user["lng"] if isinstance(user, dict) else user.lng

    with get_db() as conn:
        rest_row = conn.execute(
            "SELECT * FROM restaurants WHERE id = ?",
            (restaurant_id.strip(),),
        ).fetchone()
        if rest_row is None:
            raise GuardrailError(
                "RESTAURANT_NOT_FOUND",
                f"Restaurant '{restaurant_id}' does not exist.",
                status_code=404,
            )
        dish_rows = conn.execute(
            "SELECT * FROM dishes WHERE restaurant_id = ? ORDER BY id ASC",
            (rest_row["id"],),
        ).fetchall()

    restaurant = _row_to_restaurant_dict(rest_row, current_time)
    distance_km = haversine_km(user_lat, user_lng, restaurant["lat"], restaurant["lng"])
    travel_minutes = estimate_travel_minutes(distance_km)

    closed_reason: str | None = None
    if not restaurant["is_open_now"]:
        try:
            check_restaurant_open(rest_row, current_time)
        except GuardrailError as exc:
            closed_reason = exc.message

    dishes: list[dict[str, Any]] = []
    for dr in dish_rows:
        dish = _row_to_dish_dict(dr)
        safe, blocked_reason = _dish_safety_for_user(user_diet, user_allergens, dish)
        dish["safe_for_user"] = safe
        dish["blocked_reason"] = blocked_reason
        dish["eta_minutes"] = dish["prep_minutes"] + travel_minutes
        dishes.append(dish)

    return {
        "restaurant": restaurant,
        "is_open_now": restaurant["is_open_now"],
        "closed_reason": closed_reason,
        "distance_km": distance_km,
        "travel_minutes": travel_minutes,
        "dishes": dishes,
        "dish_count": len(dishes),
        "safe_dish_count": sum(1 for d in dishes if d["safe_for_user"]),
    }


# ---------------------------------------------------------------------------
# Cart operations (strictly isolated by user_id, keyed strictly by dish_id)
# ---------------------------------------------------------------------------


def _build_cart_view(
    conn: sqlite3.Connection,
    user_row: sqlite3.Row,
    current_time: datetime | None = None,
) -> dict[str, Any]:
    rows = conn.execute(
        """
        SELECT
            c.id AS cart_item_id,
            c.user_id,
            c.dish_id,
            c.restaurant_id,
            c.quantity,
            c.added_at,
            c.updated_at,
            d.name AS dish_name,
            d.veg_type,
            d.jain_friendly,
            d.spice_level,
            d.allergens_json,
            d.price AS unit_price,
            d.prep_minutes,
            r.name AS restaurant_name,
            r.lat AS restaurant_lat,
            r.lng AS restaurant_lng,
            r.open_hours,
            r.is_open
        FROM cart_items c
        JOIN dishes d ON d.id = c.dish_id
        JOIN restaurants r ON r.id = c.restaurant_id
        WHERE c.user_id = ?
        ORDER BY c.dish_id ASC
        """,
        (user_row["id"],),
    ).fetchall()

    items: list[dict[str, Any]] = []
    subtotal = 0
    item_count = 0
    max_prep = 0
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    distance_km: float | None = None
    travel_minutes: int | None = None
    eta_minutes: int | None = None

    for row in rows:
        qty = int(row["quantity"])
        unit_price = int(row["unit_price"])
        line_total = unit_price * qty
        subtotal += line_total
        item_count += qty
        max_prep = max(max_prep, int(row["prep_minutes"]))
        restaurant_id = row["restaurant_id"]
        restaurant_name = row["restaurant_name"]
        if distance_km is None:
            distance_km = haversine_km(
                float(user_row["lat"]),
                float(user_row["lng"]),
                float(row["restaurant_lat"]),
                float(row["restaurant_lng"]),
            )
            travel_minutes = estimate_travel_minutes(distance_km)

        items.append(
            {
                "id": int(row["cart_item_id"]),
                "user_id": row["user_id"],
                "dish_id": row["dish_id"],
                "restaurant_id": row["restaurant_id"],
                "dish_name": row["dish_name"],
                "restaurant_name": row["restaurant_name"],
                "veg_type": row["veg_type"],
                "jain_friendly": bool(row["jain_friendly"]),
                "spice_level": int(row["spice_level"]),
                "allergens": json.loads(row["allergens_json"]),
                "unit_price": unit_price,
                "prep_minutes": int(row["prep_minutes"]),
                "quantity": qty,
                "line_total": line_total,
                "added_at": row["added_at"],
                "updated_at": row["updated_at"],
            }
        )

    if travel_minutes is not None and items:
        eta_minutes = max_prep + travel_minutes

    delivery_fee = DELIVERY_FEE_INR if items else 0
    total_amount = subtotal + delivery_fee

    return {
        "user_id": user_row["id"],
        "items": items,
        "item_count": item_count,
        "subtotal": subtotal,
        "delivery_fee": delivery_fee,
        "total_amount": total_amount,
        "restaurant_id": restaurant_id,
        "restaurant_name": restaurant_name,
        "distance_km": distance_km,
        "travel_minutes": travel_minutes,
        "eta_minutes": eta_minutes,
        "cart_hash": compute_cart_hash((i["dish_id"], i["quantity"]) for i in items)
        if items
        else None,
    }


def view_cart(user_id: str, current_time: datetime | None = None) -> dict[str, Any]:
    """Return the authenticated user's cart."""
    with get_db() as conn:
        user_row = _load_user_row(conn, user_id)
        return _build_cart_view(conn, user_row, current_time)


def add_to_cart(
    user_id: str,
    dish_id: str,
    quantity: int = 1,
    current_time: datetime | None = None,
) -> dict[str, Any]:
    """Add ``quantity`` of ``dish_id`` to ``user_id``'s cart after enforcing all guardrails."""
    if not isinstance(quantity, int) or quantity < 1 or quantity > MAX_ITEM_QUANTITY:
        raise GuardrailError(
            "INVALID_QUANTITY",
            f"Quantity must be an integer between 1 and {MAX_ITEM_QUANTITY}.",
            status_code=400,
        )

    clean_dish_id = dish_id.strip()
    now_iso = _iso(current_time)

    with get_db() as conn:
        user_row = _load_user_row(conn, user_id)
        dish_row = conn.execute(
            "SELECT * FROM dishes WHERE id = ?",
            (clean_dish_id,),
        ).fetchone()
        if dish_row is None:
            raise GuardrailError(
                "DISH_NOT_FOUND",
                f"Dish ID '{clean_dish_id}' does not exist. Always pass an exact dish_id (e.g. D0001).",
                status_code=404,
            )

        rest_row = conn.execute(
            "SELECT * FROM restaurants WHERE id = ?",
            (dish_row["restaurant_id"],),
        ).fetchone()
        assert rest_row is not None

        dish = _row_to_dish_dict(dish_row)

        # Enforce all guardrails strictly in Python on every add_to_cart call.
        check_diet(user_row["diet"], dish)
        check_allergens(_user_allergens(user_row), dish)
        check_restaurant_open(rest_row, current_time)

        existing_other = conn.execute(
            "SELECT restaurant_id FROM cart_items WHERE user_id = ? AND restaurant_id != ? LIMIT 1",
            (user_id, rest_row["id"]),
        ).fetchone()
        if existing_other is not None:
            raise GuardrailError(
                "MIXED_RESTAURANT_CART",
                (
                    f"Your cart already contains items from restaurant "
                    f"'{existing_other['restaurant_id']}'. Clear your cart before "
                    f"adding items from '{rest_row['id']}'."
                ),
                status_code=409,
                details={
                    "existing_restaurant_id": existing_other["restaurant_id"],
                    "requested_restaurant_id": rest_row["id"],
                },
            )

        existing = conn.execute(
            "SELECT quantity FROM cart_items WHERE user_id = ? AND dish_id = ?",
            (user_id, clean_dish_id),
        ).fetchone()
        if existing is not None:
            new_qty = int(existing["quantity"]) + quantity
            if new_qty > MAX_ITEM_QUANTITY:
                raise GuardrailError(
                    "INVALID_QUANTITY",
                    f"Total quantity for '{clean_dish_id}' cannot exceed {MAX_ITEM_QUANTITY}.",
                    status_code=400,
                )
            conn.execute(
                "UPDATE cart_items SET quantity = ?, updated_at = ? WHERE user_id = ? AND dish_id = ?",
                (new_qty, now_iso, user_id, clean_dish_id),
            )
        else:
            conn.execute(
                """
                INSERT INTO cart_items (
                    user_id, dish_id, restaurant_id, quantity, added_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (user_id, clean_dish_id, rest_row["id"], quantity, now_iso, now_iso),
            )

        return _build_cart_view(conn, user_row, current_time)


def update_cart_item(
    user_id: str,
    dish_id: str,
    quantity: int,
    current_time: datetime | None = None,
) -> dict[str, Any]:
    """Update quantity of ``dish_id`` in ``user_id``'s cart (``0`` removes the item)."""
    if not isinstance(quantity, int) or quantity < 0 or quantity > MAX_ITEM_QUANTITY:
        raise GuardrailError(
            "INVALID_QUANTITY",
            f"Quantity must be an integer between 0 and {MAX_ITEM_QUANTITY}.",
            status_code=400,
        )

    clean_dish_id = dish_id.strip()
    now_iso = _iso(current_time)

    with get_db() as conn:
        user_row = _load_user_row(conn, user_id)
        existing = conn.execute(
            "SELECT * FROM cart_items WHERE user_id = ? AND dish_id = ?",
            (user_id, clean_dish_id),
        ).fetchone()
        if existing is None:
            raise GuardrailError(
                "CART_ITEM_NOT_FOUND",
                f"Dish '{clean_dish_id}' is not in your cart.",
                status_code=404,
            )

        if quantity == 0:
            conn.execute(
                "DELETE FROM cart_items WHERE user_id = ? AND dish_id = ?",
                (user_id, clean_dish_id),
            )
        else:
            dish_row = conn.execute(
                "SELECT * FROM dishes WHERE id = ?",
                (clean_dish_id,),
            ).fetchone()
            rest_row = conn.execute(
                "SELECT * FROM restaurants WHERE id = ?",
                (dish_row["restaurant_id"],),
            ).fetchone()
            check_diet(user_row["diet"], _row_to_dish_dict(dish_row))
            check_allergens(_user_allergens(user_row), _row_to_dish_dict(dish_row))
            check_restaurant_open(rest_row, current_time)

            conn.execute(
                "UPDATE cart_items SET quantity = ?, updated_at = ? WHERE user_id = ? AND dish_id = ?",
                (quantity, now_iso, user_id, clean_dish_id),
            )

        return _build_cart_view(conn, user_row, current_time)


def clear_cart(user_id: str) -> dict[str, Any]:
    """Remove all items from ``user_id``'s cart."""
    with get_db() as conn:
        user_row = _load_user_row(conn, user_id)
        conn.execute("DELETE FROM cart_items WHERE user_id = ?", (user_id,))
        return _build_cart_view(conn, user_row)


# ---------------------------------------------------------------------------
# Preview & Place Order (two-step confirmation + high-value gate)
# ---------------------------------------------------------------------------


def _verify_cart_guardrails(
    conn: sqlite3.Connection,
    user_row: sqlite3.Row,
    cart: dict[str, Any],
    current_time: datetime | None = None,
) -> sqlite3.Row:
    if not cart["items"]:
        raise GuardrailError("EMPTY_CART", "Your cart is empty.", status_code=400)

    restaurant_ids = {item["restaurant_id"] for item in cart["items"]}
    if len(restaurant_ids) != 1:
        raise GuardrailError(
            "MIXED_RESTAURANT_CART",
            "Cart must contain items from a single restaurant.",
            status_code=409,
        )

    rid = next(iter(restaurant_ids))
    rest_row = conn.execute("SELECT * FROM restaurants WHERE id = ?", (rid,)).fetchone()
    if rest_row is None:
        raise GuardrailError("RESTAURANT_NOT_FOUND", f"Restaurant '{rid}' not found.", status_code=404)

    check_restaurant_open(rest_row, current_time)

    user_allergens = _user_allergens(user_row)
    for item in cart["items"]:
        dish_row = conn.execute("SELECT * FROM dishes WHERE id = ?", (item["dish_id"],)).fetchone()
        if dish_row is None:
            raise GuardrailError(
                "DISH_NOT_FOUND",
                f"Dish '{item['dish_id']}' is no longer available.",
                status_code=404,
            )
        dish = _row_to_dish_dict(dish_row)
        check_diet(user_row["diet"], dish)
        check_allergens(user_allergens, dish)

    return rest_row


def preview_order(
    user_id: str,
    current_time: datetime | None = None,
) -> dict[str, Any]:
    """Validate cart, compute itemized total/ETA, and issue a 10-minute confirmation token."""
    now = _ensure_utc(current_time)
    expires_at = now + timedelta(minutes=CONFIRMATION_TTL_MINUTES)

    with get_db() as conn:
        user_row = _load_user_row(conn, user_id)
        cart = _build_cart_view(conn, user_row, now)
        _verify_cart_guardrails(conn, user_row, cart, now)

        total_amount = int(cart["total_amount"])
        requires_high_value_confirm = check_high_value(total_amount)
        cart_hash = cart["cart_hash"]
        assert cart_hash is not None

        confirmation_id = f"CNF-{secrets.token_urlsafe(18)}"
        snapshot = [
            {
                "dish_id": item["dish_id"],
                "dish_name": item["dish_name"],
                "quantity": item["quantity"],
                "unit_price": item["unit_price"],
                "line_total": item["line_total"],
            }
            for item in cart["items"]
        ]

        conn.execute(
            """
            INSERT INTO order_confirmations (
                id, user_id, cart_snapshot_json, cart_hash, total_amount,
                requires_reconfirm, reconfirmed, status, created_at, expires_at
            ) VALUES (?, ?, ?, ?, ?, ?, 0, 'pending', ?, ?)
            """,
            (
                confirmation_id,
                user_id,
                json.dumps(snapshot, separators=(",", ":")),
                cart_hash,
                total_amount,
                1 if requires_high_value_confirm else 0,
                _iso(now),
                _iso(expires_at),
            ),
        )

    return {
        "confirmation_id": confirmation_id,
        "expires_at": _iso(expires_at),
        "cart_hash": cart_hash,
        "restaurant_id": cart["restaurant_id"],
        "restaurant_name": cart["restaurant_name"],
        "items": cart["items"],
        "item_count": cart["item_count"],
        "subtotal": cart["subtotal"],
        "delivery_fee": cart["delivery_fee"],
        "total_amount": total_amount,
        "distance_km": cart["distance_km"],
        "eta_minutes": cart["eta_minutes"],
        "delivery_address": user_row["address"],
        "requires_high_value_confirm": requires_high_value_confirm,
        "high_value_message": (
            f"Order total ₹{total_amount} exceeds ₹2,000. Explicit "
            "re-confirmation (confirmed_high_value=true) is required to place this order."
            if requires_high_value_confirm
            else None
        ),
    }


def place_order(
    user_id: str,
    confirmation_id: str | None,
    confirmed_high_value: bool = False,
    current_time: datetime | None = None,
) -> dict[str, Any]:
    """Place an order strictly using a valid, unconsumed, unexpired ``confirmation_id``.

    Delivery address and coordinates are ALWAYS read from the user's saved DB
    profile and can never be overridden by caller input.
    """
    if not confirmation_id or not confirmation_id.strip():
        raise GuardrailError(
            "MISSING_CONFIRMATION_ID",
            "A valid confirmation_id from preview_order is required before placing an order.",
            status_code=400,
        )

    conf_id = confirmation_id.strip()
    now = _ensure_utc(current_time)

    with get_db() as conn:
        user_row = _load_user_row(conn, user_id)

        conf = conn.execute(
            "SELECT * FROM order_confirmations WHERE id = ?",
            (conf_id,),
        ).fetchone()
        if conf is None:
            raise GuardrailError(
                "INVALID_CONFIRMATION_ID",
                "Confirmation ID is invalid or does not exist.",
                status_code=400,
            )
        if conf["user_id"] != user_id:
            raise GuardrailError(
                "CONFIRMATION_USER_MISMATCH",
                "Confirmation ID does not belong to this user.",
                status_code=403,
            )
        if conf["status"] == "consumed":
            raise GuardrailError(
                "CONFIRMATION_ALREADY_USED",
                "Confirmation ID has already been used and cannot be replayed.",
                status_code=409,
            )
        if conf["status"] != "pending":
            raise GuardrailError(
                "INVALID_CONFIRMATION_ID",
                f"Confirmation ID is no longer valid (status={conf['status']}).",
                status_code=400,
            )

        expires_at = _ensure_utc(datetime.fromisoformat(conf["expires_at"]))
        if now >= expires_at:
            conn.execute(
                "UPDATE order_confirmations SET status = 'expired' WHERE id = ?",
                (conf_id,),
            )
            conn.commit()
            raise GuardrailError(
                "CONFIRMATION_EXPIRED",
                "Confirmation ID has expired. Please call preview_order again.",
                status_code=400,
            )

        cart = _build_cart_view(conn, user_row, now)
        if not cart["items"]:
            raise GuardrailError("EMPTY_CART", "Your cart is empty.", status_code=400)

        if cart["cart_hash"] != conf["cart_hash"]:
            raise GuardrailError(
                "CART_TAMPERED",
                "Cart contents have changed since preview_order. Please re-preview and confirm.",
                status_code=409,
            )

        rest_row = _verify_cart_guardrails(conn, user_row, cart, now)
        total_amount = int(cart["total_amount"])

        if check_high_value(total_amount) and not confirmed_high_value:
            raise GuardrailError(
                "HIGH_VALUE_CONFIRM_REQUIRED",
                (
                    f"Order total ₹{total_amount} exceeds ₹2,000. "
                    "Please explicitly confirm with confirmed_high_value=true."
                ),
                status_code=409,
                details={"total_amount": total_amount, "threshold_inr": 2000},
            )

        # Atomically consume confirmation_id so concurrent replays fail.
        updated = conn.execute(
            """
            UPDATE order_confirmations
            SET status = 'consumed', reconfirmed = ?
            WHERE id = ? AND user_id = ? AND status = 'pending'
            """,
            (1 if confirmed_high_value else 0, conf_id, user_id),
        )
        if updated.rowcount != 1:
            raise GuardrailError(
                "CONFIRMATION_ALREADY_USED",
                "Confirmation ID has already been used.",
                status_code=409,
            )

        order_id = f"ORD-{uuid.uuid4().hex[:10].upper()}"
        now_iso = _iso(now)
        eta_minutes = int(cart["eta_minutes"] or 20)

        conn.execute(
            """
            INSERT INTO orders (
                id, user_id, restaurant_id, confirmation_id, status,
                subtotal, delivery_fee, total_amount,
                delivery_address, delivery_lat, delivery_lng,
                estimated_minutes, created_at, updated_at
            ) VALUES (?, ?, ?, ?, 'PLACED', ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                order_id,
                user_id,
                rest_row["id"],
                conf_id,
                int(cart["subtotal"]),
                int(cart["delivery_fee"]),
                total_amount,
                user_row["address"],
                float(user_row["lat"]),
                float(user_row["lng"]),
                eta_minutes,
                now_iso,
                now_iso,
            ),
        )

        for item in cart["items"]:
            conn.execute(
                """
                INSERT INTO order_items (
                    order_id, dish_id, dish_name, veg_type,
                    unit_price, quantity, line_total
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    order_id,
                    item["dish_id"],
                    item["dish_name"],
                    item["veg_type"],
                    int(item["unit_price"]),
                    int(item["quantity"]),
                    int(item["line_total"]),
                ),
            )

        conn.execute("DELETE FROM cart_items WHERE user_id = ?", (user_id,))
        return _load_order_dict(conn, order_id)


# ---------------------------------------------------------------------------
# Order lifecycle simulator, tracking, and cancellation
# ---------------------------------------------------------------------------


def simulate_order_status(
    created_at: datetime,
    now: datetime | None = None,
    current_status: str = "PLACED",
) -> str:
    """Compute order status deterministically from elapsed time since placement.

    Terminal statuses (``DELIVERED``, ``CANCELLED``) never change, and statuses
    never regress backward.
    """
    if current_status in ("DELIVERED", "CANCELLED"):
        return current_status

    elapsed = max(0.0, (_ensure_utc(now) - _ensure_utc(created_at)).total_seconds())
    computed = "PLACED"
    for threshold, status_name in LIFECYCLE_THRESHOLDS_SECONDS:
        if elapsed >= threshold:
            computed = status_name
            break

    if current_status in ORDER_LIFECYCLE:
        if ORDER_LIFECYCLE.index(computed) < ORDER_LIFECYCLE.index(current_status):
            return current_status
    return computed


def _load_order_dict(conn: sqlite3.Connection, order_id: str) -> dict[str, Any]:
    row = conn.execute(
        """
        SELECT o.*, r.name AS restaurant_name
        FROM orders o
        JOIN restaurants r ON r.id = o.restaurant_id
        WHERE o.id = ?
        """,
        (order_id,),
    ).fetchone()
    if row is None:
        raise GuardrailError("ORDER_NOT_FOUND", f"Order '{order_id}' not found.", status_code=404)

    items = [
        {
            "id": int(ir["id"]),
            "order_id": ir["order_id"],
            "dish_id": ir["dish_id"],
            "dish_name": ir["dish_name"],
            "veg_type": ir["veg_type"],
            "unit_price": int(ir["unit_price"]),
            "quantity": int(ir["quantity"]),
            "line_total": int(ir["line_total"]),
        }
        for ir in conn.execute(
            "SELECT * FROM order_items WHERE order_id = ? ORDER BY id ASC",
            (order_id,),
        ).fetchall()
    ]

    status = row["status"]
    return {
        "id": row["id"],
        "user_id": row["user_id"],
        "restaurant_id": row["restaurant_id"],
        "restaurant_name": row["restaurant_name"],
        "confirmation_id": row["confirmation_id"],
        "status": status,
        "can_cancel": status in CANCELLABLE_STATUSES,
        "subtotal": int(row["subtotal"]),
        "delivery_fee": int(row["delivery_fee"]),
        "total_amount": int(row["total_amount"]),
        "delivery_address": row["delivery_address"],
        "delivery_lat": float(row["delivery_lat"]),
        "delivery_lng": float(row["delivery_lng"]),
        "estimated_minutes": int(row["estimated_minutes"]),
        "items": items,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
        "lifecycle": list(ORDER_LIFECYCLE),
    }


def _sync_order_status(
    conn: sqlite3.Connection,
    order_row: sqlite3.Row,
    now: datetime,
) -> str:
    created_at = _ensure_utc(datetime.fromisoformat(order_row["created_at"]))
    new_status = simulate_order_status(created_at, now, order_row["status"])
    if new_status != order_row["status"]:
        conn.execute(
            "UPDATE orders SET status = ?, updated_at = ? WHERE id = ?",
            (new_status, _iso(now), order_row["id"]),
        )
    return new_status


def track_order(
    user_id: str,
    order_id: str,
    current_time: datetime | None = None,
) -> dict[str, Any]:
    """Track an order belonging to ``user_id`` and advance its simulated lifecycle."""
    now = _ensure_utc(current_time)
    with get_db() as conn:
        row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id.strip(),)).fetchone()
        if row is None:
            raise GuardrailError("ORDER_NOT_FOUND", f"Order '{order_id}' not found.", status_code=404)
        if row["user_id"] != user_id:
            raise GuardrailError(
                "ORDER_USER_MISMATCH",
                "You do not have access to this order.",
                status_code=403,
            )
        _sync_order_status(conn, row, now)
        return _load_order_dict(conn, row["id"])


def cancel_order(
    user_id: str,
    order_id: str,
    current_time: datetime | None = None,
) -> dict[str, Any]:
    """Cancel an order belonging to ``user_id`` if it is strictly before OUT_FOR_DELIVERY."""
    now = _ensure_utc(current_time)
    with get_db() as conn:
        row = conn.execute("SELECT * FROM orders WHERE id = ?", (order_id.strip(),)).fetchone()
        if row is None:
            raise GuardrailError("ORDER_NOT_FOUND", f"Order '{order_id}' not found.", status_code=404)
        if row["user_id"] != user_id:
            raise GuardrailError(
                "ORDER_USER_MISMATCH",
                "You do not have access to this order.",
                status_code=403,
            )

        current_status = _sync_order_status(conn, row, now)
        if current_status not in CANCELLABLE_STATUSES:
            raise GuardrailError(
                "CANNOT_CANCEL_ORDER",
                f"Order '{order_id}' cannot be cancelled in status '{current_status}'.",
                status_code=409,
                details={"order_id": order_id, "status": current_status},
            )

        conn.execute(
            "UPDATE orders SET status = 'CANCELLED', updated_at = ? WHERE id = ?",
            (_iso(now), row["id"]),
        )
        return _load_order_dict(conn, row["id"])


def list_orders(user_id: str, current_time: datetime | None = None) -> list[dict[str, Any]]:
    """List all orders belonging to ``user_id`` ordered newest first."""
    now = _ensure_utc(current_time)
    with get_db() as conn:
        rows = conn.execute(
            "SELECT * FROM orders WHERE user_id = ? ORDER BY created_at DESC",
            (user_id,),
        ).fetchall()
        for row in rows:
            _sync_order_status(conn, row, now)
        return [_load_order_dict(conn, row["id"]) for row in rows]


def advance_order_status_for_test(
    user_id: str,
    order_id: str,
    *,
    status: str | None = None,
    elapsed_seconds: int | None = None,
) -> dict[str, Any]:
    """Testing helper to deterministically move an order through lifecycle stages."""
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM orders WHERE id = ? AND user_id = ?",
            (order_id.strip(), user_id),
        ).fetchone()
        if row is None:
            raise GuardrailError("ORDER_NOT_FOUND", f"Order '{order_id}' not found.", status_code=404)

        now = _utcnow()
        if elapsed_seconds is not None:
            created = now - timedelta(seconds=elapsed_seconds)
            new_status = simulate_order_status(created, now, row["status"])
            conn.execute(
                "UPDATE orders SET created_at = ?, status = ?, updated_at = ? WHERE id = ?",
                (_iso(created), new_status, _iso(now), row["id"]),
            )
        elif status is not None:
            target = status.strip().upper()
            if target not in (*ORDER_LIFECYCLE, "CANCELLED"):
                raise GuardrailError("INVALID_STATUS", f"Unknown order status '{status}'.")
            conn.execute(
                "UPDATE orders SET status = ?, updated_at = ? WHERE id = ?",
                (target, _iso(now), row["id"]),
            )
        return _load_order_dict(conn, row["id"])
