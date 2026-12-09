from __future__ import annotations

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)

from bot.db import Item, Question, User
from bot.formatting import CURRENCY_CHOICES, CURRENCY_SYMBOLS, LIST_NAME

BTN_ADD = "➕ Добавить"
BTN_WISH = "💫 Wishlist"
BTN_MUST = "✅ Must-have"
BTN_FRIENDS = "👥 Друзья"
BTN_SHARE = "📤 Поделиться"
BTN_ARCHIVE = "📦 Архив"
BTN_SETTINGS = "⚙️ Настройки"
MENU_BUTTONS = {BTN_ADD, BTN_WISH, BTN_MUST, BTN_FRIENDS, BTN_SHARE, BTN_ARCHIVE, BTN_SETTINGS}


def btn(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def kb(*rows: list[InlineKeyboardButton]) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[r for r in rows if r])


def main_menu() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_ADD)],
            [KeyboardButton(text=BTN_WISH), KeyboardButton(text=BTN_MUST)],
            [KeyboardButton(text=BTN_FRIENDS), KeyboardButton(text=BTN_SHARE)],
            [KeyboardButton(text=BTN_ARCHIVE), KeyboardButton(text=BTN_SETTINGS)],
        ],
        resize_keyboard=True,
    )


def skip(data: str, text: str = "Пропустить") -> InlineKeyboardMarkup:
    return kb([btn(text, data)])


def name_choice(first_name: str | None) -> InlineKeyboardMarkup | None:
    if not first_name:
        return None
    return kb([btn(f"Оставить «{first_name[:30]}»", "ob:name")])


def currency_choice(prefix: str, with_skip: bool) -> InlineKeyboardMarkup:
    buttons = [btn(f"{CURRENCY_SYMBOLS[c]} {c}", f"{prefix}:{c}") for c in CURRENCY_CHOICES]
    rows = [buttons[i : i + 3] for i in range(0, len(buttons), 3)]
    if with_skip:
        rows.append([btn("Пропустить", f"{prefix}:skip")])
    return kb(*rows)


def draft_keyboard(draft: dict) -> InlineKeyboardMarkup:
    def mark(field: str, label: str) -> str:
        return ("✓ " if draft.get(field) else "") + label

    return kb(
        [btn(mark("url", "🔗 Ссылка"), "d:url"), btn(mark("photo_id", "📷 Фото"), "d:photo")],
        [btn(mark("category", "🏷 Категория"), "d:category"), btn("⚡ Приоритет", "d:priority")],
        [btn("📝 Пройти вопросы", "d:quiz")],
        [btn("💫 Сразу в Wishlist", "d:save:wish"), btn("✅ Сразу в Must-have", "d:save:must")],
        [btn("✖️ Отмена", "d:cancel")],
    )


def priority_choice(prefix: str) -> InlineKeyboardMarkup:
    return kb(
        [
            btn("🔴 Высокий", f"{prefix}:1"),
            btn("🟡 Средний", f"{prefix}:2"),
            btn("⚪️ Низкий", f"{prefix}:3"),
        ]
    )


def question_keyboard(q: Question) -> InlineKeyboardMarkup:
    return kb(
        [btn(f"✅ {q.buy_answer}", "q:buy"), btn(f"⛔️ {q.dont_answer}", "q:dont")],
        [btn("Пропустить", "q:skip"), btn("Закончить", "q:finish")],
    )


def choose_list() -> InlineKeyboardMarkup:
    return kb(
        [btn("💫 В Wishlist", "d:save:wish"), btn("✅ В Must-have", "d:save:must")],
        [btn("✖️ Не добавлять", "d:cancel")],
    )


def list_keyboard(items: list[Item], list_name: str) -> InlineKeyboardMarkup:
    numbers = [btn(str(n), f"i:open:{i.id}") for n, i in enumerate(items, start=1)][:40]
    rows = [numbers[i : i + 8] for i in range(0, len(numbers), 8)]
    rows.append([btn("➕ Добавить", "menu:add")])
    return kb(*rows)


def item_keyboard(item: Item) -> InlineKeyboardMarkup:
    i = item.id
    if item.status != "active":
        return kb(
            [btn("↩️ Вернуть в список", f"i:restore:{i}"), btn("🗑 Удалить", f"i:del:{i}")],
            [btn("« Архив", "menu:archive")],
        )
    other = "must" if item.list == "wish" else "wish"
    rows = [
        [btn("✏️ Изменить", f"i:edit:{i}"), btn(f"↔️ В {LIST_NAME[other]}", f"i:move:{i}")],
        [btn("🛒 Куплено", f"i:bought:{i}")]
        + ([btn("🎁 Подарили", f"i:gifted:{i}")] if item.list == "wish" else []),
        [btn("🗑 Удалить", f"i:del:{i}"), btn(f"« {LIST_NAME[item.list]}", f"menu:{item.list}")],
    ]
    return kb(*rows)


