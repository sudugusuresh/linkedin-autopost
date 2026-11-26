# ADR-0002: Human approval in Telegram, via long polling (no webhook)

- Status: accepted
- Date: 2026-11-26

## Context
LinkedIn has no draft or preview API for member posts, so approval must happen before we
call it. Suresh wants to review on his phone. A CLI-only review was tried briefly and
rejected: there is no phone preview of the image.

## Decision
A Telegram bot (python-telegram-bot) sends image + text + fact-check with buttons. The bot
uses **long polling** (`run_polling`), only answers the configured chat id, and is the only
production caller of `create_post`. A second confirmation (Yes / Cancel) follows Approve.

## Consequences
- No public endpoint or inbound port; the server only makes outbound HTTPS calls.
- Moving environments needs no URL registration; whoever holds the token and polls gets
  the taps. Only one process may poll a token at a time → use separate dev/prod bots.
- Buttons carry only a draft id, so the bot must share the pipeline's SQLite database.
- Telegram queues updates up to 24 h if the bot is down.

## Alternatives considered
- Webhook (`run_webhook`): needs a public HTTPS URL + open port or load balancer.
- CLI review on the server: no image preview on the phone; rejected by the owner.
- Email approval links: needs a web endpoint and link signing.
