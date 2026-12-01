from __future__ import annotations

import sys

_ORANGE = "\033[38;5;208m"
_RESET = "\033[0m"


def print_deprecation(message: str) -> None:
    """Print an orange-colored ``DeprecationWarning: <message>`` line to stderr."""
    print(_ORANGE + "DeprecationWarning: " + message + _RESET, file=sys.stderr)
