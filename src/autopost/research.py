"""Research for one track -> ResearchBundle (data/runs/<date>/<track>/research.json).

Sources: the track's section of "AI & Tech Link Library.md" (seed sites and articles),
optional RSS feeds, and Claude's server-side web search + web fetch.

Two LLM steps:
1. gather  - draft model opens the library pages / searches the web for the newest posts
             within the track's look-back window and writes research notes.
2. shape   - structured output into ResearchBundle, restricted to URLs that were actually
             seen in this run (library, search results, fetched pages, citations, RSS).
             Unseen URLs are dropped.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Literal

import httpx
from defusedxml import ElementTree as ET
from pydantic import BaseModel, Field

from autopost.config import AppConfig
from autopost.content import load_library_section
from autopost.llm import LLM, SearchHit, dumps

log = logging.getLogger(__name__)

# The six post types in POST_INSTRUCTIONS.md §2.
PostType = Literal[
    "roundup_hacks",       # AI news roundup + hacks
    "deep_dive",           # single-news deep dive
    "security_alert",      # security alert + checklist
    "comparison_table",    # comparison table post
    "how_to",              # how-to / best practice
    "part2_followup",      # follow-up "Part 2" post
]


class Source(BaseModel):
    title: str
    url: str
    published: str | None = Field(None, description="ISO date if known")


class Candidate(BaseModel):
    title: str
    summary: str = Field(description="In your own words, 2-4 sentences")
    why_it_matters: str
    sources: list[Source]
    suggested_post_type: PostType
    freshness_days: int = Field(description="Days since the newest source was published")


class ResearchOut(BaseModel):
    candidates: list[Candidate]


class ResearchBundle(BaseModel):
    generated_at: str
    track: str | None = None
    topic_hint: str | None = None
    candidates: list[Candidate]


# ---- RSS --------------------------------------------------------------------
_ATOM = "{http://www.w3.org/2005/Atom}"


def _parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    value = value.strip()
    try:
        dt = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        try:
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    return dt if dt.tzinfo else dt.replace(tzinfo=UTC)


def parse_feed(xml_text: str) -> list[SearchHit]:
    """Parse RSS 2.0 or Atom into hits (title, url, page_age=ISO date)."""
    root = ET.fromstring(xml_text)
    hits: list[SearchHit] = []
    for item in root.iter("item"):  # RSS
        link = (item.findtext("link") or "").strip()
        if link:
            dt = _parse_date(item.findtext("pubDate"))
            hits.append(SearchHit(link, (item.findtext("title") or "").strip(),
                                  dt.isoformat() if dt else None))
    for entry in root.iter(f"{_ATOM}entry"):  # Atom
        link_el = entry.find(f"{_ATOM}link[@rel='alternate']")
        if link_el is None:  # Element truthiness means "has children", so test for None
            link_el = entry.find(f"{_ATOM}link")
        link = link_el.get("href") if link_el is not None else ""
        if link:
            dt = _parse_date(entry.findtext(f"{_ATOM}published")
                             or entry.findtext(f"{_ATOM}updated"))
            hits.append(SearchHit(link, (entry.findtext(f"{_ATOM}title") or "").strip(),
                                  dt.isoformat() if dt else None))
    return hits


def fetch_rss(feeds: list[str], lookback_days: int, http: httpx.Client | None = None,
              now: datetime | None = None) -> list[SearchHit]:
    http = http or httpx.Client(timeout=20, follow_redirects=True,
                                headers={"User-Agent": "linkedin-autopost/0.1"})
    cutoff = (now or datetime.now(UTC)) - timedelta(days=lookback_days)
    out: list[SearchHit] = []
    for url in feeds:
        try:
            resp = http.get(url)
            resp.raise_for_status()
            for hit in parse_feed(resp.text):
                dt = _parse_date(hit.page_age)
                if dt is None or dt >= cutoff:
                    out.append(hit)
        except Exception as exc:  # one bad feed must not stop the run
            log.warning("RSS feed failed %s: %s", url, exc)
    return out


# ---- grounding ---------------------------------------------------------------
def _norm(url: str) -> str:
    return url.strip().rstrip("/").split("#")[0].lower().replace("http://", "https://")


def ground(out: ResearchOut, seen: list[SearchHit], max_candidates: int) -> list[Candidate]:
    """Keep only sources whose URL was seen this run; drop candidates left with none."""
    allowed = {_norm(h.url) for h in seen}
    kept: list[Candidate] = []
    for cand in out.candidates:
        sources = [s for s in cand.sources if _norm(s.url) in allowed]
        if not sources:
            log.info("dropping ungrounded candidate: %s", cand.title)
            continue
        kept.append(cand.model_copy(update={"sources": sources}))
    return kept[:max_candidates]


# ---- main entry ----------------------------------------------------------------
def _prompt(cfg: AppConfig, name: str) -> str:
    return cfg.path("prompts", name).read_text(encoding="utf-8")


def prefer_fresh(cands: list[Candidate], lookback_days: int) -> list[Candidate]:
    """Drop candidates older than the look-back window, unless that would drop them all."""
    fresh = [c for c in cands if c.freshness_days <= lookback_days]
    if not fresh and cands:
        log.warning("no candidate within %d days; keeping the freshest ones", lookback_days)
        return sorted(cands, key=lambda c: c.freshness_days)
    return sorted(fresh, key=lambda c: c.freshness_days)


def run_research(
    cfg: AppConfig,
    llm: LLM,
    recent_topics: list[str],
    track: str,
    topic_hint: str | None = None,
    out_dir: Path | None = None,
    rss_http: httpx.Client | None = None,
) -> ResearchBundle:
    tcfg = cfg.track(track)
    library = load_library_section(cfg, tcfg.library_section)
    today = cfg.now().date().isoformat()
    rss_hits = fetch_rss(cfg.research.rss_feeds, tcfg.lookback_days, http=rss_http) \
        if cfg.research.rss_feeds else []
    system = _prompt(cfg, "research_prompt.md")
    brief = (
        f"Today is {today} (IST).\n"
        f"Track: {tcfg.title}\n{tcfg.brief}\n"
        f"Freshness: prefer items published in the last {tcfg.lookback_days} days; the newest "
        "post on each source site matters more than the article listed in the library.\n"
        f"Preferred post types for this track: {', '.join(tcfg.post_types) or 'any'}\n"
        f"Topics already covered in the last {cfg.research.avoid_topics_days} days "
        f"(avoid): {', '.join(recent_topics) or 'none'}\n"
        + (f"The author asked specifically about: {topic_hint}\n" if topic_hint else "")
        + "\n" + library.as_prompt()
        + ("\n\nRecent items from RSS feeds:\n"
           + "\n".join(f"- {h.title} | {h.url} | {h.page_age or 'n/a'}" for h in rss_hits[:60])
           if rss_hits else "")
    )

    seen: list[SearchHit] = [SearchHit(link.url, link.title) for link in library.links]
    seen.extend(rss_hits)
    notes = ""
    if cfg.research.use_claude_web_search:
        gathered = llm.web_research(
            system=system,
            user=brief + "\n\nOpen the source pages above with web_fetch (live feeds, blog "
            "indexes, articles) to find their NEWEST posts, and use web_search to find newer "
            "coverage and the primary source for each story. Then write research notes on up "
            f"to {cfg.research.max_candidates} strong candidate topics for this track, each "
            "with exact source URLs and publish dates.",
        )
        notes = gathered.text
        seen.extend(gathered.hits)

    allowed_list = "\n".join(sorted({f"- {h.url}" for h in seen}))
    shaped = llm.structured(
        ResearchOut,
        system=system,
        user=(
            brief
            + ("\n\nResearch notes:\n" + notes if notes else "")
            + f"\n\nReturn at most {cfg.research.max_candidates} candidates, newest first. "
            "Every source URL MUST be copied exactly from this list of URLs seen in this run:\n"
            + allowed_list
        ),
    )
    grounded = ground(shaped, seen, cfg.research.max_candidates)
    bundle = ResearchBundle(
        generated_at=cfg.now().isoformat(),
        track=track,
        topic_hint=topic_hint,
        candidates=grounded if topic_hint else prefer_fresh(grounded, tcfg.lookback_days),
    )
    if not bundle.candidates:
        raise RuntimeError("Research produced no grounded candidates")
    out_dir = out_dir or cfg.run_dir()
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "research.json").write_text(dumps(bundle), encoding="utf-8")
    return bundle
