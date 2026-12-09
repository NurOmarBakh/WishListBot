"""Добавление вещи: название → цена → черновик → (вопросы) → выбор списка."""
from __future__ import annotations

from html import escape

from aiogram import Bot, F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from bot import keyboards as kbs
from bot.db import Database, User
from bot.formatting import LIST_NAME, draft_text, verdict_summary, work_cost
from bot.handlers.common import respond
from bot.handlers.friends import add_by_code, notify_subscribers
from bot.parsing import normalize_url, parse_friend_code, parse_price
from bot.states import AddItem

router = Router(name="add_item")

TITLE_MAX = 100
CATEGORY_MAX = 30
DRAFT_STATES = StateFilter(
    AddItem.draft, AddItem.url, AddItem.photo, AddItem.category, AddItem.quiz, AddItem.result
)


def build_router() -> Router:
    return router


async def start_add(
    message: Message, state: FSMContext, user: User, title: str | None = None,
    photo_id: str | None = None,
) -> None:
    await state.clear()
    if title:
        await state.update_data(draft={"title": title[:TITLE_MAX], "photo_id": photo_id, "priority": 2})
        await _ask_price(message, state)
        return
    await state.set_state(AddItem.title)
    await state.update_data(draft={"photo_id": photo_id, "priority": 2})
    await message.answer(
        "Что хочешь купить? Напиши название.\n<i>Можно прислать фото с подписью-названием.</i>"
    )


async def _ask_price(message: Message, state: FSMContext) -> None:
    await state.set_state(AddItem.price)
    await message.answer("Сколько стоит? Например: <b>25 000</b> или <b>25к</b>.",
                         reply_markup=kbs.skip("d:noprice", "Не знаю цену"))


async def _draft(state: FSMContext) -> dict:
    return (await state.get_data()).get("draft") or {}


async def _set_draft(state: FSMContext, **fields) -> dict:
    draft = await _draft(state)
    draft.update(fields)
    await state.update_data(draft=draft)
    return draft


async def show_draft(event: Message | CallbackQuery, state: FSMContext, user: User) -> None:
    await state.set_state(AddItem.draft)
    draft = await _draft(state)
    await respond(event, draft_text(draft, user), kbs.draft_keyboard(draft))


# ---------- название и цена ----------

@router.message(AddItem.title, F.photo)
async def title_photo(message: Message, state: FSMContext, user: User) -> None:
    photo_id = message.photo[-1].file_id
    caption = (message.caption or "").strip()
    await _set_draft(state, photo_id=photo_id)
    if caption:
        await _set_draft(state, title=caption[:TITLE_MAX])
        await _ask_price(message, state)
    else:
        await message.answer("Фото есть 👍 Теперь напиши название.")


@router.message(AddItem.title, F.text)
async def typed_title(message: Message, state: FSMContext) -> None:
    title = message.text.strip()
    if not title or title.startswith("/"):
        await message.answer("Напиши название текстом.")
        return
    await _set_draft(state, title=title[:TITLE_MAX])
    await _ask_price(message, state)


@router.message(AddItem.price, F.text)
async def typed_price(message: Message, state: FSMContext, user: User) -> None:
    price = parse_price(message.text)
    if price is None:
        await message.answer("Не получилось разобрать цену. Напиши число, например <b>12 500</b>.",
                             reply_markup=kbs.skip("d:noprice", "Не знаю цену"))
        return
    await _set_draft(state, price=price)
    await show_draft(message, state, user)


@router.callback_query(AddItem.price, F.data == "d:noprice")
async def no_price(cb: CallbackQuery, state: FSMContext, user: User) -> None:
    await _set_draft(state, price=None)
    await show_draft(cb, state, user)


# ---------- необязательные поля ----------

@router.callback_query(AddItem.draft, F.data == "d:url")
async def ask_url(cb: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AddItem.url)
    await respond(cb, "Пришли ссылку на вещь.", kbs.skip("d:back", "« Назад"))


@router.message(AddItem.url, F.text)
async def typed_url(message: Message, state: FSMContext, user: User) -> None:
    url = normalize_url(message.text)
    if url is None:
        await message.answer("Это не похоже на ссылку. Пример: <b>kaspi.kz/shop/...</b>")
        return
    await _set_draft(state, url=url)
    await show_draft(message, state, user)


@router.callback_query(AddItem.draft, F.data == "d:photo")
async def ask_photo(cb: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AddItem.photo)
    await respond(cb, "Пришли фото вещи.", kbs.skip("d:back", "« Назад"))


@router.message(AddItem.photo, F.photo)
async def got_photo(message: Message, state: FSMContext, user: User) -> None:
    await _set_draft(state, photo_id=message.photo[-1].file_id)
    await show_draft(message, state, user)


@router.message(AddItem.photo)
async def not_photo(message: Message) -> None:
    await message.answer("Нужна картинка: пришли фото, не файлом.")


@router.callback_query(AddItem.draft, F.data == "d:category")
async def ask_category(cb: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AddItem.category)
    await respond(cb, "Напиши категорию, например: <i>техника, одежда, дом, хобби</i>.",
                  kbs.skip("d:back", "« Назад"))


@router.message(AddItem.category, F.text)
async def typed_category(message: Message, state: FSMContext, user: User) -> None:
    await _set_draft(state, category=message.text.strip()[:CATEGORY_MAX].lower())
    await show_draft(message, state, user)


@router.callback_query(AddItem.draft, F.data == "d:priority")
async def ask_priority(cb: CallbackQuery) -> None:
    await respond(cb, "Насколько это важно?", kbs.priority_choice("d:prio"))


@router.callback_query(AddItem.draft, F.data.startswith("d:prio:"))
async def set_priority(cb: CallbackQuery, state: FSMContext, user: User) -> None:
    await _set_draft(state, priority=int(cb.data.split(":")[2]))
    await show_draft(cb, state, user)


