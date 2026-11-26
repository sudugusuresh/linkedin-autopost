"""Configuration: non-secret settings from config.yaml + secrets from SSM or .env.

    from autopost.config import load
    cfg = load()
    cfg.llm.draft_model, cfg.secrets.anthropic_api_key.get_secret_value()
"""

from __future__ import annotations

import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

import yaml
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, SecretStr, model_validator

from autopost.secrets import SECRET_KEYS, SecretStore, make_store

REPO_ROOT = Path(__file__).resolve().parents[2]


def mask(value: str | SecretStr | None, keep: int = 4) -> str:
    """Mask a token for logs: 'AQX1…(512 chars)'. Never log a raw secret."""
    if value is None:
        return "<unset>"
    if isinstance(value, SecretStr):
        value = value.get_secret_value()
    if not value:
        return "<empty>"
    if len(value) <= keep * 2:
        return "*" * len(value)
    return f"{value[:keep]}…({len(value)} chars)"


def setup_logging(level: int = logging.INFO) -> None:
    """Root logging. httpx/httpcore log full URLs at INFO and Telegram puts the bot token
    in the URL path, so those loggers are kept at WARNING."""
    logging.basicConfig(level=level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for noisy in ("httpx", "httpcore", "httpx2", "telegram.ext.Updater", "anthropic"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


class _Model(BaseModel):
    model_config = ConfigDict(extra="ignore")


WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


class ContentCfg(_Model):
    instructions_file: str = "POST_INSTRUCTIONS.md"
    instructions_sections: list[int] = Field(default_factory=lambda: [1, 2, 3, 4, 9, 10])
    image_sections: list[int] = Field(default_factory=lambda: [1, 4])
    library_file: str = "AI & Tech Link Library.md"


class TrackCfg(_Model):
    library_section: int
    title: str
    publish_day: Literal["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    publish_time: str = "21:00"
    draft_lead_hours: float = 3
    lookback_days: int = 7
    post_types: list[str] = Field(default_factory=list)
    hashtags: str = ""
    brief: str = ""


class ScheduleCfg(_Model):
    token_check_time: str = "09:00"
    token_warn_days: int = 7
    publish_check_seconds: int = 60


class LLMCfg(_Model):
    draft_model: str = "claude-opus-5-5"
    cheap_model: str = "claude-haiku-5-5"
    max_tokens: int = 16000
    effort: Literal["low", "medium", "high", "xhigh", "max"] = "high"
    web_search_tool: str = "web_search_20260209"
    web_search_max_uses: int = 10
    web_fetch_tool: str | None = "web_fetch_20260209"
    web_fetch_max_uses: int = 10
    refusal_fallback: bool = True


class ResearchCfg(_Model):
    use_claude_web_search: bool = True
    rss_feeds: list[str] = Field(default_factory=list)
    max_candidates: int = 8
    avoid_topics_days: int = 30


class PostCfg(_Model):
    min_chars: int = 1200
    max_chars: int = 1800
    hard_limit: int = 3000
    hashtags_min: int = 7
    hashtags_max: int = 8
    max_quote_words: int = 14
    default_visibility: Literal["CONNECTIONS", "PUBLIC"] = "CONNECTIONS"
    banned_terms: list[str] = Field(default_factory=list)


class LinkedInCfg(_Model):
    api_base: str = "https://api.linkedin.com"
    oauth_base: str = "https://www.linkedin.com/oauth/v2"
    version: str = "202611"
    redirect_uri: str = "http://localhost:8765/callback"
    scopes: list[str] = Field(default_factory=lambda: ["openid", "profile", "w_member_social"])
    image_poll_seconds: float = 2
    image_poll_timeout: float = 60


class ImageCfg(_Model):
    width: int = 1080
    height: int = 1350
    theme: str = "light"
    template: str = "templates/light_base.html"
    max_bottom_gap_px: int = 140


class AwsCfg(_Model):
    region: str = "ap-south-1"
    ssm_prefix: str = "/autopost/"


class S3Cfg(_Model):
    bucket: str = ""
    prefix: str = "autopost/"
    region: str | None = None          # default: aws.region
    keep_local_copy: bool = False      # keep the working files on disk after upload


PATTERN_FIELDS = {"date", "year", "month", "day", "weekday", "track"}


class StorageCfg(_Model):
    """Where run artifacts (PNG, HTML, research.json, draft.json) are kept.

    backend: local -> files stay under data_dir/<run_dir_pattern>/
             s3    -> files are uploaded to s3://bucket/prefix/<same layout>/ and the
                      database stores the s3:// reference (the DB itself stays local).
    """

    backend: Literal["local", "s3"] = "local"
    run_dir_pattern: str = "runs/{date}/{track}"
    image_name_pattern: str = "{slug}_linkedin.png"
    html_name_pattern: str = "{slug}.html"
    s3: S3Cfg = Field(default_factory=S3Cfg)

    @model_validator(mode="after")
    def _check(self) -> StorageCfg:
        try:
            sample = self.run_dir_pattern.format(
                date="2026-01-01", year="2026", month="01", day="01", weekday="Thu",
                track="t")
            self.image_name_pattern.format(slug="s")
            self.html_name_pattern.format(slug="s")
        except (KeyError, IndexError) as exc:
            raise ValueError(
                f"storage pattern uses an unknown placeholder {exc}. run_dir_pattern may "
                f"use {sorted(PATTERN_FIELDS)}; file name patterns may use {{slug}}") from exc
        parts = Path(sample).parts
        if (Path(sample).is_absolute() or Path(sample).drive or ".." in parts
                or sample.startswith(("/", "\\"))):
            raise ValueError("storage.run_dir_pattern must be a relative path without '..'")
        for name in (self.image_name_pattern, self.html_name_pattern):
            if "/" in name or "\\" in name:
                raise ValueError("file name patterns must not contain folders")
        if not self.image_name_pattern.lower().endswith(".png"):
            raise ValueError("storage.image_name_pattern must end with .png")
        if self.backend == "s3" and not self.s3.bucket:
            raise ValueError("storage.backend is s3 but storage.s3.bucket is empty")
        return self


class Secrets(_Model):
    anthropic_api_key: SecretStr | None = None
    linkedin_client_id: SecretStr | None = None
    linkedin_client_secret: SecretStr | None = None
    linkedin_access_token: SecretStr | None = None
    linkedin_token_expires_at: str | None = None
    linkedin_person_urn: str | None = None
    telegram_bot_token: SecretStr | None = None
    telegram_chat_id: str | None = None

    def require(self, *names: str) -> None:
        missing = [n for n in names if not getattr(self, n)]
        if missing:
            raise RuntimeError(
                "Missing secrets: " + ", ".join(missing)
                + " (set them in .env locally or SSM /autopost/* on AWS)"
            )

    def token_expires_at(self) -> datetime | None:
        if not self.linkedin_token_expires_at:
            return None
        return datetime.fromisoformat(self.linkedin_token_expires_at)


class AppConfig(_Model):
    timezone: str = "Asia/Calcutta"
    data_dir: str = "data"
    content: ContentCfg = Field(default_factory=ContentCfg)
    tracks: dict[str, TrackCfg] = Field(default_factory=dict)
    schedule: ScheduleCfg = Field(default_factory=ScheduleCfg)
    llm: LLMCfg = Field(default_factory=LLMCfg)
    research: ResearchCfg = Field(default_factory=ResearchCfg)
    post: PostCfg = Field(default_factory=PostCfg)
    linkedin: LinkedInCfg = Field(default_factory=LinkedInCfg)
    image: ImageCfg = Field(default_factory=ImageCfg)
    aws: AwsCfg = Field(default_factory=AwsCfg)
    storage: StorageCfg = Field(default_factory=StorageCfg)
    secrets: Secrets = Field(default_factory=Secrets)
    env: str = "local"
    root: Path = REPO_ROOT

    _store: SecretStore | None = PrivateAttr(default=None)

    # ---- paths -------------------------------------------------------------
    def path(self, *parts: str) -> Path:
        return self.root.joinpath(*parts)

    @property
    def data_path(self) -> Path:
        p = Path(self.data_dir)
        return p if p.is_absolute() else self.root / p

    @property
    def db_path(self) -> Path:
        return self.data_path / "autopost.db"

    @property
    def tz(self) -> ZoneInfo:
        return ZoneInfo(self.timezone)

    def now(self) -> datetime:
        return datetime.now(self.tz)

    def track(self, key: str) -> TrackCfg:
        if key not in self.tracks:
            raise KeyError(f"Unknown track {key!r}. Known: {', '.join(self.tracks) or 'none'}")
        return self.tracks[key]

    def run_dir(self, track: str = "adhoc", when: datetime | None = None) -> Path:
        """Local working folder for one run: data_dir / storage.run_dir_pattern."""
        when = when or self.now()
        rel = self.storage.run_dir_pattern.format(
            date=when.strftime("%Y-%m-%d"), year=when.strftime("%Y"),
            month=when.strftime("%m"), day=when.strftime("%d"),
            weekday=when.strftime("%a"), track=track)
        d = self.data_path / rel
        d.mkdir(parents=True, exist_ok=True)
        return d

    def image_name(self, slug: str) -> str:
        return self.storage.image_name_pattern.format(slug=slug)

    def html_name(self, slug: str) -> str:
        return self.storage.html_name_pattern.format(slug=slug)

    # ---- secrets -----------------------------------------------------------
    @property
    def store(self) -> SecretStore:
        if self._store is None:
            self._store = make_store(
                self.env, prefix=self.aws.ssm_prefix, region=self.aws.region,
                env_path=self.root / ".env",
            )
        return self._store

    def attach_store(self, store: SecretStore) -> None:
        self._store = store

    def reload_secrets(self) -> Secrets:
        """Re-read secrets (the bot calls this so a new OAuth token is picked up)."""
        values = self.store.get_many(SECRET_KEYS)
        self.secrets = Secrets(**{k: v for k, v in values.items() if v})
        return self.secrets


def _find_root(config_path: Path | None) -> Path:
    if config_path is not None:
        return config_path.resolve().parent
    if env_root := os.environ.get("AUTOPOST_ROOT"):
        return Path(env_root).resolve()
    if (REPO_ROOT / "config.yaml").exists():
        return REPO_ROOT
    return Path.cwd()


def load(config_path: str | Path | None = None, *, store: SecretStore | None = None,
         with_secrets: bool = True) -> AppConfig:
    """Load config.yaml then secrets (SSM when AUTOPOST_ENV=aws, else .env)."""
    cp = Path(config_path) if config_path else None
    root = _find_root(cp)
    cp = cp or root / "config.yaml"
    raw = yaml.safe_load(cp.read_text(encoding="utf-8")) if cp.exists() else {}
    if root.joinpath(".env").exists():  # lets .env set AUTOPOST_ENV locally
        from dotenv import load_dotenv

        load_dotenv(root / ".env", override=False)
    env = (os.environ.get("AUTOPOST_ENV") or "local").lower()
    cfg = AppConfig(**(raw or {}), env=env, root=root)
    if store is not None:
        cfg.attach_store(store)
    if with_secrets:
        cfg.reload_secrets()
    return cfg
