"""Thin wrapper around the Anthropic Messages API.

- Streaming + get_final_message() for every call (long research turns, no HTTP timeouts).
- Structured outputs via output_config.format (json_schema built from a pydantic model).
- Server-side web search tool (type from config, e.g. web_search_20260209) with
  pause_turn continuation.
- Optional server-side refusal fallback (beta server-side-fallback-2026-07-01,
  fallbacks="default") on the draft model.
"""

from __future__ import annotations

import base64
import copy
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, TypeVar

import anthropic
from pydantic import BaseModel

log = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Models that accept server-side fallbacks (Haiku 5.5 does not).
FALLBACK_MODELS = {"claude-opus-5-5", "claude-opus-5", "claude-fable-5-2", "claude-fable-5-1",
                   "claude-sonnet-5-5"}
MAX_CONTINUATIONS = 5


class LLMError(RuntimeError):
    pass


class LLMRefusal(LLMError):
    pass


@dataclass
class SearchHit:
    url: str
    title: str = ""
    page_age: str | None = None


@dataclass
class LLMResult:
    text: str
    message: Any
    hits: list[SearchHit] = field(default_factory=list)


def strict_json_schema(model_cls: type[BaseModel]) -> dict:
    """pydantic schema -> structured-outputs schema: every object closed, all props required."""
    schema = copy.deepcopy(model_cls.model_json_schema())

    def walk_schema(node: Any) -> None:
        """`node` is a schema object: strip pydantic metadata, close objects, recurse.
        Maps whose KEYS are names (properties, $defs) are walked by value only, so a field
        called "title" or "default" is never removed."""
        if isinstance(node, list):
            for item in node:
                walk_schema(item)
            return
        if not isinstance(node, dict):
            return
        node.pop("default", None)
        node.pop("title", None)
        if node.get("type") == "object" and "properties" in node:
            node["additionalProperties"] = False
            node["required"] = list(node["properties"].keys())
        for key, value in node.items():
            if key in ("properties", "$defs", "definitions") and isinstance(value, dict):
                for sub in value.values():
                    walk_schema(sub)
            else:
                walk_schema(value)

    walk_schema(schema)
    return schema


def _text_of(message: Any) -> str:
    return "".join(b.text for b in message.content if getattr(b, "type", None) == "text")


def _hits_of(message: Any) -> list[SearchHit]:
    hits: list[SearchHit] = []
    for block in message.content:
        btype = getattr(block, "type", None)
        if btype == "web_search_tool_result":
            content = getattr(block, "content", None)
            if isinstance(content, list):  # success; an error is a single object
                for r in content:
                    url = getattr(r, "url", None)
                    if url:
                        hits.append(SearchHit(url, getattr(r, "title", "") or "",
                                              getattr(r, "page_age", None)))
            else:
                log.warning("web search error: %s", getattr(content, "error_code", content))
        elif btype == "web_fetch_tool_result":
            content = getattr(block, "content", None)
            url = getattr(content, "url", None)
            if url:  # a fetch error carries an error_code instead of a url
                doc = getattr(content, "content", None)
                hits.append(SearchHit(url, getattr(doc, "title", "") or ""))
            else:
                log.warning("web fetch error: %s", getattr(content, "error_code", content))
        elif btype == "text":
            for c in getattr(block, "citations", None) or []:
                url = getattr(c, "url", None)
                if url:
                    hits.append(SearchHit(url, getattr(c, "title", "") or ""))
    return hits


class LLM:
    def __init__(self, cfg, client: anthropic.Anthropic | None = None):
        self.cfg = cfg
        if client is None:
            key = cfg.secrets.anthropic_api_key
            client = anthropic.Anthropic(
                api_key=key.get_secret_value() if key else None, max_retries=4
            )
        self.client = client

    # ---- core ---------------------------------------------------------------
    def _stream(self, model: str, **kwargs: Any) -> Any:
        use_fallback = self.cfg.llm.refusal_fallback and model in FALLBACK_MODELS
        if use_fallback:
            with self.client.beta.messages.stream(
                model=model, betas=[FALLBACK_BETA], fallbacks="default", **kwargs
            ) as stream:
                return stream.get_final_message()
        with self.client.messages.stream(model=model, **kwargs) as stream:
            return stream.get_final_message()

    def call(
        self,
        *,
        system: str,
        messages: list[dict],
        model: str | None = None,
        tools: list[dict] | None = None,
        schema: dict | None = None,
        effort: str | None = None,
        max_tokens: int | None = None,
    ) -> LLMResult:
        model = model or self.cfg.llm.draft_model
        output_config: dict[str, Any] = {}
        if effort or (model == self.cfg.llm.draft_model and self.cfg.llm.effort):
            output_config["effort"] = effort or self.cfg.llm.effort
        if schema is not None:
            output_config["format"] = {"type": "json_schema", "schema": schema}

        kwargs: dict[str, Any] = {
            "max_tokens": max_tokens or self.cfg.llm.max_tokens,
            "system": system,
            "messages": list(messages),
        }
        if output_config:
            kwargs["output_config"] = output_config
        if tools:
            kwargs["tools"] = tools

        hits: list[SearchHit] = []
        for _ in range(MAX_CONTINUATIONS + 1):
            msg = self._stream(model, **kwargs)
            hits.extend(_hits_of(msg))
            if msg.stop_reason == "refusal":
                details = getattr(msg, "stop_details", None)
                raise LLMRefusal(f"Model declined: {getattr(details, 'category', None)}")
            if msg.stop_reason == "pause_turn":
                kwargs["messages"] = kwargs["messages"] + [
                    {"role": "assistant", "content": msg.content}
                ]
                continue
            if msg.stop_reason == "max_tokens":
                raise LLMError("Hit max_tokens; raise llm.max_tokens in config.yaml")
            return LLMResult(_text_of(msg), msg, hits)
        raise LLMError("Too many pause_turn continuations")

    # ---- helpers ------------------------------------------------------------
    def structured(
        self,
        model_cls: type[T],
        *,
        system: str,
        user: str | list[dict],
        model: str | None = None,
        effort: str | None = None,
        history: list[dict] | None = None,
    ) -> T:
        content = user if isinstance(user, list) else [{"type": "text", "text": user}]
        messages = list(history or []) + [{"role": "user", "content": content}]
        result = self.call(system=system, messages=messages, model=model, effort=effort,
                           schema=strict_json_schema(model_cls))
        try:
            return model_cls.model_validate_json(result.text)
        except ValueError as exc:
            raise LLMError(f"Model returned invalid {model_cls.__name__}: {exc}") from exc

    def web_research(self, *, system: str, user: str) -> LLMResult:
        tools = [{
            "type": self.cfg.llm.web_search_tool,
            "name": "web_search",
            "max_uses": self.cfg.llm.web_search_max_uses,
        }]
        if self.cfg.llm.web_fetch_tool:  # only fetches URLs already in the conversation
            tools.append({
                "type": self.cfg.llm.web_fetch_tool,
                "name": "web_fetch",
                "max_uses": self.cfg.llm.web_fetch_max_uses,
            })
        return self.call(system=system, messages=[{"role": "user", "content": user}],
                         tools=tools)


def image_block(png_path: str | Path) -> dict:
    data = base64.standard_b64encode(Path(png_path).read_bytes()).decode("ascii")
    return {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                        "data": data}}


def dumps(obj: Any) -> str:
    """Stable JSON for prompts (sorted keys keep the prompt cache-friendly)."""
    if isinstance(obj, BaseModel):
        obj = obj.model_dump(mode="json")
    return json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True)
