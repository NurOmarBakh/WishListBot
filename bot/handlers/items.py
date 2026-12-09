"""Списки, карточка вещи, изменение, перенос, архив."""
from __future__ import annotations

from html import escape

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot import keyboards as kbs
from bot.db import Database, Item, User
from bot.formatting import LIST_NAME, archive_text, item_card, list_text
from bot.handlers.common import cb_int, respond
from bot.handlers.friends import notify_subscribers
from bot.parsing import normalize_url, parse_price
from bot.states import EditItem

router = Router(name="items")

EDIT_PROMPTS = {
    "title": "Новое название:",
    "price": "Новая цена (или «-», чтобы убрать):",
    "url": "Новая ссылка (или «-», чтобы убрать):",
    "photo": "Пришли новое фото (или «-», чтобы убрать):",
    "category": "Новая категория (или «-», чтобы убрать):",
}


def build_router() -> Router:
    return router


async def show_list(event: Message | CallbackQuery, db: Database, user: User, list_name: str) -> None:
    items = await db.list_items(user.id, list_name)
    markup = kbs.list_keyboard(items, list_name) if items else kbs.kb([kbs.btn("➕ Добавить", "menu:add")])
    await respond(event, list_text(items, list_name, user), markup)


async def show_archive(event: Message | CallbackQuery, db: Database, user: User) -> None:
    items = await db.archive_items(user.id)
    numbers = [kbs.btn(str(n), f"i:open:{i.id}") for n, i in enumerate(items, start=1)][:40]
    rows = [numbers[i : i + 8] for i in range(0, len(numbers), 8)]
    await respond(event, archive_text(items, user), kbs.kb(*rows) if rows else None)


async def _own_item(cb: CallbackQuery, db: Database, user: User, index: int = -1) -> Item | None:
    item = await db.get_item(cb_int(cb, index))
    if item is None or item.user_id != user.id:
        await cb.answer("Вещь не найдена — возможно, её уже удалили.", show_alert=True)
        return None
    return item


async def show_item(event: Message | CallbackQuery, db: Database, user: User, item: Item) -> None:
    text = item_card(item, user, await db.answer_counts(item.id))
    await respond(event, text, kbs.item_keyboard(item), photo=item.photo_id)


@router.callback_query(F.data.startswith("i:open:"))
async def open_item(cb: CallbackQuery, db: Database, user: User, state: FSMContext) -> None:
    item = await _own_item(cb, db, user)
    if item:
        await state.clear()
        await show_item(cb, db, user, item)


@router.callback_query(F.data.startswith("i:move:"))
async def move_item(cb: CallbackQuery, db: Database, user: User, bot: Bot) -> None:
    item = await _own_item(cb, db, user)
    if item is None:
        return
    target = "must" if item.list == "wish" else "wish"
    await db.update_item(item.id, list=target)
    await cb.answer(f"Перенесено в {LIST_NAME[target]}")
    item = await db.get_item(item.id)
    await show_item(cb, db, user, item)
    if target == "wish":
        await notify_subscribers(bot, db, user, item)


@router.callback_query(F.data.regexp(r"^i:(bought|gifted):\d+$"))
async def close_item(cb: CallbackQuery, db: Database, user: User) -> None:
    item = await _own_item(cb, db, user)
    if item is None:
        return
    status = cb.data.split(":")[1]
    await db.close_item(item.id, status)
    await cb.answer("🛒 Отмечено как купленное" if status == "bought" else "🎁 Ура, подарок!")
    await show_list(cb, db, user, item.list)


@router.callback_query(F.data.startswith("i:restore:"))
async def restore_item(cb: CallbackQuery, db: Database, user: User) -> None:
    item = await _own_item(cb, db, user)
    if item is None:
        return
    await db.restore_item(item.id)
    await cb.answer(f"Возвращено в {LIST_NAME[item.list]}")
    await show_item(cb, db, user, await db.get_item(item.id))


@router.callback_query(F.data.startswith("i:del:"))
async def ask_delete(cb: CallbackQuery, db: Database, user: User) -> None:
    item = await _own_item(cb, db, user)
    if item:
        await respond(cb, f"Удалить «{escape(item.title)}» насовсем?", kbs.confirm_delete(item.id))


@router.callback_query(F.data.startswith("i:delok:"))
async def delete_item(cb: CallbackQuery, db: Database, user: User) -> None:
    item = await _own_item(cb, db, user)
    if item is None:
        return
    await db.delete_item(item.id)
    await cb.answer("Удалено")
    if item.status == "active":
        await show_list(cb, db, user, item.list)
    else:
        await show_archive(cb, db, user)


# ---------- изменение ----------

@router.callback_query(F.data.startswith("i:edit:"))
async def edit_menu(cb: CallbackQuery, db: Database, user: User) -> None:
    item = await _own_item(cb, db, user)
    if item:
        await respond(cb, f"Что изменить в «{escape(item.title)}»?", kbs.edit_keyboard(item.id))


@router.callback_query(F.data.startswith("e:priority:"))
async def edit_priority(cb: CallbackQuery, db: Database, user: User) -> None:
    item = await _own_item(cb, db, user)
    if item:
        await respond(cb, "Насколько это важно?", kbs.priority_choice(f"e:prio:{item.id}"))


@router.callback_query(F.data.regexp(r"^e:prio:\d+:[123]$"))
async def set_priority(cb: CallbackQuery, db: Database, user: User) -> None:
    item = await _own_item(cb, db, user, index=2)  # e:prio:<id>:<значение>
    if item is None:
        return
    await db.update_item(item.id, priority=int(cb.data.split(":")[3]))
    await show_item(cb, db, user, await db.get_item(item.id))


@router.callback_query(F.data.regexp(r"^e:(title|price|url|photo|category):\d+$"))
async def ask_value(cb: CallbackQuery, db: Database, user: User, state: FSMContext) -> None:
    item = await _own_item(cb, db, user)
    if item is None:
        return
    field = cb.data.split(":")[1]
    await state.set_state(EditItem.value)
    await state.update_data(edit_item=item.id, edit_field=field)
    await respond(cb, EDIT_PROMPTS[field], kbs.kb([kbs.btn("« Отмена", f"i:open:{item.id}")]))


@router.message(EditItem.value)
async def typed_value(message: Message, db: Database, user: User, state: FSMContext) -> None:
    data = await state.get_data()
    item = await db.get_item(data.get("edit_item", 0))
    field = data.get("edit_field")
    if item is None or item.user_id != user.id:
        await state.clear()
        await message.answer("Вещь не найдена.")
        return
    text = (message.text or "").strip()
    clear = text == "-"
    if field == "photo":
        if message.photo:
            value = message.photo[-1].file_id
        elif clear:
            value = None
        else:
            await message.answer("Пришли фото или «-».")
            return
        await db.update_item(item.id, photo_id=value)
    elif not text:
        await message.answer("Напиши текстом.")
        return
    elif field == "title":
        if clear:
            await message.answer("Название не может быть пустым.")
            return
        await db.update_item(item.id, title=text[:100])
    elif field == "price":
        value = None if clear else parse_price(text)
        if value is None and not clear:
            await message.answer("Не получилось разобрать цену. Пример: <b>12 500</b>.")
            return
        await db.update_item(item.id, price=value)
    elif field == "url":
        value = None if clear else normalize_url(text)
        if value is None and not clear:
            await message.answer("Это не похоже на ссылку.")
            return
        await db.update_item(item.id, url=value)
    elif field == "category":
        await db.update_item(item.id, category=None if clear else text[:30].lower())
    await state.clear()
    await show_item(message, db, user, await db.get_item(item.id))
