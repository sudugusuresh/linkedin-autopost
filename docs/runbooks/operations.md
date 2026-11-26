# Runbook: day-to-day operations

## Weekly rhythm
| When (IST) | What happens | Your action |
|---|---|---|
| Sun 18:00 | tech_news draft arrives in Telegram | Review → Approve (goes live 21:00) / Edit / Reject |
| Wed 18:00 | ai_hacks draft arrives | same |
| Fri 18:00 | smb_ai_tools draft arrives | same |
| Daily 09:00 | token check | Only messages you when the LinkedIn token expires within 7 days |

`/status` in Telegram shows pending and scheduled drafts, next slots and token expiry.

## Common situations
| Situation | Do this |
|---|---|
| Draft is weak | ❌ Reject, then `/draft <track> <topic>` |
| Text needs a tweak | ✏️ Edit, send the full new text; the bot re-validates and re-sends the preview |
| Image is off | 🔁 Redo image |
| Changed your mind after approving | ❌ Cancel post before the slot, or ⚡ Post now |
| "⚠️ Draft run failed" | `journalctl -u autopost-draft@<track> -n 100`; common causes: Anthropic credits, research found nothing fresh (try `/draft <track> <topic>`) |
| `TokenExpired` / 401 | [token-renewal.md](token-renewal.md) |
| LinkedIn version error | bump `linkedin.version` in config.yaml (current YYYYMM), pull, restart bot |
| Emoji are boxes | `sudo apt install fonts-noto-color-emoji && fc-cache -f` |
| Chromium crash / OOM | t3.medium or check the 2 GB swap |
| Telegram "Conflict" in bot log | another bot process is polling the same token; stop the other one |
| Pause one track | `sudo systemctl stop autopost-draft-<track>.timer` |
| Pause everything | stop all timers; leave the bot running only if scheduled posts should still go out |

## Health checks
```bash
systemctl list-timers | grep autopost
systemctl status autopost-bot
journalctl -u autopost-bot --since "1 day ago"
sudo -u autopost env AUTOPOST_ENV=aws /opt/autopost/.venv/bin/python /opt/autopost/scripts/check_connections.py
```

## Costs
Each draft is roughly $1-2 of Anthropic usage (Opus 5.5, web search + fetch). Three a week,
plus on-demand drafts and image redos. Set a monthly spend limit in the Anthropic console
and an AWS Budget alert.
