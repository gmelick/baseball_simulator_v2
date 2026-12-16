"""Load step 2: read the bundle's documents, and the lookups the draws apply to them.

The reference tables (the intentional-walk rates and the venue run factors), the park
geometry's sector grid, carry model and season groups, and the receiving zone cells. The
fence stage and the pitch-result draw apply these lookups at draw time.
``export_park_geometry`` and ``export_catcher_receiving`` import them from here.
"""

from __future__ import annotations

import json
import os
from typing import Any

import numpy as np


def read_json(art_dir: str, name: str) -> Any:
    """The JSON document ``name`` in ``art_dir``, or None when the file is absent."""
    path = os.path.join(art_dir, name)
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


PARK_SECTOR_DEG = 10


PARK_SPRAY_MIN = -55.0


PARK_SPRAY_MAX = 55.0


PARK_N_SECTORS = int(round((PARK_SPRAY_MAX - PARK_SPRAY_MIN) / PARK_SECTOR_DEG))


def park_sector(spray: float) -> int:
    """The sector index (0 .. PARK_N_SECTORS-1) of a field-side spray angle."""
    s = (float(spray) - PARK_SPRAY_MIN) / PARK_SECTOR_DEG
    return int(min(max(int(np.floor(s)), 0), PARK_N_SECTORS - 1))


def sector_of(
    spray: np.ndarray,
    spray_min: float = PARK_SPRAY_MIN,
    sector_deg: float = PARK_SECTOR_DEG,
    n_sectors: int = PARK_N_SECTORS,
) -> np.ndarray:
    """The sector index of every spray angle: ``floor((spray - spray_min) / sector_deg)``,
    clamped to the grid."""
    s = np.floor((np.asarray(spray, dtype=np.float64) - spray_min) / sector_deg)
    return np.clip(s, 0, n_sectors - 1).astype(np.int64)


def sector_midpoint(sec: int, spray_min: float, sector_deg: float) -> float:
    """The field-side angle at the middle of a sector."""
    return float(spray_min) + (int(sec) + 0.5) * float(sector_deg)


def carry_design(ev: np.ndarray, la: np.ndarray) -> np.ndarray:
    """The carry model's design matrix, in the order of ``export_park_geometry.CARRY_FEATURES``."""
    ev = np.asarray(ev, dtype=np.float64)
    la = np.asarray(la, dtype=np.float64)
    return np.column_stack([np.ones_like(ev), ev, la, la * la, ev * la, ev * ev])


def carry_predict(coef: list[float] | np.ndarray, ev: float, la: float) -> float:
    """The modelled carry (feet) of a ball hit at ``ev`` mph and ``la`` degrees."""
    out = carry_design(np.array([ev]), np.array([la])) @ np.asarray(coef, dtype=np.float64)
    return float(out[0])


def group_key(first: int, last: int) -> str:
    """A season group's document key, ``"FIRST-LAST"``."""
    return f"{int(first)}-{int(last)}"


def parse_group_key(key: str) -> tuple[int, int]:
    """The ``(first, last)`` seasons of a group key."""
    first, last = key.split("-", 1)
    return int(first), int(last)


def group_for_season(groups: dict[str, Any], season: int | None) -> str | None:
    """The group key whose range holds ``season``; the LATEST group (the
    largest last season) when none does or the season is ``None``."""
    if not groups:
        return None
    if season is not None:
        for key in groups:
            first, last = parse_group_key(key)
            if first <= int(season) <= last:
                return key
    return max(groups, key=lambda k: parse_group_key(k)[1])


#: The edges of the pitch-height buckets, in feet above the ground (plate_z).
RECV_PZ_EDGES = (0.5, 1.0, 1.5)


def recv_zone_group(zone: np.ndarray) -> np.ndarray:
    """The zone group of every pitch: 1 the heart (Statcast zone 5), 2 the
    in-zone edge (zones 1-4 and 6-9), 3 outside (zones 11-14), 0 unknown."""
    z = np.asarray(zone, dtype=np.int64)
    out = np.zeros(len(z), dtype=np.int8)
    out[z == 5] = 1
    out[((z >= 1) & (z <= 4)) | ((z >= 6) & (z <= 9))] = 2
    out[(z >= 11) & (z <= 14)] = 3
    return out


def recv_block_cell(zone: np.ndarray, plate_z: np.ndarray, valid: np.ndarray) -> np.ndarray:
    """The blocking cell of every pitch, 0 to 7, or -1 when its geometry or zone is unknown.

    The cell is the pitch-height bucket (below 0.5 ft, below 1.0, below 1.5, higher)
    times in the zone or not.
    """
    z = np.asarray(zone, dtype=np.int64)
    pz = np.asarray(plate_z, dtype=np.float32)
    bucket = np.digitize(pz, RECV_PZ_EDGES).astype(np.int64)
    in_zone = ((z >= 1) & (z <= 9)).astype(np.int64)
    cell = bucket * 2 + in_zone
    known = np.asarray(valid, dtype=bool) & (z > 0)
    return np.where(known, cell, -1).astype(np.int8)


#: The reference tables a worker reads from the bundle, so it never opens the
#: DuckDB file (a rebuild may hold its lock).
IBB_RATES_FILE = "ibb_rates.json"


VENUE_RUN_FACTORS_FILE = "venue_run_factors.json"


def ibb_rates_from_rows(rows) -> dict[tuple[int, int, bool, bool], float] | None:
    """The intentional-walk share per cell, from ``(rs, outs, late, close, opp, issued)``.

    The key is (runners_state, outs, late, close). Returns None when no row has an
    opportunity.
    """
    out = {
        (int(rs), int(o), bool(late), bool(close)): float(iss) / float(opp)
        for rs, o, late, close, opp, iss in rows
        if opp
    }
    return out or None


def venue_run_factors_from_rows(rows) -> dict[tuple[int, int], float] | None:
    """The ``(venue_id, season) -> factor`` map, without the implausible factors.

    The map keeps only the factors from 0.5 to 2.0. Returns None when none is left.
    """
    out = {
        (int(v), int(s)): float(f) for v, s, f in rows if f is not None and 0.5 <= float(f) <= 2.0
    }
    return out or None


def read_reference_rows(art_dir: str, name: str) -> list | None:
    """The ``rows`` list of the bundle file ``name``, or None when the file is absent."""
    doc = read_json(art_dir, name)
    return None if doc is None else list(doc.get("rows", []))
