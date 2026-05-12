# ============================================================
# File:        src/asvz_app/threading_bridge.py
# Version:     0.1.0
# Description: qasync setup and a small run_in_executor helper.
# Author:      Nils Achermann
# ============================================================

from __future__ import annotations

import asyncio
from typing import Callable, TypeVar

T = TypeVar("T")


async def run_in_executor(fn: Callable[..., T], *args, **kwargs) -> T:
    """Offload a blocking callable to the default thread executor."""
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(None, lambda: fn(*args, **kwargs))
