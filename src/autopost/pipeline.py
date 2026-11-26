"""Pipeline CLI.

    python -m autopost.pipeline run --track tech_news [--dry-run] [--topic "..."]
        research -> draft -> validate -> render -> store -> notify Telegram
    python -m autopost.pipeline research --track ai_hacks [--topic "..."]
        research only (writes data/runs/<date>/<track>/research.json)

Tracks come from config.yaml (`tracks:`), one per section of the link library. Without
--track, the track whose draft window is now is used (that's what the timers rely on).
--dry-run skips Telegram and LinkedIn. The pipeline never publishes: publishing only
happens from the Approve button in bot.py (immediately, or at the track's slot).
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from datetime import datetime, timedelta

from autopost.config import AppConfig, load, setup_logging
from autopost.draft import make_draft
from autopost.llm import LLM
from autopost.render import render_image
from autopost.research import run_research
from autopost.schedule import next_slot, track_for_now
from autopost.storage import Storage
from autopost.store import Store

log = logging.getLogger("autopost.pipeline")


def planned_slot(cfg: AppConfig, track: str, now: datetime | None = None) -> datetime | None:
    """The track's publish slot if this draft is being made for it (within the lead window);
    None for an ad-hoc draft on another day, which then publishes as soon as it's approved."""
    now = now or cfg.now()
    tcfg = cfg.track(track)
    slot = next_slot(tcfg, now)
    return slot if slot - now <= timedelta(hours=tcfg.draft_lead_hours + 1) else None


def resolve_track(cfg: AppConfig, track: str | None) -> str:
    if track:
        cfg.track(track)  # validates
        return track
    found = track_for_now(cfg)
    if not found:
        raise SystemExit("No track is scheduled right now; pass --track "
                         f"({', '.join(cfg.tracks)})")
    return found


def run_pipeline(cfg: AppConfig, topic: str | None = None, *, track: str, dry_run: bool = False,
                 notify: bool = True, llm: LLM | None = None,
                 store: Store | None = None) -> int:
    """Returns the new draft id."""
    cfg.secrets.require("anthropic_api_key")
    llm = llm or LLM(cfg)
    store = store or Store(cfg.db_path)
    run_id = store.create_run(f"[{track}] {topic or ''}".strip(), dry_run)
    storage = Storage(cfg)
    out_dir = cfg.run_dir(track)  # storage.run_dir_pattern, local working folder
    try:
        recent = store.recent_topics(cfg.research.avoid_topics_days)
        log.info("[%s] research (avoid %d recent topics)", track, len(recent))
        bundle = run_research(cfg, llm, recent, track, topic_hint=topic, out_dir=out_dir)

        log.info("[%s] draft from %d candidates", track, len(bundle.candidates))
        dres = make_draft(cfg, llm, bundle, recent, topic_hint=topic, out_dir=out_dir,
                          track=track)

        log.info("[%s] render image for %s", track, dres.draft.topic_slug)
        rres = render_image(cfg, llm, dres.draft, out_dir=out_dir)

        # local: refs are the file paths; s3: files are uploaded and refs are s3:// URIs
        refs = storage.persist_all([rres.png_path, rres.html_path, out_dir / "research.json",
                                    out_dir / "draft.json"])
        slot = planned_slot(cfg, track)
        draft_id = store.add_draft(
            run_id=run_id,
            draft=dres.draft.model_dump(mode="json"),
            image_path=refs[rres.png_path.name],
            html_path=refs.get(rres.html_path.name),
            visibility=cfg.post.default_visibility,
            char_count=dres.validation.char_count,
            issues={"validation_errors": dres.validation.errors,
                    "validation_warnings": dres.validation.warnings,
                    "render_errors": rres.check_errors,
                    "vision_issues": rres.vision_issues},
            dry_run=dry_run,
            track=track,
            publish_at=slot.isoformat() if slot else None,
        )
        store.finish_run(run_id, "ok")
        log.info("draft #%d saved (%d chars) -> %s", draft_id, dres.validation.char_count,
                 refs[rres.png_path.name])
    except Exception as exc:
        store.finish_run(run_id, "error", f"{type(exc).__name__}: {exc}")
        if notify and not dry_run:
            _notify_error(cfg, track, exc)
        raise

    if notify and not dry_run:
        asyncio.run(_notify_draft(cfg, store, draft_id))
    return draft_id


async def _notify_draft(cfg: AppConfig, store: Store, draft_id: int) -> None:
    from telegram import Bot

    from autopost.bot import send_preview

    cfg.secrets.require("telegram_bot_token", "telegram_chat_id")
    async with Bot(cfg.secrets.telegram_bot_token.get_secret_value()) as bot:
        await send_preview(bot, int(cfg.secrets.telegram_chat_id), store.get_draft(draft_id),
                           cfg)


def _notify_error(cfg: AppConfig, track: str, exc: Exception) -> None:
    async def send() -> None:
        from telegram import Bot

        async with Bot(cfg.secrets.telegram_bot_token.get_secret_value()) as bot:
            await bot.send_message(int(cfg.secrets.telegram_chat_id),
                                   f"⚠️ Draft run failed [{track}]: {type(exc).__name__}: "
                                   f"{exc}"[:4000])

    try:
        if cfg.secrets.telegram_bot_token and cfg.secrets.telegram_chat_id:
            asyncio.run(send())
    except Exception:  # never mask the original error
        log.exception("could not send failure notice to Telegram")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m autopost.pipeline")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("run", "research"):
        p = sub.add_parser(name)
        p.add_argument("--track", default=None,
                       help="tracks from config.yaml; default = the one scheduled now")
        p.add_argument("--dry-run", action="store_true", help="no Telegram, no LinkedIn")
        p.add_argument("--topic", default=None, help="steer research/drafting to this topic")
    args = ap.parse_args(argv)

    setup_logging()
    cfg = load()
    track = resolve_track(cfg, args.track)
    if args.cmd == "research":
        cfg.secrets.require("anthropic_api_key")
        store = Store(cfg.db_path)
        out_dir = cfg.run_dir(track)
        bundle = run_research(cfg, LLM(cfg), store.recent_topics(cfg.research.avoid_topics_days),
                              track, topic_hint=args.topic, out_dir=out_dir)
        ref = Storage(cfg).persist(out_dir / "research.json")
        print(f"[{track}] {len(bundle.candidates)} candidates -> {ref}")
        for c in bundle.candidates:
            print(f"- [{c.suggested_post_type}, {c.freshness_days}d] {c.title} "
                  f"({c.sources[0].url})")
        return 0

    draft_id = run_pipeline(cfg, args.topic, track=track, dry_run=args.dry_run,
                            notify=not args.dry_run)
    row = Store(cfg.db_path).get_draft(draft_id)
    print(f"[{track}] Draft #{draft_id} ({row.char_count} chars) image: {row.image_path}")
    if row.publish_at:
        print(f"Planned slot: {row.publish_at}")
    if row.issues.get("validation_errors"):
        print("Validation errors:", *row.issues["validation_errors"], sep="\n- ")
    if args.dry_run:
        print("\n" + row.post_text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
