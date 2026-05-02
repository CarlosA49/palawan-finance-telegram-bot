# AI Receipt Backend MVP for Excel Finance Tracker

This MVP converts one receipt/invoice image or PDF into an Excel-ready JSON file that your `AI_Import` VBA system can import into `Entry_Form` and `Payment_Details`.

## What this MVP does

```text
Receipt image / PDF
    -> Python script
    -> OpenAI vision extraction
    -> Excel-ready JSON
    -> output/pending
    -> Excel button: Import Pending AI Receipts
```

## Install

1. Install Python 3.10+.
2. Open Command Prompt in this folder.
3. Run:

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

4. Open `.env` and add your OpenAI API key:

```env
OPENAI_API_KEY=sk-your-api-key-here
```

The official OpenAI Python SDK supports Python 3.9+ and provides access to the OpenAI REST API.

## Test without API key first

Put one sample receipt image/PDF in the `input` folder, then run:

```bash
python main.py input\your_receipt.jpg --mock
```

This creates a fake Excel-ready JSON in:

```text
output\pending
```

Copy or point your Excel `AI_Import_Settings` pending folder to this same folder, then click **Import Pending AI Receipts**.

## Run real AI extraction

```bash
python main.py input\your_receipt.jpg --entered-by "Eric Robles"
```

For a PDF:

```bash
python main.py input\invoice.pdf --entered-by "Hermine Xhauflair"
```

PDFs are converted to page images locally before being sent for extraction.

## Important usage notes

- This MVP does not connect to Telegram yet.
- This MVP does not write directly into Excel.
- It only creates JSON files that your existing VBA import system already understands.
- Keep API keys in `.env`, not inside Excel VBA.
- Always review imported data in Excel before clicking Submit Expense.

## Recommended next step after this works

Add Telegram bot ingestion:

```text
Telegram file/photo -> Python backend -> same JSON output -> OneDrive pending folder -> Excel import
```

## Telegram Bot MVP

After adding your Telegram bot token and authorized user IDs to `.env`, install requirements again:

```bat
python -m pip install -r requirements.txt
```

Run the bot locally:

```bat
python telegram_bot.py
```

Then open Telegram and send a receipt photo, screenshot, or PDF to your bot.
The bot will create an Excel-ready JSON file in `output\pending`.
Open Excel and click **Import Pending AI Receipts**.

Recommended `.env` lines:

```text
TELEGRAM_BOT_TOKEN=your_new_secret_bot_token
AUTHORIZED_TELEGRAM_USERS=987654321:Eric Robles
TELEGRAM_DOWNLOAD_DIR=input/telegram
```

Use `/whoami` with your bot to confirm your Telegram user ID.
