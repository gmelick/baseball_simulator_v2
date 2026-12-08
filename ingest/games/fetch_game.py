"""Fetch step: one GET to the MLB Stats API, with the game loader's retry policy.

``_connect`` and ``_http_get`` are the two names the tests patch.
"""

from __future__ import annotations

import logging

from ingest.mlb import client as mlb_client
from ingest.mlb.client import Response, RetryPolicy

log = logging.getLogger(__name__)


#: The loader's reads: ten attempts, the first retry after two seconds.
_POLICY = RetryPolicy(retries=9, first_wait_s=2.0)


HTTP_TIMEOUT_S = 30.0


_USER_AGENT = "baseball-sim-etl/1.0 (+historical loader)"


def _http_get(url: str, params: dict | None = None) -> Response:
    """GET ``url`` with the loader's retry policy (the seam the tests patch)."""
    return mlb_client.get(
        url,
        params,
        headers={"User-Agent": _USER_AGENT},
        timeout_s=HTTP_TIMEOUT_S,
        policy=_POLICY,
        logger=log,
        label="The game loader",
    )


def _connect(url: str, params: dict | None = None) -> dict:
    """GET ``url`` and parse its JSON body (the seam the tests patch)."""
    return _http_get(url, params).json()
