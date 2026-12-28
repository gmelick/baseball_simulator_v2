"""Check step: turn a feed value into a typed value, with a missing value as ``None``.

The MLB Stats API and the Baseball Savant files send a missing number as an
empty string, ``None`` or (through pandas) a ``NaN`` float. Each converter maps
those to ``None``, so the row builders need no special case.

Two integer converters exist, because two kinds of source exist:

- :func:`to_int` goes through ``float``, so the text ``"3.0"`` reads 3. The
  Savant CSV files and the pitch feed need it.
- :func:`int_or_none` reads a text only when it is a whole number: the text
  ``"3.0"`` reads ``None``. It cuts a float to its whole part. The schedule, the
  box score and the bullpen load use it. :func:`int_or_zero` is the same
  converter with 0 for a missing value.

:func:`to_utc` reads a time. A time with no zone is UTC.

Every part of the program imports its converters from here: the loaders,
the odds provider, the replay store, the simulation set-up and the API. The module
imports only the standard library.
"""

from __future__ import annotations

import math
from datetime import UTC, datetime
from typing import Any


def to_float(v: Any) -> float | None:
    """Convert a feed value to float; return None for empty/missing/NaN."""
    if v is None or v == "" or (isinstance(v, float) and math.isnan(v)):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def to_int(v: Any) -> int | None:
    """Convert a feed value to an int through :func:`to_float`; return None when that fails."""
    f = to_float(v)
    return None if f is None else int(f)


def to_bool(v: Any) -> bool:
    """Convert a feed value to a bool: 'true', '1' and 'yes' are True, and None is False."""
    if isinstance(v, bool):
        return v
    if isinstance(v, str):
        return v.strip().lower() in ("true", "1", "yes")
    return bool(v) if v is not None else False


def to_str(v: Any) -> str | None:
    """Convert a feed value to a stripped string; return None when it is empty."""
    if v is None or v == "":
        return None
    s = str(v).strip()
    return s if s else None


def int_or_none(v: Any) -> int | None:
    """``v`` as an int; None when it is missing, blank, a NaN or a text that is no whole number."""
    try:
        return None if v is None or v == "" else int(v)
    except (TypeError, ValueError):
        return None


def int_or_zero(v: Any) -> int:
    """``v`` as an int; 0 when :func:`int_or_none` gives None."""
    return int_or_none(v) or 0


def to_utc(v: Any) -> datetime | None:
    """``v`` as a datetime with a zone; None when it is not a datetime or ISO 8601 text.

    A value with no zone is read as UTC. A value with a zone keeps it.
    """
    if isinstance(v, str):
        try:
            v = datetime.fromisoformat(v.strip())
        except ValueError:
            return None
    if not isinstance(v, datetime):
        return None
    return v if v.tzinfo is not None else v.replace(tzinfo=UTC)
