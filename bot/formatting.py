"""Тексты сообщений. Всё в HTML-разметке Telegram, пользовательский ввод экранируется."""
from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from html import escape

from bot.db import Item, User
from bot.parsing import birthday_month_day

CURRENCY_SYMBOLS = {
    "KZT": "₸",
    "RUB": "₽",
    "USD": "$",
    "EUR": "€",
    "UZS": "сум",
    "KGS": "сом",
}
CURRENCY_CHOICES = ["KZT", "RUB", "USD", "EUR", "UZS", "KGS"]

PRIORITY_MARK = {1: "🔴", 2: "🟡", 3: "⚪️"}
PRIORITY_NAME = {1: "Высокий", 2: "Средний", 3: "Низкий"}
LIST_NAME = {"wish": "Wishlist", "must": "Must-have"}
LIST_ICON = {"wish": "💫", "must": "✅"}

MONTHS = [
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
]

MAX_TEXT = 3800  # запас до лимита Telegram в 4096 символов


def plural(n: int, one: str, few: str, many: str) -> str:
    n = abs(n)
    if n % 10 == 1 and n % 100 != 11:
        return one
    if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14:
        return few
    return many


def money(value: float | None, currency: str) -> str:
    if value is None:
        return ""
    if float(value).is_integer():
        num = f"{int(value):,}".replace(",", " ")
    else:
        num = f"{value:,.2f}".replace(",", " ").replace(".", ",")
    return f"{num} {CURRENCY_SYMBOLS.get(currency, currency)}"


# Для зарплаты: сколько рабочих дней и часов в месяце (5-дневка по 8 часов).
WORK_DAYS_PER_MONTH = 21
HOURS_PER_DAY = 8


def _round(x: float, digits: int = 0) -> float:
    """Привычное округление: 12,5 → 13 (встроенный round даёт 12)."""
    q = Decimal(1).scaleb(-digits)
    return float(Decimal(repr(x)).quantize(q, rounding=ROUND_HALF_UP))


def _short(x: float) -> str:
    """1 знак после запятой для малых чисел: 2.62 → '2,6', 3.0 → '3', 14.6 → '15'."""
    if x >= 10:
        return str(int(_round(x)))
    return str(_round(x, 1)).replace(".", ",").removesuffix(",0")


def work_hours(price: float | None, hourly_rate: float | None) -> str | None:
    if not price or not hourly_rate:
        return None
    hours = price / hourly_rate
    if hours < 1:
        return f"≈ {max(1, int(_round(hours * 60)))} мин работы"
    return f"≈ {_short(hours)} ч работы"


def salary_cost(price: float | None, salary: float | None) -> str | None:
    """'≈ 2,6 рабочего дня · 13% зарплаты' — для тех, кто получает оклад."""
    if not price or not salary:
        return None
    share = price / salary
    if share >= 1:
        return f"≈ {_short(share)} мес. зарплаты"
    pct = share * 100
    pct_text = f"{int(_round(pct))}% зарплаты" if pct >= 1 else "меньше 1% зарплаты"
    days = share * WORK_DAYS_PER_MONTH
    if days < 1:
        hours = work_hours(price, salary / (WORK_DAYS_PER_MONTH * HOURS_PER_DAY))
        return f"{hours} · {pct_text}"
    d = _short(days)
    if "," in d:
        unit = "рабочего дня"
    else:
        unit = plural(int(d), "рабочий день", "рабочих дня", "рабочих дней")
    return f"≈ {d} {unit} · {pct_text}"


def work_cost(price: float | None, user: User) -> str | None:
    """Цена вещи во времени работы: по зарплате, если она указана, иначе по ставке."""
    if user.monthly_salary:
        return salary_cost(price, user.monthly_salary)
    return work_hours(price, user.hourly_rate)


def income_human(user: User) -> str:
    if user.monthly_salary:
        return f"зарплата {money(user.monthly_salary, user.currency)}/мес"
    if user.hourly_rate:
        return f"ставка {money(user.hourly_rate, user.currency)}/ч"
    return "не указан"


def birthday_human(birthday: str | None) -> str:
    if not birthday:
        return "не указан"
    month, day = birthday_month_day(birthday)
    return f"{day} {MONTHS[month - 1]}"


