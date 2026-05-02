from __future__ import annotations

import asyncio
import logging
import sys
from pathlib import Path

from telegram import Update
from telegram.error import NetworkError, TimedOut
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters
from telegram.request import HTTPXRequest

from config import TELEGRAM_BOT_TOKEN, TELEGRAM_DOWNLOAD_DIR, parse_authorized_telegram_users
from main import extract_file
from services.utils import safe_stem

# Keep logs useful, but do not print full Telegram API URLs/tokens.
logging.basicConfig(
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
    level=logging.INFO,
)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("telegram").setLevel(logging.WARNING)
logger = logging.getLogger("palawan_finance_telegram_bot")

SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".pdf"}


def get_authorized_person(update: Update) -> tuple[bool, str | None, str | None, str | None]:
    users = parse_authorized_telegram_users()
    sender = update.effective_user
    if sender is None:
        return False, None, None, None

    telegram_user_id = str(sender.id)
    telegram_username = sender.username
    entered_by = users.get(telegram_user_id)
    return entered_by is not None, entered_by, telegram_user_id, telegram_username


async def safe_reply(update: Update, text: str) -> None:
    """Reply when possible, but never crash the bot if Telegram sendMessage fails."""
    try:
        if update.message is not None:
            await update.message.reply_text(text)
    except (TimedOut, NetworkError) as exc:
        logger.warning("Could not send Telegram reply due to network issue: %s", exc)
    except Exception as exc:
        logger.warning("Could not send Telegram reply: %s", exc)


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    ok, entered_by, telegram_user_id, _ = get_authorized_person(update)
    if not ok:
        await safe_reply(
            update,
            "This Telegram account is not authorized for the Palawan Finance Tracker.\n"
            f"Your Telegram user ID is: {telegram_user_id}\n"
            "Ask the workbook admin to add it to AUTHORIZED_TELEGRAM_USERS.",
        )
        return

    await safe_reply(
        update,
        "Palawan Finance Receipt Bot is ready.\n\n"
        f"Recognized as: {entered_by}\n"
        "Send one receipt photo, screenshot, or PDF invoice.\n"
        "Best quality tip: send receipt photos as File/Document when possible, not compressed Photo.",
    )


async def whoami(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    sender = update.effective_user
    if sender is None:
        await safe_reply(update, "Could not read your Telegram identity.")
        return
    username = f"@{sender.username}" if sender.username else "none"
    await safe_reply(update, f"Telegram identity:\nID: {sender.id}\nUsername: {username}")


async def handle_receipt(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.message is None:
        return

    ok, entered_by, telegram_user_id, telegram_username = get_authorized_person(update)
    if not ok:
        await safe_reply(
            update,
            "Unauthorized sender. This file was not processed.\n"
            f"Your Telegram user ID is: {telegram_user_id}",
        )
        return

    TELEGRAM_DOWNLOAD_DIR.mkdir(parents=True, exist_ok=True)

    tg_file = None
    original_name = None
    suffix = ".jpg"

    try:
        if update.message.document:
            doc = update.message.document
            original_name = doc.file_name or f"telegram_document_{doc.file_unique_id}"
            suffix = Path(original_name).suffix.lower() or ".bin"
            if suffix not in SUPPORTED_EXTENSIONS:
                await safe_reply(update, "Unsupported file type. Please send JPG, PNG, WEBP, or PDF receipts/invoices.")
                return
            tg_file = await doc.get_file()

        elif update.message.photo:
            photo = update.message.photo[-1]
            original_name = f"telegram_photo_{photo.file_unique_id}.jpg"
            suffix = ".jpg"
            tg_file = await photo.get_file()

        else:
            await safe_reply(update, "Please send a receipt photo, screenshot, or PDF invoice.")
            return

        safe_name = safe_stem(Path(original_name)) + suffix
        local_path = TELEGRAM_DOWNLOAD_DIR / safe_name

        logger.info("Receipt received from %s. Downloading file...", entered_by)
        await safe_reply(update, "Receipt received. Processing with AI now... This may take a few seconds.")

        await tg_file.download_to_drive(custom_path=str(local_path))
        logger.info("Downloaded Telegram file to %s", local_path)

        out_path = await asyncio.to_thread(
            extract_file,
            local_path,
            entered_by or "",
            telegram_user_id,
            telegram_username,
        )
        logger.info("Excel-ready JSON created: %s", out_path)
        await safe_reply(
            update,
            "Done. Excel-ready JSON was created.\n\n"
            f"Entered By: {entered_by}\n"
            f"JSON: {out_path.name}\n\n"
            "Open Excel and click: Import Pending AI Receipts.",
        )

    except Exception as exc:
        error_dir = Path("output/error")
        error_dir.mkdir(parents=True, exist_ok=True)
        error_file = error_dir / "last_telegram_error.txt"
        error_file.write_text(str(exc), encoding="utf-8")
        logger.exception("Telegram receipt processing failed")
        await safe_reply(
            update,
            "AI processing failed. The error was saved in output/error/last_telegram_error.txt.\n"
            f"Error: {exc}",
        )


def main() -> int:
    if not TELEGRAM_BOT_TOKEN:
        print("ERROR: TELEGRAM_BOT_TOKEN is missing in .env", file=sys.stderr)
        return 1

    authorized_users = parse_authorized_telegram_users()
    if not authorized_users:
        print("ERROR: AUTHORIZED_TELEGRAM_USERS is missing or invalid in .env", file=sys.stderr)
        print("Example: AUTHORIZED_TELEGRAM_USERS=987654321:Eric Robles", file=sys.stderr)
        return 1

    print("Starting Palawan Finance Telegram bot...")
    print("Authorized users:")
    for user_id, entered_by in authorized_users.items():
        print(f"  {user_id} -> {entered_by}")
    print("Press Ctrl+C to stop.")

    request = HTTPXRequest(
        connection_pool_size=8,
        connect_timeout=60.0,
        read_timeout=120.0,
        write_timeout=120.0,
        pool_timeout=60.0,
    )

    app = Application.builder().token(TELEGRAM_BOT_TOKEN).request(request).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("whoami", whoami))
    app.add_handler(MessageHandler(filters.PHOTO | filters.Document.ALL, handle_receipt))
    app.run_polling(
        allowed_updates=Update.ALL_TYPES,
        drop_pending_updates=False,
        timeout=60,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
