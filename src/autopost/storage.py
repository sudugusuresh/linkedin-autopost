"""Artifact storage: keep run files on local disk, or push them to S3.

Flip with config.yaml `storage.backend: local | s3`.

- Files are always produced in the local working folder first
  (data_dir / storage.run_dir_pattern), because Playwright, the vision check and the
  LinkedIn upload all need a real file.
- `persist(path)` returns the reference stored in the database:
      local -> the absolute file path
      s3    -> "s3://<bucket>/<prefix><path relative to data_dir>" (same folder layout);
               the local copy is removed unless storage.s3.keep_local_copy is true
- `fetch(ref)` turns a reference back into a local file (S3 objects are downloaded into
  data_dir/cache/ once and reused).
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from autopost.config import AppConfig

log = logging.getLogger(__name__)

S3_SCHEME = "s3://"


def is_s3(ref: str | None) -> bool:
    return bool(ref) and ref.startswith(S3_SCHEME)


def split_s3(ref: str) -> tuple[str, str]:
    bucket, _, key = ref[len(S3_SCHEME):].partition("/")
    if not bucket or not key:
        raise ValueError(f"bad S3 reference {ref!r}")
    return bucket, key


class Storage:
    def __init__(self, cfg: AppConfig, s3_client: Any = None):
        self.cfg = cfg
        self.backend = cfg.storage.backend
        self._s3 = s3_client

    @property
    def s3(self) -> Any:
        if self._s3 is None:
            import boto3

            self._s3 = boto3.client("s3", region_name=self.cfg.storage.s3.region
                                    or self.cfg.aws.region)
        return self._s3

    # ---- references -------------------------------------------------------------
    def key_for(self, path: Path) -> str:
        """S3 key mirroring the local layout: <prefix><path relative to data_dir>."""
        rel = Path(path).resolve().relative_to(self.cfg.data_path.resolve()).as_posix()
        prefix = self.cfg.storage.s3.prefix
        if prefix and not prefix.endswith("/"):
            prefix += "/"
        return f"{prefix}{rel}"

    def persist(self, path: str | Path) -> str:
        path = Path(path)
        if self.backend == "local":
            return str(path)
        s3cfg = self.cfg.storage.s3
        key = self.key_for(path)
        extra = {"ContentType": _content_type(path)}
        self.s3.upload_file(str(path), s3cfg.bucket, key, ExtraArgs=extra)
        ref = f"{S3_SCHEME}{s3cfg.bucket}/{key}"
        log.info("stored %s", ref)
        if not s3cfg.keep_local_copy:
            path.unlink(missing_ok=True)
        return ref

    def persist_all(self, paths: list[Path]) -> dict[str, str]:
        return {p.name: self.persist(p) for p in paths if p.exists()}

    def fetch(self, ref: str | None) -> Path | None:
        """Local file for a stored reference (downloads from S3 when needed)."""
        if not ref:
            return None
        if not is_s3(ref):
            return Path(ref)
        bucket, key = split_s3(ref)
        local = self.cfg.data_path / "cache" / bucket / key
        if not local.exists():
            local.parent.mkdir(parents=True, exist_ok=True)
            self.s3.download_file(bucket, key, str(local))
        return local


def _content_type(path: Path) -> str:
    return {".png": "image/png", ".html": "text/html; charset=utf-8",
            ".json": "application/json"}.get(path.suffix.lower(), "application/octet-stream")
