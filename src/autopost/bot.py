"""Telegram approval bot (long-running, outbound polling: no inbound ports needed).

    python -m autopost.bot

- Responds ONLY to the configured chat id; every other chat is ignored.
- Draft preview: image, post text, fact-check list, char count, date hook, buttons:
  ✅ Approve (Connections) · 🌍 Approve (Public) · ✏️ Edit · 🔁 Redo image · ❌ Reject
- Approve asks once more. If the draft has a planned slot in the future (e.g. Sun 21:00
  IST for the tech_news track) it is SCHEDULED and the bot publishes it at that time
  (⚡ Post now / ❌ Reject still work until then). Otherwise it publishes immediately:
  upload image -> create post -> reply with the link.
- ✏️ Edit: the next text message replaces post_text (re-validated, preview re-sent).
- Commands: /draft [track] [topic], /status, /last, /help
- Every minute: publishes scheduled drafts that are due (state lives in SQLite, so a
  restart doesn't lose them). Daily 09:00 IST: LinkedIn token-expiry reminder.

This file holds the ONLY production call to LinkedInClient.create_post (see _publish).
"""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

from telegram import Bot, InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from autopost.config import AppConfig, load, setup_logging
from autopost.linkedin_api import TokenExpired, client_from_config, post_url
from autopost.storage import Storage
from autopost.store import DraftRow, Store
from autopost.validate import validate_post

log = logging.getLogger("autopost.bot")

VIS = {"C": "CONNECTIONS", "P": "PUBLIC"}
VIS_LABEL = {"CONNECTIONS": "Connections only", "PUBLIC": "Public (anyone)"}
REAUTH = ("🔑 LinkedIn token expired or was rejected.\n"
          "On your laptop run:\n  python -m autopost.oauth_helper --store ssm\n"
          "approve in the browser, then tap Approve again. The bot picks up the new token "
          "automatically.")
TG_LIMIT = 4096


# ---- formatting --------------------------------------------------------------------
def draft_keyboard(draft_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ Approve (Connections)", callback_data=f"ap:{draft_id}:C"),
         InlineKeyboardButton("🌍 Approve (Public)", callback_data=f"ap:{draft_id}:P")],
        [InlineKeyboardButton("✏️ Edit", callback_data=f"ed:{draft_id}"),
         InlineKeyboardButton("🔁 Redo image", callback_data=f"ri:{draft_id}"),
         InlineKeyboardButton("❌ Reject", callback_data=f"rj:{draft_id}")],
    ])


def confirm_keyboard(draft_id: int, vis_code: str, scheduled: bool = False
                     ) -> InlineKeyboardMarkup:
    label = "Yes, schedule it" if scheduled else "Yes, post it"
    return InlineKeyboardMarkup([[
        InlineKeyboardButton(label, callback_data=f"cf:{draft_id}:{vis_code}"),
        InlineKeyboardButton("Cancel", callback_data=f"cx:{draft_id}"),
    ]])


def scheduled_keyboard(draft_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[
        InlineKeyboardButton("⚡ Post now", callback_data=f"pn:{draft_id}"),
        InlineKeyboardButton("❌ Cancel post", callback_data=f"rj:{draft_id}"),
    ]])


def slot_of(row: DraftRow) -> datetime | None:
    return datetime.fromisoformat(row.publish_at) if row.publish_at else None


def fmt_slot(dt: datetime) -> str:
    return f"{dt:%a %d %b %H:%M} IST"


