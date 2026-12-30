# reminderbot

Telegram study reminder bot built with Hydrogram, `edge-tts`, and SQLite.

[Setup](./docs/setup.md) · [Commands](./docs/commands.md)

## Features

- **Voice Reminders**: Generates MP3 voice notes via `edge-tts` and sends them to groups and subscribed members.
- **Scheduled Posting**: Configurable daily frequency (`1–24x/day`) until a target date with automatic countdown tracking.
- **Group Mentions**: Mentions non-bot group members and pins reminder messages when permitted.
- **DM Controls**: Admins can set a default group and trigger reminders or broadcasts from private chat.
- **SQLite Storage**: Tracks users, groups, active schedules, and admin preferences locally.

> **Note**: Default phrases in `voice.py` use blunt/profane roast-style humor. Customize `REMINDER_PHRASES` before deploying to public groups.