def edit_keyboard(item_id: int) -> InlineKeyboardMarkup:
    i = item_id
    return kb(
        [btn("Название", f"e:title:{i}"), btn("Цена", f"e:price:{i}")],
        [btn("Ссылка", f"e:url:{i}"), btn("Фото", f"e:photo:{i}")],
        [btn("Категория", f"e:category:{i}"), btn("Приоритет", f"e:priority:{i}")],
        [btn("« Назад", f"i:open:{i}")],
    )


def confirm_delete(item_id: int) -> InlineKeyboardMarkup:
    return kb([btn("Да, удалить", f"i:delok:{item_id}"), btn("Отмена", f"i:open:{item_id}")])


def friends_keyboard(friends: list[tuple[User, bool]]) -> InlineKeyboardMarkup:
    rows = [
        [btn(("🔔 " if sub else "") + f.name[:40], f"f:open:{f.id}")] for f, sub in friends[:50]
    ]
    rows.append([btn("➕ Добавить друга", "f:add"), btn("🔄 Новый код", "f:newcode")])
    return kb(*rows)


def friend_keyboard(friend: User, subscribed: bool, items: list[Item]) -> InlineKeyboardMarkup:
    photos = [
        btn(f"📷 {n}", f"f:photo:{i.id}")
        for n, i in enumerate(items, start=1)
        if i.photo_id
    ][:24]
    rows = [photos[i : i + 6] for i in range(0, len(photos), 6)]
    sub_text = "🔕 Отписаться" if subscribed else "🔔 Сообщать о новых вещах"
    rows.append([btn(sub_text, f"f:sub:{friend.id}")])
    rows.append([btn("❌ Удалить из друзей", f"f:del:{friend.id}"), btn("« Друзья", "menu:friends")])
    return kb(*rows)


def confirm_unfriend(friend_id: int) -> InlineKeyboardMarkup:
    return kb([btn("Да, удалить", f"f:delok:{friend_id}"), btn("Отмена", f"f:open:{friend_id}")])


def share_keyboard(bot_username: str, code: str) -> InlineKeyboardMarkup:
    url = f"https://t.me/{bot_username}?start={code}"
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="🎁 Открыть в боте", url=url)]]
    )


def settings_keyboard() -> InlineKeyboardMarkup:
    return kb(
        [btn("Имя", "s:name"), btn("День рождения", "s:birthday")],
        [btn("Валюта", "s:currency"), btn("💼 Доход", "s:income")],
        [btn("Напоминать о ДР за…", "s:remind")],
        [btn("📝 Вопросы", "qs:list")],
    )


def income_choice(has_income: bool) -> InlineKeyboardMarkup:
    return kb(
        [btn("💼 Зарплата в месяц", "s:monthly_salary"), btn("⏱ Ставка в час", "s:hourly_rate")],
        [btn("🗑 Убрать доход", "s:income:clear")] if has_income else [],
        [btn("« Настройки", "menu:settings")],
    )


def remind_choice() -> InlineKeyboardMarkup:
    return kb(
        [btn("За месяц", "s:remind:30"), btn("За неделю", "s:remind:7"), btn("За день", "s:remind:1")],
        [btn("✏️ Своё", "s:remind:custom")],
        [btn("« Настройки", "menu:settings")],
    )


def questions_keyboard(questions: list[Question]) -> InlineKeyboardMarkup:
    rows = [
        [btn(("✅ " if q.enabled else "⬜ ") + f"{n}. {q.text}"[:60], f"qs:open:{q.id}")]
        for n, q in enumerate(questions, start=1)
    ]
    rows.append([btn("➕ Свой вопрос", "qs:add"), btn("↩️ Сбросить", "qs:reset")])
    rows.append([btn("« Настройки", "menu:settings")])
    return kb(*rows)


def question_card(q: Question) -> InlineKeyboardMarkup:
    i = q.id
    return kb(
        [btn("⬜ Выключить" if q.enabled else "✅ Включить", f"qs:toggle:{i}"), btn("⬆️ Выше", f"qs:up:{i}")],
        [btn("✏️ Текст", f"qs:edit:{i}"), btn("🗑 Удалить", f"qs:del:{i}")],
        [btn("« Вопросы", "qs:list")],
    )


def custom_question_polarity() -> InlineKeyboardMarkup:
    return kb([btn("«Да» — за покупку", "qs:pol:yes"), btn("«Нет» — за покупку", "qs:pol:no")])


def confirm_reset() -> InlineKeyboardMarkup:
    return kb([btn("Да, сбросить", "qs:resetok"), btn("Отмена", "qs:list")])