def title_html(item: Item) -> str:
    title = escape(item.title)
    if item.url:
        return f'<a href="{escape(item.url, quote=True)}">{title}</a>'
    return title


def item_line(item: Item, currency: str) -> str:
    parts = [f"{PRIORITY_MARK.get(item.priority, '')} {title_html(item)}"]
    if item.price is not None:
        parts.append(money(item.price, currency))
    if item.category:
        parts.append(f"<i>{escape(item.category)}</i>")
    if item.photo_id:
        parts[0] += " 📷"
    return " — ".join(parts[:2]) + ("".join(f" · {p}" for p in parts[2:]))


def _fit(lines: list[str], footer: str = "") -> str:
    out, size = [], len(footer)
    for i, line in enumerate(lines):
        if size + len(line) + 1 > MAX_TEXT:
            out.append(f"… и ещё {len(lines) - i}")
            break
        out.append(line)
        size += len(line) + 1
    return "\n".join(out) + footer


def total_line(items: list[Item], currency: str) -> str:
    priced = [i.price for i in items if i.price is not None]
    count = f"{len(items)} {plural(len(items), 'вещь', 'вещи', 'вещей')}"
    if not priced:
        return count
    return f"{count}, всего {money(sum(priced), currency)}"


def list_text(items: list[Item], list_name: str, user: User) -> str:
    head = f"{LIST_ICON[list_name]} <b>{LIST_NAME[list_name]}</b>"
    if not items:
        hint = (
            "Здесь будут вещи, которые хочется. Друзья увидят этот список."
            if list_name == "wish"
            else "Здесь будут вещи, которые действительно нужны. Этот список видишь только ты."
        )
        return f"{head}\n\nПока пусто. {hint}\nДобавить: /add"
    lines = [f"{n}. {item_line(i, user.currency)}" for n, i in enumerate(items, start=1)]
    footer = f"\n\n{total_line(items, user.currency)}\nНажми на номер, чтобы открыть вещь."
    return f"{head}\n\n" + _fit(lines, footer)


def item_card(item: Item, user: User, counts: tuple[int, int]) -> str:
    lines = [f"<b>{escape(item.title)}</b>"]
    if item.price is not None:
        price = money(item.price, user.currency)
        hours = work_cost(item.price, user)
        lines.append(f"💰 {price}" + (f" ({hours})" if hours else ""))
    if item.url:
        lines.append(f'🔗 <a href="{escape(item.url, quote=True)}">ссылка</a>')
    if item.category:
        lines.append(f"🏷 {escape(item.category)}")
    lines.append(f"{PRIORITY_MARK[item.priority]} Приоритет: {PRIORITY_NAME[item.priority].lower()}")
    if item.status == "active":
        lines.append(f"{LIST_ICON[item.list]} Список: {LIST_NAME[item.list]}")
    else:
        lines.append("📦 В архиве: " + ("куплено" if item.status == "bought" else "подарили"))
    buy, dont = counts
    if buy or dont:
        lines.append(f"📝 Вопросы: {buy} за покупку · {dont} против")
    return "\n".join(lines)


def draft_text(draft: dict, user: User) -> str:
    lines = ["<b>Новая вещь</b>", f"Название: {escape(draft['title'])}"]
    if draft.get("price") is not None:
        price = money(draft["price"], user.currency)
        hours = work_cost(draft["price"], user)
        lines.append(f"Цена: {price}" + (f" ({hours})" if hours else ""))
    if draft.get("url"):
        lines.append(f"Ссылка: {escape(draft['url'])}")
    if draft.get("photo_id"):
        lines.append("Фото: есть")
    if draft.get("category"):
        lines.append(f"Категория: {escape(draft['category'])}")
    lines.append(f"Приоритет: {PRIORITY_NAME[draft.get('priority', 2)].lower()}")
    lines.append(
        "\nМожно дополнить кнопками ниже. Потом выбери: сразу в список"
        " или пройти вопросы «нужно или хочется»."
    )
    return "\n".join(lines)


