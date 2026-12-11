from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from lkr.auth_service import init_sdk
    from lkr.extended_sdk_methods import ExtendedLooker40SDK
    from lkr.tools.classes import UserAttributeUpdater

__all__ = ["ExtendedLooker40SDK", "UserAttributeUpdater", "init_sdk"]

_LAZY_EXPORTS: dict[str, str] = {
    "ExtendedLooker40SDK": "lkr.extended_sdk_methods",
    "UserAttributeUpdater": "lkr.tools.classes",
    "init_sdk": "lkr.auth_service",
}


def __getattr__(name: str) -> object:
    if mod_name := _LAZY_EXPORTS.get(name):
        import importlib

        val = getattr(importlib.import_module(mod_name), name)
        globals()[name] = val
        return val
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
