"""SIM-525 — the reader of the backup sets (operations/backup/backup_sets.py).

A set is complete only when its manifest exists. The API's backup-age gauge
reads this module, so it must not import duckdb.
"""

from __future__ import annotations

import json
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from operations.backup import common, find_sets, report_status


def _make_set(root: Path, store: str, set_id: str, *, complete: bool = True, **manifest) -> Path:
    path = root / store / set_id
    path.mkdir(parents=True)
    (path / "payload.bin").write_bytes(b"x" * 10)
    if complete:
        body = {"store": store, "set": set_id, "bytes": 10}
        body.update(manifest)
        (path / "manifest.json").write_text(json.dumps(body), encoding="utf-8")
    return path


def test_only_sets_with_a_manifest_are_complete(tmp_path):
    _make_set(tmp_path, "duckdb", "20261013T100000Z")
    _make_set(tmp_path, "duckdb", "20261014T100000Z")
    _make_set(tmp_path, "duckdb", "20261015T100000Z", complete=False)
    (tmp_path / "duckdb" / "20261016T100000Z.partial").mkdir()
    sets = find_sets.complete_sets(tmp_path, "duckdb")
    assert [s.set_id for s in sets] == ["20261013T100000Z", "20261014T100000Z"]
    newest = find_sets.newest_complete_set(tmp_path, "duckdb")
    assert newest is not None
    assert newest.set_id == "20261014T100000Z"
    assert newest.bytes == 10
    assert newest.created_at == datetime(2026, 10, 14, 10, 0, tzinfo=UTC)


def test_the_manifest_created_at_beats_the_set_name(tmp_path):
    _make_set(tmp_path, "bundle", "20261014T100000Z", created_at="2026-10-14T10:05:30Z")
    info = find_sets.newest_complete_set(tmp_path, "bundle")
    assert info is not None
    assert info.created_at == datetime(2026, 10, 14, 10, 5, 30, tzinfo=UTC)


def test_newest_complete_sets_names_every_store(tmp_path):
    _make_set(tmp_path, "postgres", "20261014T100000Z")
    got = report_status.newest_complete_sets(tmp_path)
    assert set(got) == set(common.STORES)
    assert got["postgres"] is not None
    assert got["duckdb"] is None
    assert got["bundle"] is None


def test_a_missing_root_reads_as_no_sets(tmp_path):
    got = report_status.newest_complete_sets(tmp_path / "nowhere")
    assert got == {"postgres": None, "duckdb": None, "bundle": None}


def test_age_hours(tmp_path):
    _make_set(tmp_path, "duckdb", "20261014T100000Z")
    info = find_sets.newest_complete_set(tmp_path, "duckdb")
    now = datetime(2026, 10, 15, 4, 0, tzinfo=UTC)
    assert report_status.age_hours(info, now) == 18.0
    assert report_status.age_hours(None, now) == -1.0


def test_status_does_not_import_duckdb():
    code = "import sys; import operations.backup.find_sets, operations.backup.report_status; sys.exit(1 if 'duckdb' in sys.modules else 0)"
    root = Path(__file__).resolve().parents[3]
    result = subprocess.run([sys.executable, "-c", code], cwd=root, capture_output=True)
    assert result.returncode == 0, result.stderr


def test_a_set_whose_manifest_does_not_read_is_broken_not_complete(tmp_path):
    _make_set(tmp_path, "duckdb", "20261013T100000Z")
    bad = _make_set(tmp_path, "duckdb", "20261014T100000Z")
    (bad / "manifest.json").write_text("{not json", encoding="utf-8")
    listed = _make_set(tmp_path, "duckdb", "20261015T100000Z")
    (listed / "manifest.json").write_text("[1, 2]", encoding="utf-8")  # not an object
    assert [s.set_id for s in find_sets.complete_sets(tmp_path, "duckdb")] == ["20261013T100000Z"]
    assert [p.name for p in find_sets.broken_sets(tmp_path, "duckdb")] == [
        "20261014T100000Z",
        "20261015T100000Z",
    ]
    # The age gauge reads the newest set that reads, never a broken one.
    newest = find_sets.newest_complete_set(tmp_path, "duckdb")
    assert newest is not None and newest.set_id == "20261013T100000Z"


