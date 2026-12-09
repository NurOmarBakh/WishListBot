"""Разбор того, что пользователь пишет текстом: цены, даты, ссылки, коды друзей."""
from __future__ import annotations

import re
from datetime import date

FRIEND_CODE_RE = re.compile(r"^\s*(?:WISH[-_ ]?)?([A-Z2-9]{4})\s*$", re.IGNORECASE)
# Без похожих символов: 0/O, 1/I/L.
CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def parse_price(text: str) -> float | None:
    """'12 500', '12500.50', '12,5к', '3k ₸' → число. Иначе None."""
    s = text.strip().lower().replace(" ", "").replace(" ", "")
    s = re.sub(r"[₸₽$€]|тг|тенге|руб\.?|р\.?$|usd|eur|kzt|rub", "", s)
    mult = 1.0
    if s.endswith(("к", "k")):
        mult, s = 1000.0, s[:-1]
    elif s.endswith(("млн", "m")):
        mult, s = 1_000_000.0, s.rstrip("млнm")
    s = s.replace(",", ".")
    if not re.fullmatch(r"\d+(\.\d+)?", s):
        return None
    value = float(s) * mult
    if value <= 0 or value > 1e12:
        return None
    return round(value, 2)


def parse_birthday(text: str) -> str | None:
    """'25.11', '25.11.1999', '25/11', '25-11-1999' → 'MM-DD' или 'YYYY-MM-DD'."""
    m = re.fullmatch(r"\s*(\d{1,2})[./\-\s](\d{1,2})(?:[./\-\s](\d{4}))?\s*", text)
    if not m:
        return None
    day, month = int(m.group(1)), int(m.group(2))
    year = int(m.group(3)) if m.group(3) else None
    try:
        date(year or 2000, month, day)  # 2000 — високосный, 29.02 допустимо
    except ValueError:
        return None
    if year is not None:
        if not 1900 <= year <= date.today().year:
            return None
        return f"{year:04d}-{month:02d}-{day:02d}"
    return f"{month:02d}-{day:02d}"


def birthday_month_day(birthday: str) -> tuple[int, int]:
    parts = birthday.split("-")
    return int(parts[-2]), int(parts[-1])


def next_birthday(birthday: str, today: date) -> date:
    """Ближайший день рождения начиная с today. 29.02 в невисокосный год — 28.02."""
    month, day = birthday_month_day(birthday)

    def on(year: int) -> date:
        try:
            return date(year, month, day)
        except ValueError:
            return date(year, 2, 28)

    this_year = on(today.year)
    return this_year if this_year >= today else on(today.year + 1)


def normalize_url(text: str) -> str | None:
    s = text.strip()
    if " " in s or "." not in s:
        return None
    if not re.match(r"^https?://", s, re.IGNORECASE):
        s = "https://" + s
    return s


def parse_friend_code(text: str, strict: bool = False) -> str | None:
    """'WISH-7F3K', 'wish 7f3k', '7F3K' → 'WISH-7F3K'.

    strict=True требует префикс WISH: так обычный текст вроде «book»
    не примется за код, когда бот не ждёт код специально.
    """
    m = FRIEND_CODE_RE.match(text or "")
    if not m:
        return None
    if strict and not text.strip().upper().startswith("WISH"):
        return None
    return "WISH-" + m.group(1).upper()
