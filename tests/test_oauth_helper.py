from datetime import UTC, datetime
from urllib.parse import parse_qs, urlparse

import httpx
import respx

from autopost.oauth_helper import build_auth_url, exchange_code, store_token

from .conftest import FakeStore


def test_auth_url(cfg):
    url = build_auth_url(cfg, "cid", "st4te")
    parsed = urlparse(url)
    q = {k: v[0] for k, v in parse_qs(parsed.query).items()}
    assert parsed.netloc == "www.linkedin.com" and parsed.path == "/oauth/v2/authorization"
    assert q == {"response_type": "code", "client_id": "cid",
                 "redirect_uri": "http://localhost:8765/callback", "state": "st4te",
                 "scope": "openid profile w_member_social"}


@respx.mock
def test_exchange_code(cfg):
    route = respx.post("https://www.linkedin.com/oauth/v2/accessToken").mock(
        return_value=httpx.Response(200, json={"access_token": "AQ1", "expires_in": 5184000}))
    out = exchange_code(cfg, "the-code", "cid", "sec", http=httpx.Client())
    assert out["access_token"] == "AQ1"
    form = parse_qs(route.calls.last.request.content.decode())
    assert form["grant_type"] == ["authorization_code"] and form["code"] == ["the-code"]
    assert form["redirect_uri"] == ["http://localhost:8765/callback"]


def test_store_token():
    store = FakeStore()
    exp = store_token(store, {"access_token": "AQ1", "expires_in": 86400},
                      "urn:li:person:x", now=datetime(2026, 11, 26, tzinfo=UTC))
    assert exp.startswith("2026-11-27")
    assert store.values == {"linkedin_access_token": "AQ1",
                            "linkedin_token_expires_at": exp,
                            "linkedin_person_urn": "urn:li:person:x"}
