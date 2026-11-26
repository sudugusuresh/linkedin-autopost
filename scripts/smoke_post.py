"""One manual LinkedIn test post to *Connections only* with a throwaway image.

    python scripts/smoke_post.py            # asks "Type YES to post:" before posting
    python scripts/smoke_post.py --check    # only calls /v2/userinfo, posts nothing

This is the only place besides bot.py's Approve handler allowed to call create_post.
"""

from __future__ import annotations

import argparse
import struct
import sys
import tempfile
import zlib
from datetime import datetime
from pathlib import Path

from autopost.config import load, mask, setup_logging
from autopost.linkedin_api import TokenExpired, client_from_config, post_url


def throwaway_png(path: Path, w: int = 1080, h: int = 1350) -> Path:
    """A plain gradient PNG built with the standard library only."""
    rows = bytearray()
    for y in range(h):
        rows.append(0)  # filter type 0
        t = y / h
        r, g, b = int(79 + (6 - 79) * t), int(70 + (182 - 70) * t), int(229 + (212 - 229) * t)
        rows.extend(bytes((r, g, b)) * w)

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF))

    png = (b"\x89PNG\r\n\x1a\n"
           + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(bytes(rows), 9))
           + chunk(b"IEND", b""))
    path.write_bytes(png)
    return path


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="userinfo only, no post")
    args = ap.parse_args()
    setup_logging()
    cfg = load()
    cfg.secrets.require("linkedin_access_token")
    print(f"Token {mask(cfg.secrets.linkedin_access_token)}, "
          f"expires {cfg.secrets.linkedin_token_expires_at}, "
          f"author {cfg.secrets.linkedin_person_urn}, LinkedIn-Version {cfg.linkedin.version}")
    li = client_from_config(cfg)
    try:
        info = li.userinfo()
        print(f"userinfo OK: {info.get('name')} (sub {info.get('sub')})")
        if args.check:
            return 0
        text = (f"🧪 Test post from my automation pipeline ({datetime.now():%d %b %Y %H:%M}). "
                "Please ignore - checking the API connection. #Automation #Test")
        print("\nAbout to post to CONNECTIONS ONLY:\n" + text)
        if input("\nType YES to post: ").strip() != "YES":
            print("Not posted.")
            return 1
        with tempfile.TemporaryDirectory() as tmp:
            png = throwaway_png(Path(tmp) / "smoke.png")
            image_urn = li.upload_image(png)
            urn = li.create_post(text, image_urn, "Plain indigo to cyan gradient test image",
                                 "CONNECTIONS")
        print(f"Posted: {post_url(urn)}\n(Delete it by hand on LinkedIn when done.)")
        return 0
    except TokenExpired:
        print("Token rejected. Run: python -m autopost.oauth_helper")
        return 2
    finally:
        li.close()


if __name__ == "__main__":
    sys.exit(main())
