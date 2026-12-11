from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Literal


@dataclass
class LookerApiKey:
    client_id: str
    client_secret: str
    base_url: str
    verify_ssl: bool = True

    def __post_init__(self) -> None:
        for field_name in ("client_id", "client_secret", "base_url"):
            val = getattr(self, field_name)
            if not isinstance(val, str) or not val:
                raise ValueError(f"{field_name} must be a non-empty string")

    @classmethod
    def from_env(cls) -> LookerApiKey | None:
        client_id = os.environ.get("LOOKERSDK_CLIENT_ID")
        client_secret = os.environ.get("LOOKERSDK_CLIENT_SECRET")
        base_url = os.environ.get("LOOKERSDK_BASE_URL")
        if not (client_id and client_secret and base_url):
            return None
        verify_ssl = os.environ.get("LOOKERSDK_VERIFY_SSL", "true").lower() not in (
            "false",
            "0",
            "f",
        )
        return cls(
            client_id=client_id,
            client_secret=client_secret,
            base_url=base_url,
            verify_ssl=verify_ssl,
        )


@dataclass
class LkrCtxObj:
    api_key: LookerApiKey | None = None
    force_oauth: bool = False
    use_production: bool = True
    oauth_account: str | None = None
    base_url: str | None = None

    @property
    def use_sdk(self) -> Literal["oauth", "api_key"]:
        if self.force_oauth:
            return "oauth"
        return "api_key" if self.api_key else "oauth"

    def __post_init__(self) -> None:
        self.api_key = self.api_key or LookerApiKey.from_env()
        if not self.base_url and self.api_key:
            self.base_url = self.api_key.base_url
