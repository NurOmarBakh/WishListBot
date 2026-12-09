from datetime import date

import pytest

from bot.formatting import money, plural, work_hours
from bot.parsing import (
    next_birthday,
    normalize_url,
    parse_birthday,
    parse_friend_code,
    parse_price,
)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("12500", 12500),
        ("12 500", 12500),
        ("12 500 ₸", 12500),
        ("25к", 25000),
        ("2,5k", 2500),
        ("99.90", 99.9),
        ("1.5m", 1_500_000),
        ("3000 тг", 3000),
    ],
)
def test_parse_price(text, expected):
    assert parse_price(text) == expected


@pytest.mark.parametrize("text", ["", "abc", "-5", "0", "12.5.3"])
def test_parse_price_bad(text):
    assert parse_price(text) is None


def test_parse_birthday():
    assert parse_birthday("25.11") == "11-25"
    assert parse_birthday("5/3/2001") == "2001-03-05"
    assert parse_birthday("29.02") == "02-29"
    assert parse_birthday("31.02") is None
    assert parse_birthday("25.11.1800") is None
    assert parse_birthday("завтра") is None


def test_next_birthday():
    today = date(2026, 12, 9)
    assert next_birthday("12-15", today) == date(2026, 12, 15)
    assert next_birthday("12-09", today) == date(2026, 12, 9)
    assert next_birthday("2001-01-03", today) == date(2027, 1, 3)
    # 29.02 в невисокосный год — 28.02
    assert next_birthday("02-29", date(2027, 1, 1)) == date(2027, 2, 28)
    assert next_birthday("02-29", date(2028, 1, 1)) == date(2028, 2, 29)


def test_friend_code():
    assert parse_friend_code("WISH-7F3K") == "WISH-7F3K"
    assert parse_friend_code(" wish 7f3k ") == "WISH-7F3K"
    assert parse_friend_code("7f3k") == "WISH-7F3K"
    assert parse_friend_code("7f3k", strict=True) is None
    assert parse_friend_code("book", strict=True) is None
    assert parse_friend_code("наушники") is None


def test_normalize_url():
    assert normalize_url("kaspi.kz/shop/1") == "https://kaspi.kz/shop/1"
    assert normalize_url("http://a.b") == "http://a.b"
    assert normalize_url("not a link") is None


def test_money_and_hours():
    assert money(12500, "KZT") == "12 500 ₸"
    assert money(99.5, "USD") == "99,50 $"
    assert work_hours(30000, 2000) == "≈ 15 ч работы"
    assert work_hours(3000, 2000) == "≈ 1,5 ч работы"
    assert work_hours(500, 2000) == "≈ 15 мин работы"
    assert work_hours(None, 2000) is None
    assert plural(1, "день", "дня", "дней") == "день"
    assert plural(3, "день", "дня", "дней") == "дня"
    assert plural(11, "день", "дня", "дней") == "дней"


def test_salary_cost():
    from bot.formatting import salary_cost

    # 50 000 из 400 000 = 12,5% = 2,625 рабочего дня (21 день в месяце)
    assert salary_cost(50000, 400000) == "≈ 2,6 рабочего дня · 13% зарплаты"
    assert salary_cost(400000 / 21 * 5, 400000) == "≈ 5 рабочих дней · 24% зарплаты"
    assert salary_cost(400000 / 21, 400000) == "≈ 1 рабочий день · 5% зарплаты"
    # меньше дня — в часах
    assert salary_cost(5000, 400000) == "≈ 2,1 ч работы · 1% зарплаты"
    assert salary_cost(500, 400000) == "≈ 13 мин работы · меньше 1% зарплаты"
    # дороже зарплаты
    assert salary_cost(1_000_000, 400000) == "≈ 2,5 мес. зарплаты"
    assert salary_cost(None, 400000) is None
    assert salary_cost(5000, None) is None
