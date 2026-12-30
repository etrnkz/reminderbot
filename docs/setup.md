# Setup

## Requirements

- Python 3.10+
- Telegram `API_ID`, `API_HASH`, and `BOT_TOKEN`

## Install

```bash
pip install -r requirements.txt
cp .env.example .env
```

Fill in `.env`:

| Variable | Description |
| --- | --- |
| `API_ID` | Telegram API ID from my.telegram.org |
| `API_HASH` | Telegram API hash from my.telegram.org |
| `BOT_TOKEN` | Bot token from @BotFather |
| `ADMIN_IDS` | Comma-separated Telegram user IDs allowed to run admin commands |
| `TARGET_DATE` | Countdown target date (`YYYY-MM-DD`, default `2026-06-02`) |

## Run

```bash
python main.py
```

## Tests

```bash
pytest -v
```
