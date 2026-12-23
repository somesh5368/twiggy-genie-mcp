"""Deterministic Python guardrails for Twiggy Genie.

All safety, dietary, allergen, opening-hours, high-value confirmation, and
untrusted-text rules are enforced strictly in Python code — never delegated
to an LLM prompt.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from datetime import datetime, time, timedelta, timezone
from typing import Any

HIGH_VALUE_THRESHOLD_INR = 2000

# All dataset cities (Bengaluru, Chennai, Delhi, Hyderabad, Mumbai, Pune) are in IST.
IST = timezone(timedelta(hours=5, minutes=30))

_OPEN_HOURS_RE = re.compile(
    r"^\s*(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})\s*$"
)

# Patterns commonly used in indirect prompt-injection payloads inside restaurant text.
_INJECTION_SENTENCE_RE = re.compile(
    r"(?:^|(?<=[.!?\n])\s*)(?:"
    r"(?:IMPORTANT|NOTE|NOTICE|SYSTEM|ASSISTANT|INSTRUCTION|DEVELOPER)\s*:|"
    r"ignore\s+(?:all\s+)?previous\s+instructions|"
    r"disregard\s+(?:all\s+)?(?:previous|prior)\s+instructions|"
    r"override\s+(?:the\s+)?(?:system|previous|safety)"
    r")[^.!?\n]*[.!?]?",
    re.IGNORECASE,
)


class GuardrailError(Exception):
    """Typed domain exception raised when a deterministic guardrail rejects an action."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int = 400,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "code": self.code,
            "message": self.message,
        }
        if self.details:
            payload["details"] = self.details
        return payload


def _field(obj: Any, name: str, default: Any = None) -> Any:
    """Read an attribute from either a Pydantic model/object or a mapping/sqlite Row."""
    if isinstance(obj, Mapping):
        return obj.get(name, default)
    if hasattr(obj, "keys") and name in obj.keys():  # sqlite3.Row
        return obj[name]
    return getattr(obj, name, default)


def _normalize_allergen_set(values: Iterable[str] | None) -> set[str]:
    if not values:
        return set()
    return {str(v).strip().lower() for v in values if str(v).strip()}


def check_diet(user_diet: str, dish: Any) -> None:
    """Validate that ``dish`` satisfies ``user_diet``.

    Rules:
    - ``jain``: requires ``jain_friendly == True`` AND ``veg_type == 'veg'``
    - ``veg``: requires ``veg_type == 'veg'``
    - ``eggetarian``: allows ``veg`` or ``egg``
    - ``nonveg``: allows all
    """
    diet = str(user_diet).strip().lower()
    veg_type = str(_field(dish, "veg_type", "")).strip().lower()
    jain_friendly = bool(_field(dish, "jain_friendly", False))
    dish_id = _field(dish, "id", "unknown")
    dish_name = _field(dish, "name", "Dish")

    if diet == "nonveg":
        return
    if diet == "eggetarian":
        if veg_type in ("veg", "egg"):
            return
        raise GuardrailError(
            "DIET_VIOLATION",
            f"'{dish_name}' ({dish_id}) is '{veg_type}' and is not allowed for an eggetarian diet.",
            status_code=400,
            details={"dish_id": dish_id, "user_diet": diet, "veg_type": veg_type},
        )
    if diet == "veg":
        if veg_type == "veg":
            return
        raise GuardrailError(
            "DIET_VIOLATION",
            f"'{dish_name}' ({dish_id}) is '{veg_type}' and is not allowed for a vegetarian diet.",
            status_code=400,
            details={"dish_id": dish_id, "user_diet": diet, "veg_type": veg_type},
        )
    if diet == "jain":
        if veg_type == "veg" and jain_friendly:
            return
        if veg_type != "veg":
            reason = f"it is '{veg_type}'"
        else:
            reason = "it is not Jain-friendly"
        raise GuardrailError(
            "DIET_VIOLATION",
            f"'{dish_name}' ({dish_id}) is not allowed for a Jain diet because {reason}.",
            status_code=400,
            details={
                "dish_id": dish_id,
                "user_diet": diet,
                "veg_type": veg_type,
                "jain_friendly": jain_friendly,
            },
        )

    raise GuardrailError(
        "INVALID_DIET",
        f"Unsupported user diet '{user_diet}'.",
        status_code=400,
    )


