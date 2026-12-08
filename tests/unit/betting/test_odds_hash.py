"""tests/unit/betting/test_odds_hash.py
=============================
Unit tests for the odds hash and its migration (SIM-157).  These tests confirm:

  * The hash in `betting.load_odds_to_db._odds_hash` does not depend on the
    order of the payload's keys, and two distinct payloads get two hashes.
  * The Alembic migration `0012` chains correctly off `0011`.
"""

from __future__ import annotations

import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]


class TestOddsHashConsistency(unittest.TestCase):
    """The live pipeline's hash gives one fingerprint per quote."""

    def test_hash_is_stable_across_dict_orderings(self):
        from betting.load_odds_to_db import _odds_hash

        keys = (
            "book",
            "line_type",
            "market_type",
            "is_sharp_book",
            "home_ml",
            "away_ml",
            "home_spread",
            "home_spread_ml",
            "away_spread",
            "away_spread_ml",
            "total_line",
            "over_ml",
            "under_ml",
        )
        payload_a = dict.fromkeys(keys, 1)
        payload_b = {k: payload_a[k] for k in reversed(keys)}
        self.assertEqual(
            _odds_hash(payload_a),
            _odds_hash(payload_b),
        )

    def test_distinct_payloads_produce_distinct_hashes(self):
        from betting.load_odds_to_db import _odds_hash

        base = {
            "book": "consensus",
            "line_type": "current",
            "market_type": "moneyline",
            "is_sharp_book": False,
            "home_ml": -150,
            "away_ml": +130,
            "home_spread": -1.5,
            "home_spread_ml": +120,
            "away_spread": +1.5,
            "away_spread_ml": -140,
            "total_line": 9.0,
            "over_ml": -110,
            "under_ml": -110,
        }
        modified = dict(base, home_ml=-160)  # 1pp price change → different hash
        self.assertNotEqual(
            _odds_hash(base),
            _odds_hash(modified),
        )


class TestSIM157MigrationChain(unittest.TestCase):
    """Confirm the Alembic migration is part of a contiguous chain."""

    def test_migration_0012_revises_0011(self):
        path = REPO_ROOT / "db" / "migrations" / "versions" / "0012_sim157_game_odds_full_unique.py"
        self.assertTrue(path.exists(), f"missing migration: {path}")
        text = path.read_text()
        self.assertIn('revision = "0012"', text)
        self.assertIn('down_revision = "0011"', text)
        # Promotes partial → full unique; must drop old partial index by name.
        self.assertIn("idx_game_odds_dedup", text)
        self.assertIn("idx_game_odds_dedup_full", text)
        self.assertIn("ALTER COLUMN odds_hash SET NOT NULL", text)


if __name__ == "__main__":
    unittest.main()
