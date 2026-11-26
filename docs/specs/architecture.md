# Architecture

```
 systemd timer per track (slot − lead)          Telegram (Suresh's phone)
   └─ autopost-draft@<track>.service                 ▲            │ taps
        python -m autopost.pipeline run --track      │ preview    ▼
          research.py ─ library section + web fetch/search (Claude)
          draft.py    ─ POST_INSTRUCTIONS + research → Draft (+1 repair)
          validate.py ─ structure / length / numbers ↔ fact-check
          render.py   ─ HTML (Claude) → Playwright PNG → layout + vision checks
          storage.py  ─ local folder or S3
          store.py    ─ SQLite drafts (status = pending) ──► send_preview
                                                      │
 autopost-bot.service (always on, long polling) ◄─────┘
   buttons → Store state machine → _publish → linkedin_api.py → LinkedIn REST
   publish loop (60 s) → due scheduled drafts → _publish
```

## Modules (src/autopost/)
| Module | Responsibility |
|---|---|
| config.py | config.yaml + secrets (SSM / .env), paths, tracks, storage patterns |
| secrets.py | SSM SecureString / .env stores |
| content.py | reads POST_INSTRUCTIONS.md sections and the link library |
| schedule.py | slot maths in IST, track-for-now, systemd unit generation |
| llm.py | Anthropic client: streaming, structured outputs, web search/fetch, fallbacks |
| research.py, draft.py, validate.py, render.py | the content pipeline |
| storage.py | artifact persistence: local paths or `s3://` refs, fetch back |
| store.py | SQLite: runs, drafts, topics; publish state machine |
| bot.py | Telegram UI, approval, scheduling, the only `create_post` call |
| linkedin_api.py, li_text.py, oauth_helper.py | LinkedIn API, Little Text Format, OAuth |
| pipeline.py | CLI that ties a run together |

## Draft state machine
```
pending ──Approve+Yes (slot in future)──► scheduled ──slot reached / ⚡ Post now──► approved ──► posted
   │                                          │                                        └──► failed ──Approve──► …
   ├──Approve+Yes (no future slot)──► approved                                       
   └──Reject──► rejected ◄──Cancel post── scheduled
```
`claim_*` methods move states with a guarded UPDATE, so a double tap or a restart can't
publish twice. Dry-run drafts can't leave `pending`.

## External calls
| Service | Calls | Auth |
|---|---|---|
| Anthropic | Messages API (+ web_search / web_fetch server tools), Models API | API key |
| LinkedIn | /v2/userinfo, /rest/images, /rest/posts (`LinkedIn-Version` from config) | OAuth bearer, `w_member_social` |
| Telegram | Bot API long polling, sendPhoto/sendMessage | bot token |
| AWS | SSM GetParameter(s)/PutParameter; S3 Put/GetObject when backend=s3 | instance role |
