import asyncio
import logging
from datetime import datetime

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.types import BotCommand
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from bot.config import load_config
from bot.db import Database
from bot.handlers import add_item, friends, items, nav, settings, start
from bot.handlers.common import UserMiddleware
from bot.scheduler import CHECK_INTERVAL_MINUTES, birthday_job

COMMANDS = [
    BotCommand(command="add", description="Добавить вещь"),
    BotCommand(command="wishlist", description="Хочу (видят друзья)"),
    BotCommand(command="musthave", description="Нужно (видишь только ты)"),
    BotCommand(command="friends", description="Друзья и их wishlist"),
    BotCommand(command="share", description="Поделиться wishlist"),
    BotCommand(command="archive", description="Купленное и подаренное"),
    BotCommand(command="settings", description="Настройки и вопросы"),
    BotCommand(command="help", description="Как пользоваться"),
]


def build_dispatcher(db: Database | None = None, default_currency: str = "KZT") -> Dispatcher:
    dp = Dispatcher()
    if db is not None:
        dp["db"] = db
    dp["default_currency"] = default_currency
    dp.message.outer_middleware(UserMiddleware())
    dp.callback_query.outer_middleware(UserMiddleware())
    # Порядок важен: /start и меню раньше всего, чтобы прерывать любой ввод;
    # add_item ловит обычный текст как название вещи, fallback — последним.
    routers = [
        start.build_router(),
        nav.build_router(),
        settings.build_router(),
        friends.build_router(),
        items.build_router(),
        add_item.build_router(),
        nav.build_fallback(),
    ]
    for router in routers:
        # Роутеры живут на уровне модулей; отвязываем, чтобы диспетчер можно было
        # собрать повторно (в тестах).
        router._parent_router = None
        dp.include_router(router)
    return dp


async def main() -> None:
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("apscheduler").setLevel(logging.WARNING)
    config = load_config()
    db = Database(config.db_path)
    await db.connect()
    bot = Bot(
        token=config.bot_token,
        default=DefaultBotProperties(parse_mode="HTML", link_preview_is_disabled=True),
    )
    dp = build_dispatcher(db, config.default_currency)
    await bot.set_my_commands(COMMANDS)

    scheduler = AsyncIOScheduler()
    scheduler.add_job(
        birthday_job,
        "interval",
        minutes=CHECK_INTERVAL_MINUTES,
        args=[bot, db, config.timezone],
        next_run_time=datetime.now(),  # первая проверка сразу при запуске
        max_instances=1,
        coalesce=True,
    )
    scheduler.start()
    try:
        await dp.start_polling(bot)
    finally:
        scheduler.shutdown(wait=False)
        await db.close()


if __name__ == "__main__":
    asyncio.run(main())
