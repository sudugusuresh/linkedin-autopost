"""Secret storage: AWS SSM Parameter Store (SecureString) or a local .env file.

Secret names are short keys such as ``linkedin_access_token``. In SSM they live at
``/autopost/<key>``; in .env they are upper-cased (``LINKEDIN_ACCESS_TOKEN``).
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Protocol

SECRET_KEYS: tuple[str, ...] = (
    "anthropic_api_key",
    "linkedin_client_id",
    "linkedin_client_secret",
    "linkedin_access_token",
    "linkedin_token_expires_at",
    "linkedin_person_urn",
    "telegram_bot_token",
    "telegram_chat_id",
)


class SecretStore(Protocol):
    def get(self, key: str) -> str | None: ...

    def get_many(self, keys: tuple[str, ...] | list[str]) -> dict[str, str | None]: ...

    def put(self, key: str, value: str) -> None: ...


class SSMSecretStore:
    """Reads/writes SecureString parameters under a prefix (default ``/autopost/``).

    Credentials come from the EC2 instance role (or your local AWS CLI profile);
    no access keys are stored by this code.
    """

    def __init__(self, prefix: str = "/autopost/", region: str | None = None, client: Any = None):
        if not prefix.endswith("/"):
            prefix += "/"
        self.prefix = prefix
        if client is None:
            import boto3

            client = boto3.client("ssm", region_name=region)
        self._ssm = client

    def _name(self, key: str) -> str:
        return f"{self.prefix}{key}"

    def get(self, key: str) -> str | None:
        try:
            resp = self._ssm.get_parameter(Name=self._name(key), WithDecryption=True)
        except self._ssm.exceptions.ParameterNotFound:
            return None
        return resp["Parameter"]["Value"]

    def get_many(self, keys: tuple[str, ...] | list[str]) -> dict[str, str | None]:
        out: dict[str, str | None] = {k: None for k in keys}
        keys = list(keys)
        for i in range(0, len(keys), 10):  # GetParameters accepts at most 10 names
            chunk = keys[i : i + 10]
            resp = self._ssm.get_parameters(
                Names=[self._name(k) for k in chunk], WithDecryption=True
            )
            for p in resp.get("Parameters", []):
                out[p["Name"][len(self.prefix) :]] = p["Value"]
        return out

    def put(self, key: str, value: str) -> None:
        self._ssm.put_parameter(
            Name=self._name(key), Value=value, Type="SecureString", Overwrite=True
        )


class EnvSecretStore:
    """Local development: values come from environment variables / a .env file."""

    def __init__(self, env_path: str | Path = ".env"):
        self.env_path = Path(env_path)
        if self.env_path.exists():
            from dotenv import load_dotenv

            load_dotenv(self.env_path, override=False)

    @staticmethod
    def _var(key: str) -> str:
        return key.upper()

    def get(self, key: str) -> str | None:
        value = os.environ.get(self._var(key))
        return value or None

    def get_many(self, keys: tuple[str, ...] | list[str]) -> dict[str, str | None]:
        return {k: self.get(k) for k in keys}

    def put(self, key: str, value: str) -> None:
        from dotenv import set_key

        self.env_path.touch(exist_ok=True)
        set_key(str(self.env_path), self._var(key), value, quote_mode="never")
        os.environ[self._var(key)] = value


def make_store(env: str | None = None, *, prefix: str = "/autopost/", region: str | None = None,
               env_path: str | Path = ".env") -> SecretStore:
    """``env='aws'`` -> SSM, anything else -> .env. Defaults to $AUTOPOST_ENV."""
    env = (env or os.environ.get("AUTOPOST_ENV") or "local").lower()
    if env == "aws":
        return SSMSecretStore(prefix=prefix, region=region)
    return EnvSecretStore(env_path)
