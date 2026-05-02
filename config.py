from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o")
PENDING_OUTPUT_DIR = Path(os.getenv("PENDING_OUTPUT_DIR", "output/pending"))
DEFAULT_ENTERED_BY = os.getenv("DEFAULT_ENTERED_BY", "Eric Robles")
DEFAULT_TELEGRAM_USER_ID = os.getenv("DEFAULT_TELEGRAM_USER_ID", "987654321")

# Telegram bot settings
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
AUTHORIZED_TELEGRAM_USERS_RAW = os.getenv("AUTHORIZED_TELEGRAM_USERS", "").strip()
TELEGRAM_DOWNLOAD_DIR = Path(os.getenv("TELEGRAM_DOWNLOAD_DIR", "input/telegram"))


def parse_authorized_telegram_users(raw: str | None = None) -> dict[str, str]:
    """
    Parses AUTHORIZED_TELEGRAM_USERS in this format:
    987654321:Eric Robles,123456789:Hermine Xhauflair
    """
    raw_value = (raw if raw is not None else AUTHORIZED_TELEGRAM_USERS_RAW).strip()
    users: dict[str, str] = {}
    if not raw_value:
        return users

    for item in raw_value.split(","):
        item = item.strip()
        if not item or ":" not in item:
            continue
        user_id, entered_by = item.split(":", 1)
        user_id = user_id.strip()
        entered_by = entered_by.strip()
        if user_id and entered_by:
            users[user_id] = entered_by
    return users
