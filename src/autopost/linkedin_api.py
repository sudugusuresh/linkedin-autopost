"""LinkedIn REST client: userinfo, image upload, create post.

Shapes verified against learn.microsoft.com/linkedin (2026-11-26):
- GET  {api}/v2/userinfo                              -> {"sub", "name", ...}
- POST {api}/rest/images?action=initializeUpload      body {"initializeUploadRequest": {"owner"}}
       -> {"value": {"uploadUrl", "image", "uploadUrlExpiresAt"}}
- PUT  <uploadUrl> with the raw bytes (Bearer token)
- GET  {api}/rest/images/{urlencoded urn}             -> {"status": WAITING_UPLOAD|PROCESSING|
       AVAILABLE|PROCESSING_FAILED}. A token with only w_member_social gets 403 here, so
       polling treats 403 as "cannot check" and continues after a short wait.
- POST {api}/rest/posts -> 201, post id in the `x-restli-id` header.
Every /rest call sends `LinkedIn-Version: YYYYMM` and `X-Restli-Protocol-Version: 2.0.0`.

There is intentionally NO delete function in this module. Do not add one.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from pathlib import Path
from typing import Literal
from urllib.parse import quote

import httpx

from autopost.li_text import to_little

log = logging.getLogger(__name__)

Visibility = Literal["CONNECTIONS", "PUBLIC"]


class LinkedInError(RuntimeError):
    def __init__(self, message: str, status: int | None = None, body: str | None = None):
        super().__init__(message)
        self.status = status
        self.body = body


class TokenExpired(LinkedInError):
    """401 from LinkedIn: re-run `python -m autopost.oauth_helper`."""


def post_url(post_urn: str) -> str:
    return f"https://www.linkedin.com/feed/update/{post_urn}/"


class LinkedInClient:
    def __init__(
        self,
        token: str | Callable[[], str],
        *,
        version: str,
        api_base: str = "https://api.linkedin.com",
        person_urn: str | None = None,
        http: httpx.Client | None = None,
        poll_seconds: float = 2.0,
        poll_timeout: float = 60.0,
        sleep: Callable[[float], None] = time.sleep,
    ):
        if not version or not version.isdigit() or len(version) != 6:
            raise ValueError(f"linkedin.version must be YYYYMM, got {version!r}")
        self._token = token
        self.version = version
        self.api_base = api_base.rstrip("/")
        self.person_urn = person_urn
        self._http = http or httpx.Client(timeout=httpx.Timeout(30.0, connect=10.0))
        self.poll_seconds = poll_seconds
        self.poll_timeout = poll_timeout
        self._sleep = sleep

    # ---- plumbing ------------------------------------------------------------
    def _bearer(self) -> str:
        token = self._token() if callable(self._token) else self._token
        if not token:
            raise TokenExpired("No LinkedIn access token configured")
        return token

    def _rest_headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {self._bearer()}",
            "LinkedIn-Version": self.version,
            "X-Restli-Protocol-Version": "2.0.0",
            "Content-Type": "application/json",
        }

    @staticmethod
    def _check(resp: httpx.Response, what: str, ok: tuple[int, ...] = (200, 201)) -> None:
        if resp.status_code in ok:
            return
        body = resp.text[:500]
        if resp.status_code == 401:
            raise TokenExpired(f"{what}: LinkedIn token rejected (401)", 401, body)
        raise LinkedInError(f"{what} failed: HTTP {resp.status_code}: {body}",
                            resp.status_code, body)

    # ---- identity ------------------------------------------------------------
    def userinfo(self) -> dict:
        resp = self._http.get(
            f"{self.api_base}/v2/userinfo",
            headers={"Authorization": f"Bearer {self._bearer()}"},
        )
        self._check(resp, "userinfo")
        return resp.json()

    def _owner(self) -> str:
        if self.person_urn:
            return self.person_urn
        self.person_urn = f"urn:li:person:{self.userinfo()['sub']}"
        return self.person_urn

    # ---- images --------------------------------------------------------------
    def upload_image(self, png_path: str | Path) -> str:
        """initializeUpload -> PUT bytes -> poll until AVAILABLE. Returns urn:li:image:..."""
        data = Path(png_path).read_bytes()
        resp = self._http.post(
            f"{self.api_base}/rest/images",
            params={"action": "initializeUpload"},
            headers=self._rest_headers(),
            json={"initializeUploadRequest": {"owner": self._owner()}},
        )
        self._check(resp, "images.initializeUpload")
        value = resp.json()["value"]
        upload_url, image_urn = value["uploadUrl"], value["image"]

        put = self._http.put(
            upload_url,
            content=data,
            headers={
                "Authorization": f"Bearer {self._bearer()}",
                "Content-Type": "application/octet-stream",
            },
        )
        self._check(put, "image upload", ok=(200, 201))
        self.wait_for_image(image_urn)
        return image_urn

    def image_status(self, image_urn: str) -> str | None:
        """Returns the status string, or None when the token can't read images (403)."""
        resp = self._http.get(
            f"{self.api_base}/rest/images/{quote(image_urn, safe='')}",
            headers=self._rest_headers(),
        )
        if resp.status_code == 403:
            return None
        self._check(resp, "images.get")
        return resp.json().get("status")

    def wait_for_image(self, image_urn: str) -> None:
        deadline = time.monotonic() + self.poll_timeout
        while True:
            status = self.image_status(image_urn)
            if status is None:
                log.info("image status not readable with w_member_social; waiting %ss",
                         self.poll_seconds * 2)
                self._sleep(self.poll_seconds * 2)
                return
            if status == "AVAILABLE":
                return
            if status == "PROCESSING_FAILED":
                raise LinkedInError(f"LinkedIn could not process image {image_urn}")
            if time.monotonic() >= deadline:
                raise LinkedInError(f"Image {image_urn} still {status} after "
                                    f"{self.poll_timeout}s")
            self._sleep(self.poll_seconds)

    # ---- posts ---------------------------------------------------------------
    def create_post(
        self,
        text: str,
        image_urn: str | None,
        alt_text: str | None,
        visibility: Visibility = "CONNECTIONS",
    ) -> str:
        """Publish immediately. ONLY call from the Approve handler in bot.py."""
        if visibility not in ("CONNECTIONS", "PUBLIC"):
            raise ValueError(f"bad visibility {visibility!r}")
        body: dict = {
            "author": self._owner(),
            "commentary": to_little(text),
            "visibility": visibility,
            "distribution": {
                "feedDistribution": "MAIN_FEED",
                "targetEntities": [],
                "thirdPartyDistributionChannels": [],
            },
            "lifecycleState": "PUBLISHED",
            "isReshareDisabledByAuthor": False,
        }
        if image_urn:
            media: dict = {"id": image_urn}
            if alt_text:
                media["altText"] = alt_text[:4086]
            body["content"] = {"media": media}
        resp = self._http.post(f"{self.api_base}/rest/posts", headers=self._rest_headers(),
                               json=body)
        self._check(resp, "posts.create", ok=(201,))
        post_urn = resp.headers.get("x-restli-id")
        if not post_urn:
            raise LinkedInError("Post created but no x-restli-id header returned", 201)
        return post_urn

    def close(self) -> None:
        self._http.close()


def client_from_config(cfg) -> LinkedInClient:
    """Build a client whose token is re-read from the secret store on every call."""

    def token() -> str:
        secrets = cfg.reload_secrets()
        tok = secrets.linkedin_access_token
        return tok.get_secret_value() if tok else ""

    return LinkedInClient(
        token,
        version=cfg.linkedin.version,
        api_base=cfg.linkedin.api_base,
        person_urn=cfg.secrets.linkedin_person_urn,
        poll_seconds=cfg.linkedin.image_poll_seconds,
        poll_timeout=cfg.linkedin.image_poll_timeout,
    )
