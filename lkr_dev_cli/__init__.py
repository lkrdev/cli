from __future__ import annotations

from typing import TYPE_CHECKING

from lkr import __all__ as __all__
from lkr import __getattr__ as __getattr__

if TYPE_CHECKING:
    from lkr.auth_service import init_sdk as init_sdk
    from lkr.extended_sdk_methods import ExtendedLooker40SDK as ExtendedLooker40SDK
    from lkr.tools.classes import UserAttributeUpdater as UserAttributeUpdater