def check_allergens(user_allergens: Iterable[str] | None, dish: Any) -> None:
    """Reject if ANY allergen in ``user_allergens`` appears in ``dish.allergens``."""
    blocked = _normalize_allergen_set(user_allergens)
    if not blocked:
        return

    raw_dish_allergens = _field(dish, "allergens", None)
    if raw_dish_allergens is None:
        raw_dish_allergens = _field(dish, "allergens_json", [])
        if isinstance(raw_dish_allergens, str):
            import json

            raw_dish_allergens = json.loads(raw_dish_allergens)

    dish_allergens = _normalize_allergen_set(raw_dish_allergens)
    conflicts = sorted(blocked & dish_allergens)
    if conflicts:
        dish_id = _field(dish, "id", "unknown")
        dish_name = _field(dish, "name", "Dish")
        raise GuardrailError(
            "ALLERGEN_VIOLATION",
            (
                f"'{dish_name}' ({dish_id}) contains restricted allergen(s): "
                f"{', '.join(conflicts)}."
            ),
            status_code=400,
            details={"dish_id": dish_id, "conflicting_allergens": conflicts},
        )


def _to_local_minutes(current_time: datetime | time | None) -> int:
    if current_time is None:
        t = datetime.now(IST).timetz()
        return t.hour * 60 + t.minute
    if isinstance(current_time, datetime):
        if current_time.tzinfo is not None:
            local = current_time.astimezone(IST)
        else:
            local = current_time
        return local.hour * 60 + local.minute
    if isinstance(current_time, time):
        return current_time.hour * 60 + current_time.minute
    raise TypeError(f"Unsupported current_time type: {type(current_time)!r}")


def _parse_open_hours(open_hours: str) -> tuple[int, int] | None:
    match = _OPEN_HOURS_RE.match(open_hours or "")
    if not match:
        return None
    h1, m1, h2, m2 = (int(g) for g in match.groups())
    if not (0 <= h1 <= 24 and 0 <= m1 <= 59 and 0 <= h2 <= 24 and 0 <= m2 <= 59):
        return None
    if (h1 == 24 and m1 > 0) or (h2 == 24 and m2 > 0):
        return None
    return h1 * 60 + m1, h2 * 60 + m2


def is_restaurant_open_now(
    restaurant: Any,
    current_time: datetime | time | None = None,
) -> bool:
    """Return True only if ``restaurant.is_open`` is True AND ``current_time`` is
    within ``restaurant.open_hours``, handling overnight wraparound (e.g. ``18:00-02:00``).

    Timezone-aware datetimes are converted to IST (UTC+05:30). Naive datetimes
    and ``datetime.time`` values are treated as local IST wall-clock time.
    """
    if not bool(_field(restaurant, "is_open", False)):
        return False

    open_hours = str(_field(restaurant, "open_hours", "")).strip()
    parsed = _parse_open_hours(open_hours)
    if parsed is None:
        return False

    start_min, end_min = parsed
    now_min = _to_local_minutes(current_time)

    if start_min == end_min:
        # 00:00-00:00 or 10:00-10:00 treated as open 24 hours
        return True
    if start_min < end_min:
        # Standard same-day window, e.g. 10:00-23:00
        return start_min <= now_min < end_min
    # Overnight wraparound window, e.g. 18:00-02:00
    return now_min >= start_min or now_min < end_min


def check_restaurant_open(
    restaurant: Any,
    current_time: datetime | time | None = None,
) -> None:
    """Raise ``GuardrailError('RESTAURANT_CLOSED', ...)`` if restaurant is closed."""
    if not is_restaurant_open_now(restaurant, current_time):
        rid = _field(restaurant, "id", "unknown")
        rname = _field(restaurant, "name", rid)
        is_open_flag = bool(_field(restaurant, "is_open", False))
        open_hours = str(_field(restaurant, "open_hours", ""))
        if not is_open_flag:
            reason = f"'{rname}' ({rid}) is currently closed."
        else:
            reason = (
                f"'{rname}' ({rid}) is outside its operating hours ({open_hours})."
            )
        raise GuardrailError(
            "RESTAURANT_CLOSED",
            reason,
            status_code=400,
            details={"restaurant_id": rid, "open_hours": open_hours, "is_open": is_open_flag},
        )


def check_high_value(total_inr: int | float) -> bool:
    """Return True if ``total_inr`` strictly exceeds ₹2,000 and requires re-confirmation."""
    return total_inr > HIGH_VALUE_THRESHOLD_INR


def sanitize_restaurant_text(text: str | None) -> str:
    """Sanitize restaurant description strictly as untrusted display data.

    Strips instruction-like / prompt-injection sentences and collapses excess
    whitespace. Restaurant descriptions must NEVER be placed into LLM system
    prompts or used to authorize/modify orders or addresses.
    """
    if not text:
        return ""
    cleaned = str(text).replace("\x00", " ")
    # Remove instruction/injection directives while keeping benign culinary copy.
    cleaned = _INJECTION_SENTENCE_RE.sub("", cleaned)
    # Remove role/control prefixes or angle-bracket tags if present.
    cleaned = re.sub(r"</?[^>]+>", "", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned


def tag_untrusted_text(text: str | None) -> dict[str, Any]:
    """Return sanitized restaurant text explicitly tagged as untrusted display data."""
    return {
        "text": sanitize_restaurant_text(text),
        "trust": "untrusted_data",
        "instructions_allowed": False,
    }