def meta_text(row: DraftRow, cfg: AppConfig | None = None) -> str:
    track = ""
    if row.track:
        title = cfg.tracks[row.track].title if cfg and row.track in cfg.tracks else row.track
        track = f" · {title}"
    lines = [f"📝 Draft #{row.id}{track} · {row.post_type} · {row.char_count} chars · "
             f"status {row.status}"]
    slot = slot_of(row)
    if slot and row.status in ("pending", "failed"):
        lines.append(f"🕘 Planned slot: {fmt_slot(slot)}. Approve now and it goes out then.")
    elif slot and row.status == "scheduled":
        lines.append(f"⏰ Scheduled for {fmt_slot(slot)}")
    if row.date_hook:
        lines.append(f"📅 Post today: {row.date_hook}")
    lines.append("\n🔎 Fact-check:")
    for i, fc in enumerate(row.fact_check, 1):
        lines.append(f"{i}. {fc.get('claim')}\n   {fc.get('source_url')}")
    if not row.fact_check:
        lines.append("(no factual claims listed)")
    labels = {"validation_errors": "❗ Validation", "validation_warnings": "⚠️ Warnings",
              "render_errors": "🖼️ Render checks", "vision_issues": "👀 Vision check"}
    for key, label in labels.items():
        items = row.issues.get(key) or []
        if items:
            lines.append(f"\n{label}:")
            lines.extend(f"- {x}" for x in items)
    text = "\n".join(lines)
    return text if len(text) <= TG_LIMIT else text[: TG_LIMIT - 20] + "\n…(truncated)"


async def send_preview(bot: Bot, chat_id: int, row: DraftRow,
                       cfg: AppConfig | None = None) -> None:
    caption = f"Draft #{row.id} · {row.topic_slug}"
    image = await asyncio.to_thread(_local_image, cfg, row)
    if image and image.exists():
        with open(image, "rb") as fh:
            await bot.send_photo(chat_id, photo=fh, caption=caption)
    else:
        await bot.send_message(chat_id, f"{caption}\n(no image found)")
    await bot.send_message(chat_id, row.post_text[:TG_LIMIT])
    await bot.send_message(chat_id, meta_text(row, cfg), reply_markup=draft_keyboard(row.id),
                           disable_web_page_preview=True)


def token_warning(expires_at: datetime | None, now: datetime, warn_days: int) -> str | None:
    if expires_at is None:
        return "🔑 No LinkedIn token stored yet. Run `python -m autopost.oauth_helper`."
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    left = expires_at - now
    if left <= timedelta(0):
        return "🔑 LinkedIn token has EXPIRED. Run `python -m autopost.oauth_helper --store ssm`."
    if left <= timedelta(days=warn_days):
        return (f"🔑 LinkedIn token expires in {left.days} day(s) ({expires_at:%d %b %Y}). "
                "Re-authorise soon: `python -m autopost.oauth_helper --store ssm`.")
    return None


# ---- publishing (the only create_post call site) --------------------------------------
def _local_image(cfg: AppConfig | None, row: DraftRow) -> Path | None:
    """The draft's PNG as a local file (downloaded from S3 when storage.backend is s3)."""
    if not row.image_path:
        return None
    if cfg is None:
        return Path(row.image_path)
    try:
        return Storage(cfg).fetch(row.image_path)
    except Exception:
        log.exception("could not fetch image %s", row.image_path)
        return None


def _publish(cfg: AppConfig, row: DraftRow, visibility: str) -> str:
    li = client_from_config(cfg)
    try:
        image = Storage(cfg).fetch(row.image_path) if row.image_path else None
        image_urn = li.upload_image(image) if image else None
        return li.create_post(row.post_text, image_urn, row.alt_text, visibility)  # type: ignore[arg-type]
    finally:
        li.close()


