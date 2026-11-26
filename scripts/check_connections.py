"""Read-only connection checks: LinkedIn userinfo, Telegram getMe/getChat, Anthropic models.

    python scripts/check_connections.py

Posts nothing, sends no Telegram message, uses no Anthropic tokens. Exit code 1 if any
check fails.
"""

from __future__ import annotations

import asyncio
import sys

import anthropic
from telegram import Bot

from autopost.config import load
from autopost.linkedin_api import client_from_config


def main() -> int:
    cfg = load()
    s = cfg.secrets
    ok = True

    print("--- LinkedIn: GET /v2/userinfo")
    try:
        li = client_from_config(cfg)
        info = li.userinfo()
        urn = f"urn:li:person:{info['sub']}"
        print("ok:", info.get("name"), "| URN matches config:", urn == s.linkedin_person_urn)
        print("token expires:", s.linkedin_token_expires_at)
    except Exception as exc:
        ok = False
        print("FAILED:", type(exc).__name__, exc)

    async def tg() -> None:
        async with Bot(s.telegram_bot_token.get_secret_value()) as bot:
            me = await bot.get_me()
            print("ok: bot @" + me.username)
            chat = await bot.get_chat(int(s.telegram_chat_id))
            print("ok: chat", chat.type, chat.first_name or chat.title)

    print("--- Telegram: getMe + getChat")
    try:
        asyncio.run(tg())
    except Exception as exc:
        ok = False
        print("FAILED:", type(exc).__name__, exc)

    print("--- Anthropic: models.retrieve (no tokens billed)")
    try:
        client = anthropic.Anthropic(api_key=s.anthropic_api_key.get_secret_value())
        for model in (cfg.llm.draft_model, cfg.llm.cheap_model):
            print("ok:", client.models.retrieve(model).id)
    except Exception as exc:
        ok = False
        print("FAILED:", type(exc).__name__, str(exc)[:300])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
