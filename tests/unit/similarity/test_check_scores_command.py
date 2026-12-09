"""The score check's command, ``python -m similarity.check_scores <engine>`` (SIM-647 part 5).

The command replaced one stale command block per engine. Each test builds an engine on
a DuckDB file with the profile tables and no rows.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import pytest

from similarity import check_scores

SCHEMA = Path(__file__).resolve().parents[3] / "db" / "schemas" / "02_duckdb_schema.sql"


@pytest.fixture(scope="module")
def empty_profiles(tmp_path_factory) -> str:
    path = str(tmp_path_factory.mktemp("check") / "empty.duckdb")
    con = duckdb.connect(path)
    con.execute(SCHEMA.read_text(encoding="utf-8"))
    con.close()
    return path


@pytest.mark.parametrize("engine", sorted(check_scores.COMMAND_ENGINES))
def test_the_command_prints_each_engine_check(engine, empty_profiles, capsys):
    assert check_scores.main([engine, "--duckdb-path", empty_profiles]) == 0
    label = check_scores.GENERIC_SUB_SCORES.get(engine, ([], engine))[1]
    assert f"{label.upper()} ENGINE" in capsys.readouterr().out


def test_every_generic_engine_names_its_sub_scores():
    for engine, (names, _label) in check_scores.GENERIC_SUB_SCORES.items():
        assert engine in check_scores.COMMAND_ENGINES
        assert names and all(n.endswith("_score") for n in names)


def test_an_unknown_engine_is_refused():
    with pytest.raises(SystemExit):
        check_scores.main(["pitcher"])
