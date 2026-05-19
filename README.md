# Palawan Finance — AI Receipt Backend (`ai_extraction_v2`)

This repo is the Python backend that turns one receipt / invoice / proof of payment / bank or card or wallet or gateway screenshot / funding receipt into Excel-compatible JSON that the Palawan Finance Tracker workbook imports into `Expense_Form` + `Payment_Details`.

It runs **review-first**: nothing is written directly to the workbook ledgers. Output lands in `AI_Staging/`, and the user (or a future VBA review macro) decides what to commit.

## Pipeline at a glance

```text
Telegram receipt photo / PDF
    -> Python backend (Telegram bot or CLI)
    -> OpenAI vision extraction (ai_extraction_v2 schema)
    -> AI_Staging/Pending/<doc_id>.json      <- consumed by Excel
    -> AI_Staging/json/<doc_id>.json         <- canonical v2 record
    -> AI_Staging/raw_text/<doc_id>.txt      <- audit trail
    -> Open Excel -> click Import Pending AI Receipts
    -> Review Expense_Form + Payment_Details -> Submit Expense
```

## Install

1. Install Python 3.10+.
2. Open Command Prompt in this folder.
3. Run:

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
```

4. Open `.env` and set at least:

```env
OPENAI_API_KEY=sk-your-api-key-here
TELEGRAM_BOT_TOKEN=your_telegram_bot_token_here
AUTHORIZED_TELEGRAM_USERS=<your_telegram_user_id>:Eric Robles
```

The official OpenAI Python SDK supports Python 3.9+ and provides access to the OpenAI REST API. Use `/whoami` with your running bot to discover your Telegram user ID.

## The `AI_Staging/` tree

The backend writes everything under `AI_Staging/` (created automatically on first run, under the repo root unless `AI_ROOT` is overridden in `.env`).

| Folder | Purpose |
|---|---|
| `AI_Staging/Pending/<doc_id>.json` | Legacy flat JSON shape consumed by Excel `Import_Pending_AI_Receipts` macro |
| `AI_Staging/Review/` | Manually-moved items pending reviewer decision |
| `AI_Staging/Archive/` | Reviewer-approved or completed items |
| `AI_Staging/Error/` | Parse / ingest failures with error context |
| `AI_Staging/json/<doc_id>.json` | Canonical `ai_extraction_v2` record (typed, full schema) |
| `AI_Staging/raw_text/<doc_id>.txt` | OCR text dump per document — audit trail |
| `AI_Staging/extraction_results.json` | Aggregated batch payload |
| `AI_Staging/extraction_results.csv` | Excel-friendly review CSV |
| `AI_Staging/review_required.json` | Records flagged `needs_manual_review = true` |
| `AI_Staging/processing_log.txt` | Human-readable run log |

**These folders, plus `Receipts_Attachments/`, `input/`, and `output/`, are gitignored.** Real receipts, OCR raw text, and runtime JSON never enter version control.

## Telegram bot workflow (primary path)

This backend ships a working Telegram bot. The end-user flow is:

1. **Send** a receipt photo, screenshot, or PDF to the bot from an authorized Telegram account.
2. **The bot processes** the file: classifies the document type, extracts fields with OpenAI vision, normalizes vendor + payment method, and writes the Pending JSON.
3. **Open Excel** and click the **Import Pending AI Receipts** button.
4. **Review** the auto-filled `Expense_Form` and `Payment_Details`. Low-confidence cells are highlighted; reviewer notes appear in the `Remarks` field.
5. **Submit Expense** once verified.

Run the bot locally:

```bat
python telegram_bot.py
```

**File-type tip:** send receipt photos as *File / Document* in Telegram when possible — Telegram compresses *Photo* uploads, and compressed JPEGs hurt OCR accuracy.

## CLI usage (testing / batch)

Single file, mock mode (no API key needed):

```bat
python main.py "Receipts_Attachments\your_receipt.jpg" --mock
```

Single file, real OpenAI extraction:

```bat
python main.py "Receipts_Attachments\your_receipt.jpg" --use-openai
```

Batch mode — process every supported file in `Receipts_Attachments/`:

```bat
python main.py --batch --use-openai
```

Force mock mode even with an API key configured:

```bat
python main.py --batch --mock
```

Truncate the processing log before the run:

```bat
python main.py --batch --fresh-log
```

| Flag | Meaning |
|---|---|
| `--batch` | Walk `Receipts_Attachments/` and process every supported file |
| `--mock` | Force the offline filename-only extractor (no OpenAI calls) |
| `--use-openai` | Use OpenAI vision (requires `OPENAI_API_KEY`); default is mock when no key is configured |
| `--fresh-log` | Truncate `AI_Staging/processing_log.txt` before this run |
| `--folder <path>` | Override the source folder for batch mode |
| `--entered-by <name>` | Legacy override for the workbook's *Entered By* field |

## Smarter OCR improvements (Phase 2)

This backend is rule-aware and review-first. The notable behaviors:

- **Document-type guidance.** The extraction prompt branches on `document_type` (card terminal slip, official receipt / sales invoice, bank transfer, mobile wallet, payment gateway, funding receipt, etc.) and emphasizes the fields that matter for each type — e.g. on card slips it prioritizes Reference No. over Transaction No., extracts terminal/merchant IDs, and looks for `CARD NO. xxxx` for the last 4 digits.
- **Vendor vs Payee / Merchant.** The cleaned brand goes into `vendor` for dashboard grouping; the full as-printed receipt name goes into `payee_merchant` so the audit trail is never lost.
- **Conservative vendor normalization.** Curated `services/vendor_aliases.json` with **exact aliases**, **safe location-suffix removal**, and **conservative branch patterns**. Examples:
  - `Llaollao` → `Llallao`
  - `Jollibee SM Puerto Princesa` → `Jollibee`
  - `Mercury Drug Puerto Princesa` → `Mercury Drug`
  - Unknown small vendors (`Juan Dela Cruz Boat Rental`, `Barangay Store ni Ana`, etc.) are **preserved verbatim**.
- **MEAE category suggestions.** Only the 8 canonical workbook categories are ever suggested: *Frais de voyages, Frais de séjour, Frais de personnel, Dépenses administratives, Dépenses logistiques, Dépenses scientifiques / techniques, Gestion de site, Autres charges éventuelles*. Nothing invented.
- **Human-readable AI notes.** When the model is uncertain (low confidence, missing required field, suppressed wallet name on a Card payment, vendor normalized away from the raw OCR), a plain-English note explaining *why* lands in the `Remarks` field for the Excel reviewer.
- **Exact identifier preservation.** Reference numbers, invoice numbers, card last 4, terminal IDs, merchant IDs, approval codes, and account numbers are kept as **strings** end-to-end. No scientific notation, no leading-zero loss.
- **Context-aware payment providers.** Maya / GCash / PayPal / Dragonpay are not blindly written into `vendor`. A card terminal slip with stray wallet noise in the OCR (e.g. a *"Maya"* logo on a Card payment) clears the wallet name and adds a reviewer note instead of polluting the payment record.
- **Duplicate detection** (signature based on file hash + vendor + date + amount + reference). Possible duplicates are flagged for the reviewer; nothing is auto-rejected.

## Known limitations

The following are explicitly **planned but not implemented yet**:

- **`/accept_duplicate` flow.** Detection is wired (`review.possible_duplicate` is set on the record), but the Telegram-side `/accept_duplicate <short_id>` / `/cancel_duplicate <short_id>` commands and the Yellow-review-on-accept behavior on the Excel side are not yet implemented. For now, possible duplicates show up as warnings in `review_required.json` and the reviewer decides manually.
- **Image quality checks.** Blur / low-light / heavy-crop / over-compressed Telegram-photo detection is not yet implemented. Tip: send receipts as *File* not *Photo* when possible.
- **Vendor normalization is a curated rules set, not a complete Philippine vendor database.** The alias file is intentionally small and high-signal — we will not try to maintain an exhaustive list of every store and small business in the country. New aliases are added by hand as patterns emerge.
- **Fuzzy vendor matching is disabled.** Only exact-alias + safe-location-suffix + conservative-branch-pattern rules fire. A high-threshold fuzzy fallback with Yellow-review flagging may be added later.

## Admin note — Excel `AI_Import_Settings`

The Excel `AI_Import_Settings` sheet should point its Pending / Review / Archive / Error folders at the matching subfolders under this repo's `AI_Staging/`:

```text
Pending  ->  <repo>/AI_Staging/Pending
Review   ->  <repo>/AI_Staging/Review
Archive  ->  <repo>/AI_Staging/Archive
Error    ->  <repo>/AI_Staging/Error
```

If you previously pointed Excel at `output/pending` (the v1 path), update those four settings once. To keep the old path, set `AI_STAGING_DIR=<old/path>` in `.env`.

## Hard guarantees

- Source attachments in `Receipts_Attachments/` are **never** moved, renamed, or deleted by this backend.
- Production workbook tables (`tblTransactions`, `tblFunding`) are **never** written by this backend.
- Missing fields are left blank, never invented. Low-confidence extractions are flagged via `review.needs_manual_review = true`.
- File ingestion failures land in `review_required.json` with the error attached; the rest of the batch keeps running.
- API keys, Telegram tokens, and authorized user IDs live only in `.env`. The repo's `.gitignore` covers every `.env*` variant.

## Useful files for contributors

| File | What lives there |
|---|---|
| `prompts/receipt_extraction_prompt.txt` | The OpenAI extraction prompt (document-type emphasis rules) |
| `services/schema_v2.py` | Pydantic models for the `ai_extraction_v2` record |
| `services/classifier.py` | Heuristic document-type classifier |
| `services/pipeline.py` | Orchestrator: file -> ExtractionRecord -> normalize -> classify -> de-dupe -> review-finalize |
| `services/staging.py` | All disk writers (per-file v2 JSON, legacy Pending JSON, CSV, aggregate, raw_text, log) |
| `services/normalizers.py` | Payment-method / funding-source / MEAE suggestion logic |
| `services/vendor_aliases.json` | Curated vendor alias / branch / suffix table |
| `services/duplicates.py` | Signature-based duplicate detection (no auto-reject) |
| `services/parsers.py` | Non-destructive date / amount parsers |
| `services/mock_extractor.py` | Offline filename-only mock for tests without an API key |
| `config.py` | Workbook list mirrors, `AI_Staging` paths, required-field policy |
