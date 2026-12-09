"""Build step 2: the writers of the bundle files, the npz arrays and the JSON documents."""

from __future__ import annotations

import json
from typing import Any

import numpy as np


def _savez_plain(path: str, **arrays: Any) -> None:
    """Write a compressed npz file that loads without a pickle.

    The bundle loader reads every file with ``allow_pickle=False``. An object
    array needs a pickle, so the loader refuses it. This writer refuses it
    first, at build time, and names the file and the member. A JSON string
    member is safe: numpy stores a Python ``str`` as fixed-width unicode.
    """
    plain = {name: np.asarray(value) for name, value in arrays.items()}
    for name, arr in plain.items():
        if arr.dtype.hasobject:
            raise ValueError(
                f"{path}: member {name!r} is an object array ({arr.dtype}); "
                "the bundle loader refuses a pickle, so the builder cannot write one"
            )
    np.savez_compressed(path, **plain)


def write_json(path: str, doc: Any) -> None:
    """Write ``doc`` to ``path`` as JSON indented by two spaces."""
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2)
