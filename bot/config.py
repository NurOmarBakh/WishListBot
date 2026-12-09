import os
from dataclasses import dataclass

from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Config:
    bot_token: str
    db_path: str = "wishlist.db"
    # Часовой пояс, по которому бот считает «сегодня» для дней рождения.
    timezone: str = "Asia/Almaty"
    # Валюта, если пользователь пропустил выбор при первом запуске.
    default_currency: str = "KZT"


def load_config() -> Config:
    token = os.getenv("BOT_TOKEN", "").strip()
    if not token or token.startswith("сюда_"):
        raise RuntimeError(
            "BOT_TOKEN не задан. Скопируйте .env.example в .env и вставьте токен от @BotFather."
        )
    return Config(
        bot_token=token,
        db_path=os.getenv("DB_PATH", "wishlist.db"),
        timezone=os.getenv("TIMEZONE", "Asia/Almaty"),
        default_currency=os.getenv("DEFAULT_CURRENCY", "KZT").upper(),
    )