def verdict_summary(results: list[tuple[str, str, str]]) -> str:
    """results: (вопрос, ответ, 'buy'|'dont')."""
    buy = [r for r in results if r[2] == "buy"]
    dont = [r for r in results if r[2] == "dont"]
    lines = [f"<b>Итог: {len(buy)} за покупку · {len(dont)} против</b>"]
    if buy:
        lines.append("\n✅ <b>За:</b>")
        lines += [f"• {escape(q)} — {escape(a)}" for q, a, _ in buy]
    if dont:
        lines.append("\n⛔️ <b>Против:</b>")
        lines += [f"• {escape(q)} — {escape(a)}" for q, a, _ in dont]
    if not results:
        lines.append("Все вопросы пропущены.")
    elif len(buy) > len(dont):
        lines.append("\nПохоже, это <b>нужно</b>.")
    elif len(dont) > len(buy):
        lines.append("\nПохоже, это скорее <b>хочется</b>.")
    else:
        lines.append("\nПоровну. Решать тебе.")
    lines.append("\nКуда положить?")
    return _fit(lines)


def friend_wishlist_text(friend: User, items: list[Item]) -> str:
    head = f"🎁 <b>Wishlist: {escape(friend.name)}</b>"
    if friend.birthday:
        head += f"\n🎂 {birthday_human(friend.birthday)}"
    if not items:
        return f"{head}\n\nСписок пока пуст."
    lines = [f"{n}. {item_line(i, friend.currency)}" for n, i in enumerate(items, start=1)]
    return f"{head}\n\n" + _fit(lines)


def share_text(user: User, items: list[Item]) -> str:
    head = f"🎁 <b>Мой wishlist — {escape(user.name)}</b>"
    if user.birthday:
        head += f"\n🎂 День рождения: {birthday_human(user.birthday)}"
    if not items:
        body = "Пока пусто, но скоро что-нибудь появится."
    else:
        lines = [f"{n}. {item_line(i, user.currency)}" for n, i in enumerate(items, start=1)]
        body = _fit(lines)
    return f"{head}\n\n{body}\n\nКод друга: <code>{user.friend_code}</code>"


def archive_text(items: list[Item], user: User) -> str:
    if not items:
        return "📦 <b>Архив</b>\n\nПока пусто. Сюда попадают вещи с отметкой «Куплено» или «Подарили»."
    bought = [i for i in items if i.status == "bought"]
    gifted = [i for i in items if i.status == "gifted"]
    spent = sum(i.price for i in bought if i.price is not None)
    lines = []
    for n, i in enumerate(items, start=1):
        mark = "🛒" if i.status == "bought" else "🎁"
        when = (i.closed_at or "")[:10]
        d = f"{when[8:10]}.{when[5:7]}.{when[:4]}" if when else ""
        price = f" — {money(i.price, user.currency)}" if i.price is not None else ""
        lines.append(f"{n}. {mark} {escape(i.title)}{price} <i>{d}</i>")
    footer = (
        f"\n\n🛒 Куплено: {len(bought)}, потрачено {money(spent, user.currency)}"
        f"\n🎁 Подарили: {len(gifted)}"
    )
    return "📦 <b>Архив</b>\n\n" + _fit(lines, footer)


def birthday_notice_text(friend: User, days: int, items: list[Item]) -> str:
    if days == 0:
        when = "сегодня"
    elif days == 1:
        when = "завтра"
    else:
        when = f"через {days} {plural(days, 'день', 'дня', 'дней')}"
    head = f"🎂 У <b>{escape(friend.name)}</b> день рождения {when} ({birthday_human(friend.birthday)})."
    if not items:
        return head + "\n\nWishlist пока пуст — можно спросить, что подарить."
    lines = [f"{n}. {item_line(i, friend.currency)}" for n, i in enumerate(items, start=1)]
    return head + "\n\n🎁 <b>Wishlist:</b>\n" + _fit(lines)


MAX_REMIND_DAYS = 90


def remind_human(days: int) -> str:
    named = {0: "в сам день", 1: "за день", 7: "за неделю", 30: "за месяц"}
    return named.get(days) or f"за {days} {plural(days, 'день', 'дня', 'дней')}"


def profile_text(user: User) -> str:
    remind = remind_human(user.remind_days_before)
    return (
        "⚙️ <b>Настройки</b>\n\n"
        f"Имя: {escape(user.name)}\n"
        f"День рождения: {birthday_human(user.birthday)}\n"
        f"Валюта: {user.currency} ({CURRENCY_SYMBOLS.get(user.currency, user.currency)})\n"
        f"Доход: {income_human(user)}\n"
        f"Напоминать о ДР друзей: {remind}"
    )