# --- the restore drill's reports (SIM-658) -------------------------------------------


def _drill(root: Path, drill_id: str, body: object) -> None:
    drills = root / "drills"
    drills.mkdir(parents=True, exist_ok=True)
    text = body if isinstance(body, str) else json.dumps(body)
    (drills / f"{drill_id}.json").write_text(text, encoding="utf-8")


def test_no_drill_folder_reads_none(tmp_path):
    assert report_status.newest_drill(tmp_path) is None
    assert (
        report_status.drill_line(tmp_path, datetime(2026, 11, 25, tzinfo=UTC)) == "  drill    none"
    )


def test_the_newest_report_by_name_gives_the_verdict(tmp_path):
    _drill(tmp_path, "20261015T051919Z", {"ok": False})
    _drill(tmp_path, "20261117T154450Z", {"ok": True})
    (tmp_path / "drills" / "notes.json").write_text("{}", encoding="utf-8")
    info = report_status.newest_drill(tmp_path)
    assert info is not None
    assert info.drill_id == "20261117T154450Z"
    assert info.started_at == datetime(2026, 11, 17, 15, 44, 50, tzinfo=UTC)
    assert info.verdict == "PASS"


def test_each_verdict(tmp_path):
    cases = [
        ({"ok": True}, "PASS"),
        ({"ok": False}, "FAIL"),
        ({"ok": "yes"}, "FAIL"),
        ({"ok": False, "refused": "waited 6.0 h, and Docker does not answer"}, "REFUSED"),
        ({"ok": False, "crashed": "OSError: docker is not on PATH"}, "CRASHED"),
        ("not json", "UNREADABLE"),
        ([1, 2], "UNREADABLE"),
    ]
    for i, (body, verdict) in enumerate(cases):
        root = tmp_path / str(i)
        _drill(root, "20261101T140000Z", body)
        info = report_status.newest_drill(root)
        assert info is not None and info.verdict == verdict, body


def test_the_drill_line_marks_an_old_drill_overdue(tmp_path):
    _drill(tmp_path, "20261015T000000Z", {"ok": True})
    fresh = report_status.drill_line(tmp_path, datetime(2026, 11, 18, tzinfo=UTC))
    assert fresh == "  drill    20261015T000000Z  PASS  age 34.0 d"
    late = report_status.drill_line(tmp_path, datetime(2026, 11, 20, tzinfo=UTC))
    assert late == "  drill    20261015T000000Z  PASS  age 36.0 d  OVERDUE (no pass in 35 days)"


def test_refusals_after_an_old_pass_still_read_overdue(tmp_path):
    _drill(tmp_path, "20261001T140000Z", {"ok": True})
    _drill(tmp_path, "20261115T140000Z", {"ok": False, "refused": "Docker does not answer"})
    line = report_status.drill_line(tmp_path, datetime(2026, 11, 16, 14, tzinfo=UTC))
    assert line == ("  drill    20261115T140000Z  REFUSED  age 1.0 d  OVERDUE (no pass in 35 days)")
    _drill(tmp_path, "20261116T000000Z", {"ok": True})
    line = report_status.drill_line(tmp_path, datetime(2026, 11, 16, 14, tzinfo=UTC))
    assert line == "  drill    20261116T000000Z  PASS  age 0.6 d"


def test_failures_alone_read_overdue(tmp_path):
    _drill(tmp_path, "20261115T140000Z", {"ok": False})
    line = report_status.drill_line(tmp_path, datetime(2026, 11, 15, 15, tzinfo=UTC))
    assert line.endswith("FAIL  age 0.0 d  OVERDUE (no pass in 35 days)")
