"""Draft: pick ONE angle from research.json and write the post + fact-check + image brief.

On validation failure the errors go back to the model for one repair attempt.
Output: data/runs/<date>/draft.json
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, Field

from autopost.config import AppConfig
from autopost.content import load_instructions
from autopost.llm import LLM, dumps
from autopost.research import PostType, ResearchBundle
from autopost.validate import ValidationResult, validate_post

log = logging.getLogger(__name__)


class FactCheck(BaseModel):
    claim: str = Field(description="The exact claim, including any number as written")
    source_url: str


class ImageBlock(BaseModel):
    icon: str = Field(description="One emoji")
    title: str
    text: str


class ImageBrief(BaseModel):
    tag_line: str = Field(description="Small label above the headline, 2-4 words")
    headline: str
    gradient_phrase: str = Field(description="Part of the headline shown in gradient text")
    subtitle: str
    blocks: list[ImageBlock] = Field(description="3-5 content blocks")
    takeaway: str | None = Field(None, description="Optional takeaway banner near the bottom")
    footer_cta: str = Field(description='e.g. "♻️ Repost if useful"')


class Draft(BaseModel):
    post_type: PostType
    topic_slug: str = Field(description="kebab-case, e.g. claude-tool-use-explained")
    post_text: str
    fact_check: list[FactCheck]
    image_brief: ImageBrief
    alt_text: str = Field(description="Image alt text, under 120 characters")
    date_hook: str | None = Field(None, description="Why it should go out today, or null")


@dataclass
class DraftResult:
    draft: Draft
    validation: ValidationResult
    attempts: int


def slugify(value: str) -> str:
    """File-name friendly topic: `claude_fable_5_2` (POST_INSTRUCTIONS §4 naming)."""
    value = re.sub(r"[^a-z0-9]+", "_", value.lower()).strip("_")
    return value[:60] or "post"


def research_urls(bundle: ResearchBundle) -> set[str]:
    return {s.url for c in bundle.candidates for s in c.sources}


def check(draft: Draft, cfg: AppConfig, allowed_urls: set[str] | None) -> ValidationResult:
    return validate_post(
        draft.post_text,
        [f.claim for f in draft.fact_check],
        cfg.post,
        fact_urls=[f.source_url for f in draft.fact_check],
        allowed_urls=allowed_urls,
    )


def system_prompt(cfg: AppConfig) -> str:
    instructions = load_instructions(cfg)
    rules = cfg.path("prompts", "content_rules.md").read_text(encoding="utf-8")
    task = cfg.path("prompts", "draft_prompt.md").read_text(encoding="utf-8")
    return f"{instructions}\n\n---\n\n{rules}\n\n---\n\n{task}"


def make_draft(
    cfg: AppConfig,
    llm: LLM,
    bundle: ResearchBundle,
    recent_topics: list[str],
    topic_hint: str | None = None,
    out_dir: Path | None = None,
    track: str | None = None,
) -> DraftResult:
    system = system_prompt(cfg)
    p = cfg.post
    track = track or bundle.track
    tcfg = cfg.track(track) if track else None
    user = (
        f"Today is {cfg.now().date().isoformat()} (IST).\n"
        + (f"Track: {tcfg.title}. Preferred post types: {', '.join(tcfg.post_types)}. "
           f"Default hashtag set (adapt to the topic, keep 7-8): {tcfg.hashtags}\n"
           if tcfg else "")
        + f"Recent topics to avoid: {', '.join(recent_topics) or 'none'}\n"
        + (f"The author wants this topic: {topic_hint}\n" if topic_hint else "")
        + f"Length: {p.min_chars}-{p.max_chars} characters (hard limit {p.hard_limit}). "
        f"{p.hashtags_min}-{p.hashtags_max} hashtags on the last line only.\n"
        "Every number in post_text must appear verbatim in a fact_check claim whose "
        "source_url is one of the research source URLs.\n\n"
        f"research.json:\n{dumps(bundle)}"
    )
    allowed = research_urls(bundle)

    draft = llm.structured(Draft, system=system, user=user)
    result = check(draft, cfg, allowed)
    attempts = 1
    if not result.ok:
        log.info("draft failed validation, repairing: %s", result.errors)
        history = [
            {"role": "user", "content": [{"type": "text", "text": user}]},
            {"role": "assistant", "content": [{"type": "text", "text": dumps(draft)}]},
        ]
        draft = llm.structured(
            Draft,
            system=system,
            history=history,
            user=(
                "The draft failed validation. Fix ONLY these problems and return the full "
                "corrected JSON:\n- " + "\n- ".join(result.errors)
                + f"\n\nCurrent length: {result.char_count} characters."
            ),
        )
        result = check(draft, cfg, allowed)
        attempts = 2

    draft = draft.model_copy(update={"topic_slug": slugify(draft.topic_slug)})
    out_dir = out_dir or cfg.run_dir()
    (out_dir / "draft.json").write_text(
        dumps({"draft": draft.model_dump(mode="json"), "errors": result.errors,
               "warnings": result.warnings, "char_count": result.char_count,
               "attempts": attempts}),
        encoding="utf-8",
    )
    return DraftResult(draft, result, attempts)
