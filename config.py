import os
from datetime import date, datetime
from dotenv import load_dotenv

load_dotenv()


def _parse_int(value: str, default: int = 0) -> int:
    try:
        return int(value.strip())
    except (TypeError, ValueError, AttributeError):
        return default


def _parse_admin_ids(raw: str) -> list[int]:
    ids = []
    seen = set()
    for part in (raw or "").split(","):
        part = part.strip()
        if not part:
            continue
        try:
            uid = int(part)
        except ValueError:
            continue
        if uid not in seen:
            seen.add(uid)
            ids.append(uid)
    return ids


def parse_target_date(raw: str) -> date:
    try:
        return datetime.strptime((raw or "").strip(), "%Y-%m-%d").date()
    except ValueError:
        return date(2026, 6, 2)


API_ID = _parse_int(os.getenv("API_ID", "0"), 0)
API_HASH = os.getenv("API_HASH", "")
BOT_TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_IDS = _parse_admin_ids(os.getenv("ADMIN_IDS", ""))
TARGET_DATE = os.getenv("TARGET_DATE", "2026-06-02")
