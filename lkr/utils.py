import os
import shutil
import subprocess
from collections.abc import Mapping, Sequence

from lkr.logger import logger

_MISSING = object()


def resolve_gcp_token(explicit_token: str | None = None) -> str:
    token = (
        explicit_token
        or os.getenv("GCP_ACCESS_TOKEN")
        or os.getenv("GOOGLE_OAUTH_ACCESS_TOKEN")
    )
    if token:
        return token.strip()
    gcloud_bin = shutil.which("gcloud") or "gcloud"
    for cmd in (
        [gcloud_bin, "auth", "application-default", "print-access-token"],
        [gcloud_bin, "auth", "print-access-token"],
    ):
        try:
            proc = subprocess.run(
                cmd, capture_output=True, text=True, check=False, timeout=15
            )
            if proc.returncode == 0 and proc.stdout.strip():
                return proc.stdout.strip()
        except Exception as e:  # noqa: BLE001
            logger.debug(f"gcloud token probe notice ({cmd[0]}): {e}")
    raise ValueError(
        "No GCP access token available. Pass --gcp-token or set GCP_ACCESS_TOKEN."
    )


def deep_get(
    obj: object, path: str | Sequence[str | int], default: object = None
) -> object:
    """Traverse dicts, sequences, and object attributes by dotted string or key sequence."""
    keys = path.split(".") if isinstance(path, str) else path
    cur = obj
    for key in keys:
        if cur is None:
            return default
        if isinstance(cur, Mapping):
            cur = cur.get(key, _MISSING)
        elif isinstance(cur, Sequence) and not isinstance(cur, (str, bytes)):
            try:
                idx = int(key)
                cur = cur[idx] if -len(cur) <= idx < len(cur) else _MISSING
            except (ValueError, TypeError):
                cur = getattr(cur, str(key), _MISSING)
        else:
            cur = getattr(cur, str(key), _MISSING)
        if cur is _MISSING:
            return default
    return cur