# ---- the bot -----------------------------------------------------------------------
class ApprovalBot:
    def __init__(self, cfg: AppConfig, store: Store | None = None):
        self.cfg = cfg
        self.store = store or Store(cfg.db_path)
        cfg.secrets.require("telegram_bot_token", "telegram_chat_id")
        self.chat_id = int(cfg.secrets.telegram_chat_id)
        self._draft_lock = asyncio.Lock()
        self._publish_lock = asyncio.Lock()

    def _mine(self, update: Update) -> bool:
        chat = update.effective_chat
        ok = chat is not None and chat.id == self.chat_id
        if not ok:
            log.warning("ignoring update from chat %s", chat.id if chat else None)
        return ok

    def _preview(self, bot: Bot, row: DraftRow):
        return send_preview(bot, self.chat_id, row, self.cfg)

    # commands
    async def cmd_help(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        tracks = "\n".join(f"  {k} - {t.title} ({t.publish_day} {t.publish_time})"
                           for k, t in self.cfg.tracks.items())
        await update.effective_message.reply_text(
            "/draft <track> [topic] - research + draft now\n/status - drafts, schedule, "
            f"token expiry\n/last - show the latest draft again\n\nTracks:\n{tracks}")

    def parse_draft_args(self, args: list[str]) -> tuple[str | None, str | None]:
        """'/draft tech_news some topic' -> (track, topic); track defaults to the one due now."""
        from autopost.schedule import track_for_now

        args = list(args or [])
        track = args.pop(0) if args and args[0] in self.cfg.tracks else track_for_now(self.cfg)
        return track, " ".join(args).strip() or None

    async def cmd_draft(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        track, topic = self.parse_draft_args(context.args)
        if not track:
            await update.effective_message.reply_text(
                "Which track? /draft <track> [topic]\n" + ", ".join(self.cfg.tracks))
            return
        if self._draft_lock.locked():
            await update.effective_message.reply_text("⏳ A draft is already being made.")
            return
        async with self._draft_lock:
            await update.effective_message.reply_text(
                f"🔬 Researching [{track}]" + (f" '{topic}'" if topic else "")
                + "… (a few minutes)")
            from autopost.pipeline import run_pipeline

            try:
                draft_id = await asyncio.to_thread(run_pipeline, self.cfg, topic, track=track,
                                                   notify=False, store=self.store)
            except Exception as exc:
                log.exception("draft failed")
                await update.effective_message.reply_text(f"⚠️ Draft failed: {exc}"[:TG_LIMIT])
                return
            await self._preview(context.bot, self.store.get_draft(draft_id))

    async def cmd_status(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        from autopost.schedule import next_slot

        secrets = await asyncio.to_thread(self.cfg.reload_secrets)
        exp = secrets.token_expires_at()
        counts = self.store.status_counts()
        warn = token_warning(exp, datetime.now(UTC), self.cfg.schedule.token_warn_days)
        pending = ", ".join(f"#{d.id}" for d in self.store.pending_drafts()) or "none"
        lines = [
            "📊 Drafts: " + (", ".join(f"{k} {v}" for k, v in sorted(counts.items())) or "none"),
            f"Pending: {pending}",
        ]
        for d in self.store.scheduled_drafts():
            lines.append(f"⏰ #{d.id} [{d.track}] {fmt_slot(slot_of(d))} "
                         f"→ {VIS_LABEL.get(d.visibility, d.visibility)}")
        now = self.cfg.now()
        for key, t in self.cfg.tracks.items():
            lines.append(f"🗓️ {key}: next slot {fmt_slot(next_slot(t, now))}")
        if exp:
            lines.append(f"LinkedIn token expires: {exp:%d %b %Y %H:%M %Z}".strip())
        if warn:
            lines.append(warn)
        await update.effective_message.reply_text("\n".join(lines))

    async def cmd_last(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        row = self.store.last_draft()
        if not row:
            await update.effective_message.reply_text("No drafts yet. Try /draft")
            return
        await self._preview(context.bot, row)

    # buttons
    async def on_button(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        query = update.callback_query
        if not self._mine(update):
            await query.answer()
            return
        await query.answer()
        parts = (query.data or "").split(":")
        action, draft_id = parts[0], int(parts[1])
        row = self.store.get_draft(draft_id)
        if row is None:
            await query.message.reply_text(f"Draft #{draft_id} not found.")
            return

        if action == "ap":
            if row.status == "scheduled":
                await query.message.reply_text(
                    f"Draft #{draft_id} is already scheduled for {fmt_slot(slot_of(row))}.",
                    reply_markup=scheduled_keyboard(draft_id))
                return
            if row.status not in ("pending", "failed"):
                await query.message.reply_text(f"Draft #{draft_id} is already {row.status}.")
                return
            vis = VIS[parts[2]]
            later = self.publish_later(row)
            when = f" at {fmt_slot(later)}" if later else " now"
            await query.message.reply_text(
                f"Post draft #{draft_id} to {VIS_LABEL[vis]}{when}?",
                reply_markup=confirm_keyboard(draft_id, parts[2], scheduled=bool(later)))
        elif action == "cx":
            await query.edit_message_reply_markup(None)
            await query.message.reply_text("Cancelled. Use /last to see the draft again.")
        elif action == "cf":
            await query.edit_message_reply_markup(None)
            later = self.publish_later(row)
            if later:
                await self._schedule(query.message, draft_id, VIS[parts[2]], later)
            else:
                await self._approve(query.message, draft_id, VIS[parts[2]])
        elif action == "pn":
            await query.edit_message_reply_markup(None)
            if not self.store.claim_scheduled(draft_id):
                await query.message.reply_text(f"Draft #{draft_id} is {row.status}; "
                                               "not posting.")
                return
            await self._publish_claimed(query.message.reply_text, draft_id, row.visibility)
        elif action == "ed":
            context.chat_data["editing"] = draft_id
            await query.message.reply_text(
                f"✏️ Send the full new text for draft #{draft_id} as your next message.")
        elif action == "ri":
            await self._redo_image(context.bot, query.message, row)
        elif action == "rj":
            ok = self.store.reject(draft_id)
            await query.edit_message_reply_markup(None)
            await query.message.reply_text(
                f"❌ Draft #{draft_id} rejected (it will not be posted). Try /draft." if ok
                else f"Draft #{draft_id} is {row.status}; not rejected.")

    def publish_later(self, row: DraftRow) -> datetime | None:
        """The planned slot if it is still in the future, else None (= publish now)."""
        slot = slot_of(row)
        return slot if slot and slot > datetime.now(UTC) else None

    async def _schedule(self, message, draft_id: int, visibility: str, when: datetime) -> None:
        if not self.store.schedule(draft_id, visibility, when.isoformat()):
            row = self.store.get_draft(draft_id)
            await message.reply_text(f"Draft #{draft_id} is {row.status if row else 'gone'}; "
                                     "not scheduled.")
            return
        await message.reply_text(
            f"⏰ Scheduled: draft #{draft_id} goes to {VIS_LABEL[visibility]} at "
            f"{fmt_slot(when)}. I'll send the link when it's live.",
            reply_markup=scheduled_keyboard(draft_id))

    async def _approve(self, message, draft_id: int, visibility: str) -> None:
        if not self.store.claim_for_publish(draft_id, visibility):
            row = self.store.get_draft(draft_id)
            await message.reply_text(f"Draft #{draft_id} is {row.status if row else 'gone'}; "
                                     "not posting.")
            return
        await self._publish_claimed(message.reply_text, draft_id, visibility)

    async def _publish_claimed(self, say, draft_id: int, visibility: str) -> None:
        """Publish a draft already in status 'approved'. `say` sends a Telegram message."""
        row = self.store.get_draft(draft_id)
        await say(f"📤 Publishing draft #{draft_id}…")
        try:
            post_urn = await asyncio.to_thread(_publish, self.cfg, row, visibility)
        except TokenExpired:
            self.store.mark_failed(draft_id, "TokenExpired")
            await say(REAUTH)
            return
        except Exception as exc:
            log.exception("publish failed")
            self.store.mark_failed(draft_id, f"{type(exc).__name__}: {exc}")
            await say(f"⚠️ Publishing draft #{draft_id} failed: {exc}"[:TG_LIMIT]
                      + "\nFix and tap Approve again, or /last.")
            return
        self.store.mark_posted(draft_id, post_urn)
        if row.topic_slug:
            self.store.add_topic(row.topic_slug, row.draft_json.get("image_brief", {})
                                 .get("headline"))
        await say(f"🎉 Posted to {VIS_LABEL[visibility]}:\n{post_url(post_urn)}")

    # scheduled publishing
    async def publish_due(self, bot: Bot, now: datetime | None = None) -> int:
        """Publish every scheduled draft whose slot has arrived. Returns how many ran."""
        async with self._publish_lock:
            due = self.store.due_scheduled((now or datetime.now(UTC)).isoformat())

            async def say(text, **kw):
                await bot.send_message(self.chat_id, text, **kw)

            ran = 0
            for row in due:
                if not self.store.claim_scheduled(row.id):
                    continue
                ran += 1
                await self._publish_claimed(say, row.id, row.visibility)
            return ran

    async def publish_loop(self, app: Application) -> None:
        while True:
            try:
                await self.publish_due(app.bot)
            except Exception:
                log.exception("scheduled publish check failed")
            await asyncio.sleep(self.cfg.schedule.publish_check_seconds)

    async def _redo_image(self, bot: Bot, message, row: DraftRow) -> None:
        if row.status not in ("pending", "failed"):
            await message.reply_text(f"Draft #{row.id} is {row.status}.")
            return
        await message.reply_text("🎨 Re-rendering the image…")
        from autopost.draft import Draft
        from autopost.llm import LLM
        from autopost.render import render_image

        def work():
            draft = Draft.model_validate(row.draft_json)
            out_dir = self.cfg.run_dir(row.track or "adhoc")
            res = render_image(self.cfg, LLM(self.cfg), draft, out_dir=out_dir,
                               variation="Use a noticeably different layout from before.",
                               suffix=f"_v{row.image_version + 1}")
            storage = Storage(self.cfg)
            return res, storage.persist(res.png_path), storage.persist(res.html_path)

        try:
            res, png_ref, html_ref = await asyncio.to_thread(work)
        except Exception as exc:
            log.exception("redo image failed")
            await message.reply_text(f"⚠️ Re-render failed: {exc}"[:TG_LIMIT])
            return
        issues = dict(row.issues, render_errors=res.check_errors,
                      vision_issues=res.vision_issues)
        self.store.update_image(row.id, png_ref, html_ref, issues)
        await self._preview(bot, self.store.get_draft(row.id))

    # free text (edits)
    async def on_text(self, update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
        draft_id = context.chat_data.pop("editing", None)
        if draft_id is None:
            await update.effective_message.reply_text(
                "Tap ✏️ Edit on a draft first, or use /draft, /status, /last.")
            return
        row = self.store.get_draft(draft_id)
        if row is None or row.status not in ("pending", "failed"):
            await update.effective_message.reply_text(f"Draft #{draft_id} can't be edited now.")
            return
        text = update.effective_message.text
        res = validate_post(text, [f.get("claim", "") for f in row.fact_check], self.cfg.post)
        issues = dict(row.issues, validation_errors=res.errors, validation_warnings=res.warnings)
        self.store.update_text(draft_id, text, res.char_count, issues)
        await update.effective_message.reply_text("✅ Text updated. Here's the new version:")
        await self._preview(context.bot, self.store.get_draft(draft_id))

    # daily token check
    async def token_reminder_loop(self, app: Application) -> None:
        hh, mm = (int(x) for x in self.cfg.schedule.token_check_time.split(":"))
        while True:
            now = self.cfg.now()
            nxt = now.replace(hour=hh, minute=mm, second=0, microsecond=0)
            if nxt <= now:
                nxt += timedelta(days=1)
            await asyncio.sleep((nxt - now).total_seconds())
            try:
                secrets = await asyncio.to_thread(self.cfg.reload_secrets)
                warn = token_warning(secrets.token_expires_at(), datetime.now(UTC),
                                     self.cfg.schedule.token_warn_days)
                if warn:
                    await app.bot.send_message(self.chat_id, warn)
            except Exception:
                log.exception("token check failed")

    # wiring
    def build(self) -> Application:
        async def post_init(app: Application) -> None:
            app.create_task(self.token_reminder_loop(app))
            app.create_task(self.publish_loop(app))

        app = (Application.builder()
               .token(self.cfg.secrets.telegram_bot_token.get_secret_value())
               .post_init(post_init)
               .concurrent_updates(True)
               .build())
        mine = filters.Chat(chat_id=self.chat_id)
        app.add_handler(CommandHandler(["start", "help"], self.cmd_help, filters=mine))
        app.add_handler(CommandHandler("draft", self.cmd_draft, filters=mine, block=False))
        app.add_handler(CommandHandler("status", self.cmd_status, filters=mine))
        app.add_handler(CommandHandler("last", self.cmd_last, filters=mine))
        app.add_handler(CallbackQueryHandler(self.on_button,
                                             pattern=r"^(ap|cf|cx|pn|ed|ri|rj):", block=False))
        app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND & mine, self.on_text))
        return app


def main() -> None:
    setup_logging()
    cfg = load()
    bot = ApprovalBot(cfg)
    log.info("bot starting for chat %s", bot.chat_id)
    bot.build().run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