@router.callback_query(StateFilter(AddItem.url, AddItem.photo, AddItem.category), F.data == "d:back")
async def back_to_draft(cb: CallbackQuery, state: FSMContext, user: User) -> None:
    await show_draft(cb, state, user)


# ---------- вопросы ----------

@router.callback_query(AddItem.draft, F.data == "d:quiz")
async def start_quiz(cb: CallbackQuery, state: FSMContext, db: Database, user: User) -> None:
    questions = await db.list_questions(user.id, enabled_only=True)
    if not questions:
        await state.set_state(AddItem.result)
        await respond(cb, "Все вопросы выключены (⚙️ Настройки → 📝 Вопросы). Куда положить?",
                      kbs.choose_list())
        return
    await state.set_state(AddItem.quiz)
    await state.update_data(q_ids=[q.id for q in questions], q_idx=0, answers={})
    await _show_question(cb, state, db, user)


async def _show_question(cb: CallbackQuery, state: FSMContext, db: Database, user: User) -> None:
    data = await state.get_data()
    ids, idx = data["q_ids"], data["q_idx"]
    q = await db.get_question(ids[idx])
    if q is None:  # вопрос удалили во время анкеты
        await _advance(cb, state, db, user)
        return
    text = f"<b>Вопрос {idx + 1} из {len(ids)}</b>\n\n{escape(q.text)}"
    if q.kind == "work_hours":
        cost = work_cost(data["draft"].get("price"), user)
        if cost:
            text += f"\n\n⏱ {cost}."
        else:
            text += (
                "\n\n<i>Укажи цену и доход (⚙️ Настройки → 💼 Доход: зарплата или ставка),"
                " и бот посчитает сам.</i>"
            )
    await respond(cb, text, kbs.question_keyboard(q))


async def _advance(cb: CallbackQuery, state: FSMContext, db: Database, user: User) -> None:
    data = await state.get_data()
    idx = data["q_idx"] + 1
    if idx >= len(data["q_ids"]):
        await _show_result(cb, state, db)
        return
    await state.update_data(q_idx=idx)
    await _show_question(cb, state, db, user)


@router.callback_query(AddItem.quiz, F.data.in_({"q:buy", "q:dont", "q:skip"}))
async def answer_question(cb: CallbackQuery, state: FSMContext, db: Database, user: User) -> None:
    data = await state.get_data()
    verdict = cb.data.split(":")[1]
    answers = dict(data.get("answers") or {})
    qid = str(data["q_ids"][data["q_idx"]])
    if verdict == "skip":
        answers.pop(qid, None)
    else:
        answers[qid] = verdict
    await state.update_data(answers=answers)
    await _advance(cb, state, db, user)


@router.callback_query(AddItem.quiz, F.data == "q:finish")
async def finish_quiz(cb: CallbackQuery, state: FSMContext, db: Database) -> None:
    await _show_result(cb, state, db)


async def _show_result(cb: CallbackQuery, state: FSMContext, db: Database) -> None:
    await state.set_state(AddItem.result)
    answers = (await state.get_data()).get("answers") or {}
    results = []
    for qid, verdict in answers.items():
        q = await db.get_question(int(qid))
        if q is not None:
            results.append((q.text, q.buy_answer if verdict == "buy" else q.dont_answer, verdict))
    await respond(cb, verdict_summary(results), kbs.choose_list())


# ---------- сохранение ----------

@router.callback_query(StateFilter(AddItem.draft, AddItem.result), F.data.startswith("d:save:"))
async def save_item(
    cb: CallbackQuery, state: FSMContext, db: Database, user: User, bot: Bot
) -> None:
    list_name = cb.data.split(":")[2]
    data = await state.get_data()
    draft = data.get("draft") or {}
    if not draft.get("title"):
        await cb.answer("Черновик потерялся, начни заново: ➕ Добавить", show_alert=True)
        await state.clear()
        return
    item_id = await db.add_item(
        user.id,
        list_name,
        title=draft["title"],
        price=draft.get("price"),
        url=draft.get("url"),
        photo_id=draft.get("photo_id"),
        category=draft.get("category"),
        priority=draft.get("priority", 2),
        answers=data.get("answers") or None,
    )
    await state.clear()
    await respond(
        cb,
        f"Добавлено в <b>{LIST_NAME[list_name]}</b>: {escape(draft['title'])} ✨",
        kbs.kb([kbs.btn("Открыть", f"i:open:{item_id}"),
                kbs.btn(f"« {LIST_NAME[list_name]}", f"menu:{list_name}")],
               [kbs.btn("➕ Ещё вещь", "menu:add")]),
    )
    if list_name == "wish":
        item = await db.get_item(item_id)
        if item:
            await notify_subscribers(bot, db, user, item)


@router.callback_query(DRAFT_STATES, F.data == "d:cancel")
async def cancel(cb: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await respond(cb, "Не добавлено. Если передумаешь: ➕ Добавить")


# ---------- обычный текст вне сценариев ----------

@router.message(StateFilter(None), F.text & ~F.text.startswith("/"))
async def free_text(message: Message, state: FSMContext, user: User, db: Database, bot: Bot) -> None:
    """Текст без команды — это название новой вещи (или код друга)."""
    code = parse_friend_code(message.text, strict=True)
    if code:
        await add_by_code(message, bot, db, user, code)
        return
    await start_add(message, state, user, title=message.text.strip())


@router.message(StateFilter(None), F.photo)
async def free_photo(message: Message, state: FSMContext, user: User) -> None:
    caption = (message.caption or "").strip()
    await start_add(message, state, user, title=caption or None,
                    photo_id=message.photo[-1].file_id)
