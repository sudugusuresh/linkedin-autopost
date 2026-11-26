"""One-time (every ~60 days) LinkedIn OAuth on your laptop.

    python -m autopost.oauth_helper              # store per AUTOPOST_ENV (.env locally)
    python -m autopost.oauth_helper --store ssm  # push token to SSM for the EC2 bot

Flow (learn.microsoft.com/linkedin/shared/authentication/authorization-code-flow):
1. open https://www.linkedin.com/oauth/v2/authorization?response_type=code&client_id=..
   &redirect_uri=..&state=<random>&scope=openid%20profile%20w_member_social
2. local server on localhost:8765/callback receives ?code=..&state=.. (state is checked)
3. POST https://www.linkedin.com/oauth/v2/accessToken (form-encoded) -> access_token, expires_in
4. GET /v2/userinfo -> sub -> urn:li:person:<sub>
5. store linkedin_access_token / linkedin_token_expires_at / linkedin_person_urn
"""

from __future__ import annotations

import argparse
import http.server
import secrets as pysecrets
import threading
import webbrowser
from datetime import UTC, datetime, timedelta
from urllib.parse import parse_qs, urlencode, urlparse

import httpx

from autopost.config import AppConfig, load, mask
from autopost.linkedin_api import LinkedInClient
from autopost.secrets import make_store


def build_auth_url(cfg: AppConfig, client_id: str, state: str) -> str:
    params = {
        "response_type": "code",
        "client_id": client_id,
        "redirect_uri": cfg.linkedin.redirect_uri,
        "state": state,
        "scope": " ".join(cfg.linkedin.scopes),
    }
    return f"{cfg.linkedin.oauth_base}/authorization?{urlencode(params)}"


def exchange_code(cfg: AppConfig, code: str, client_id: str, client_secret: str,
                  http: httpx.Client | None = None) -> dict:
    http = http or httpx.Client(timeout=30)
    resp = http.post(
        f"{cfg.linkedin.oauth_base}/accessToken",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "client_id": client_id,
            "client_secret": client_secret,
            "redirect_uri": cfg.linkedin.redirect_uri,
        },
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    if resp.status_code != 200:
        raise RuntimeError(f"Token exchange failed: HTTP {resp.status_code}: {resp.text[:300]}")
    return resp.json()


class _CallbackResult:
    def __init__(self) -> None:
        self.params: dict[str, str] = {}
        self.done = threading.Event()


def _make_handler(result: _CallbackResult, path: str):
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path != path:
                self.send_response(404)
                self.end_headers()
                return
            result.params = {k: v[0] for k, v in parse_qs(parsed.query).items()}
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(
                b"<h2>LinkedIn authorisation received.</h2><p>You can close this tab.</p>"
            )
            result.done.set()

        def log_message(self, *args):  # keep the code out of the console
            pass

    return Handler


def wait_for_callback(redirect_uri: str, timeout: float = 300) -> dict[str, str]:
    parsed = urlparse(redirect_uri)
    result = _CallbackResult()
    server = http.server.HTTPServer(
        (parsed.hostname or "localhost", parsed.port or 8765),
        _make_handler(result, parsed.path or "/callback"),
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        if not result.done.wait(timeout):
            raise TimeoutError("No OAuth callback received within 5 minutes")
    finally:
        server.shutdown()
    return result.params


def store_token(store, token_resp: dict, person_urn: str, now: datetime | None = None) -> str:
    now = now or datetime.now(UTC)
    expires_at = (now + timedelta(seconds=int(token_resp.get("expires_in", 5184000)))).isoformat()
    store.put("linkedin_access_token", token_resp["access_token"])
    store.put("linkedin_token_expires_at", expires_at)
    store.put("linkedin_person_urn", person_urn)
    return expires_at


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="LinkedIn OAuth -> store token")
    ap.add_argument("--store", choices=["ssm", "env"], default=None,
                    help="where to save the token (default: AUTOPOST_ENV; aws=ssm)")
    ap.add_argument("--no-browser", action="store_true", help="print the URL instead")
    args = ap.parse_args(argv)

    cfg = load()
    store_env = {"ssm": "aws", "env": "local"}.get(args.store or "", cfg.env)
    store = make_store(store_env, prefix=cfg.aws.ssm_prefix, region=cfg.aws.region,
                       env_path=cfg.root / ".env")
    client_id = store.get("linkedin_client_id") or (
        cfg.secrets.linkedin_client_id.get_secret_value() if cfg.secrets.linkedin_client_id
        else None)
    client_secret = store.get("linkedin_client_secret") or (
        cfg.secrets.linkedin_client_secret.get_secret_value()
        if cfg.secrets.linkedin_client_secret else None)
    if not client_id or not client_secret:
        raise SystemExit("linkedin_client_id / linkedin_client_secret are not set")

    state = pysecrets.token_urlsafe(24)
    url = build_auth_url(cfg, client_id, state)
    print("Opening LinkedIn to authorise. If no browser opens, visit:\n", url)
    if not args.no_browser:
        webbrowser.open(url)

    params = wait_for_callback(cfg.linkedin.redirect_uri)
    if "error" in params:
        raise SystemExit(f"LinkedIn returned an error: {params.get('error')}: "
                         f"{params.get('error_description')}")
    if not pysecrets.compare_digest(params.get("state", ""), state):
        raise SystemExit("State mismatch: possible CSRF, aborting.")

    token_resp = exchange_code(cfg, params["code"], client_id, client_secret)
    li = LinkedInClient(token_resp["access_token"], version=cfg.linkedin.version,
                        api_base=cfg.linkedin.api_base)
    sub = li.userinfo()["sub"]
    person_urn = f"urn:li:person:{sub}"
    expires_at = store_token(store, token_resp, person_urn)
    where = "SSM " + cfg.aws.ssm_prefix if store_env == "aws" else ".env"
    print(f"Saved to {where}: token {mask(token_resp['access_token'])}, "
          f"expires {expires_at}, author {person_urn}")
    if token_resp.get("refresh_token"):
        print("Note: a refresh token was issued but this tool re-authorises instead.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
