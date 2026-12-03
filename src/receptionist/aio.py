"""Running async code from a synchronous entry point."""

import asyncio
import sys
from collections.abc import Coroutine
from typing import Any


def run[T](main: Coroutine[Any, Any, T]) -> T:
    """Like asyncio.run, but psycopg's async mode cannot use Windows' default event loop."""
    loop_factory = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    return asyncio.run(main, loop_factory=loop_factory)
