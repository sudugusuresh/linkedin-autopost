# src/autopost: module rules

Module map and the draft state machine: docs/specs/architecture.md.

- **Publishing path is frozen.** `LinkedInClient.create_post` is called only in
  `bot._publish`. Any new way to reach `scheduled`/`approved` must come from a Telegram
  button pressed in the configured chat. Store transitions use guarded UPDATEs
  (`claim_for_publish`, `schedule`, `claim_scheduled`); keep it that way so double taps
  and restarts can't double-post.
- **config.py** owns every path and setting. Use `cfg.run_dir(track)`, `cfg.image_name()`,
  `cfg.html_name()`; never build `data/runs/...` paths by hand. New settings get a pydantic
  field with a default, a line in config.yaml, and validation if a bad value would only fail
  mid-run.
- **storage.py**: anything the bot needs later (PNG, HTML) goes through `Storage.persist`
  and is read back with `Storage.fetch`; DB fields may hold `s3://` refs.
- **llm.py**: structured outputs via `strict_json_schema(Model)`; streaming always.
  Web search/fetch tool versions come from config. Don't add `temperature`/`top_p`
  (rejected on current models) or `budget_tokens`.
- **content.py**: POST_INSTRUCTIONS.md and the link library are parsed by `## N.` headings.
  Don't copy their text into prompts.
- **linkedin_api.py**: every /rest call sends `LinkedIn-Version` + `X-Restli-Protocol-Version`;
  401 → `TokenExpired`. No delete functions.
- Logging: never log tokens; use `config.mask()`. httpx/telegram loggers stay at WARNING.
- Times: store tz-aware ISO strings; compare as datetimes, never as strings.
