"""SIM-525 — the backup sets: the listers and readers (operations/backup/find_sets.py)
and the status (operations/backup/report_status.py).

A set is complete only when its manifest reads as a JSON object. The API's
backup-age gauge reads report_status.py, so neither file may import duckdb.

The three set listers (the Python one, the restore drill's copy and the Postgres
backup's shell one) must name the same complete sets (SIM-662). Both jobs'
manifest readers refuse a file path outside its set (SIM-663).
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

import operations.backup.backup_drill as drill
from operations.backup import common, find_sets, report_status
from operations.backup.common import BackupError, OffsiteError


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
    assert report_status.drill_reports(tmp_path) == []
    assert (
        report_status.drill_line(tmp_path, datetime(2026, 11, 25, tzinfo=UTC)) == "  drill    none"
    )


def test_the_newest_report_by_name_gives_the_verdict(tmp_path):
    _drill(tmp_path, "20261015T051919Z", {"ok": False})
    _drill(tmp_path, "20261117T154450Z", {"ok": True})
    (tmp_path / "drills" / "notes.json").write_text("{}", encoding="utf-8")
    info = report_status.drill_reports(tmp_path)[-1]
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
        info = report_status.drill_reports(root)[-1]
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


# --- the three set listers name the same sets (SIM-662) ----------------------------------

PG_BACKUP = (
    Path(__file__).resolve().parents[3] / "operations" / "backup" / "postgres" / "pg_backup.sh"
)
LISTER_START = "# --- The set lister"
LISTER_END = "# --- end of the set lister ---"

#: One manifest per set: the good ones read, the broken ones do not.
MANIFESTS = {
    "20261201T100000Z": b'{"store": "postgres", "bytes": 10, "files": []}',
    "20261202T100000Z": b'{\n  "store": "postgres",\n  "bytes": 10,\n  "files": [\n  ]\n}\n',
    "20261203T100000Z": b"{}",
    "20261204T100000Z": b'{"store": "postgres", "bytes": 10, "files": [{"path": "a", "by',  # cut short
    "20261205T100000Z": b"",  # empty
    "20261206T100000Z": b"[1, 2]",  # not an object
    "20261207T100000Z": b'{"store": "postgres"} trailing',
    "20261208T100000Z": b'{"store": "post\x00\x00\x00\x00"}',  # a zeroed run
    "20261209T100000Z": b'{"store": "postgr\xe5s"}',  # a flipped bit: not UTF-8
    "20261210T100000Z": b'{"a": [1, 2,], "b": 1}',
}
GOOD_SETS = ["20261201T100000Z", "20261202T100000Z", "20261203T100000Z"]


def _store_with_one_broken_manifest_of_each_kind(root: Path) -> Path:
    store = root / "postgres"
    for set_id, raw in MANIFESTS.items():
        (store / set_id).mkdir(parents=True)
        (store / set_id / "manifest.json").write_bytes(raw)
    (store / "20261211T100000Z").mkdir()  # no manifest: incomplete, not broken
    (store / "20261212T100000Z.partial").mkdir()
    (store / "20261212T100000Z.partial" / "manifest.json").write_bytes(b"{}")
    return store


def _shell_lister(store: Path) -> tuple[list[str], list[str]]:
    """Run the lister block of pg_backup.sh alone. Return (complete, broken)."""
    text = PG_BACKUP.read_text(encoding="utf-8")
    block = text[text.index(LISTER_START) : text.index(LISTER_END)]
    program = (
        'store="$1"\n' + block + 'echo "complete:"\ncomplete_sets\necho "broken:"\nbroken_sets\n'
    )
    script = store.parent / "lister.sh"
    script.write_text(program, encoding="utf-8", newline="\n")
    out = subprocess.run(
        ["sh", str(script), store.as_posix()], capture_output=True, text=True, timeout=300
    )
    assert out.returncode == 0, out.stderr
    words = out.stdout.split()
    return words[words.index("complete:") + 1 : words.index("broken:")], words[
        words.index("broken:") + 1 :
    ]


@pytest.mark.skipif(shutil.which("sh") is None, reason="needs a POSIX sh (Git Bash on Windows)")
def test_the_shell_python_and_drill_listers_name_the_same_complete_sets(tmp_path):
    store = _store_with_one_broken_manifest_of_each_kind(tmp_path)
    shell_complete, shell_broken = _shell_lister(store)
    python_complete = [s.set_id for s in find_sets.complete_sets(tmp_path, "postgres")]
    python_broken = [p.name for p in find_sets.broken_sets(tmp_path, "postgres")]
    assert python_complete == GOOD_SETS
    assert shell_complete == GOOD_SETS
    assert drill.complete_sets(store) == GOOD_SETS
    assert shell_broken == python_broken == sorted(set(MANIFESTS) - set(GOOD_SETS))


# --- one path rule for both manifest readers (SIM-663) ------------------------------------

OUTSIDE = [
    "/etc/passwd",
    "../escape.bin",
    "dump/../../escape.bin",
    "manifest.json",
    "manifest.json.tmp",
]


@pytest.mark.parametrize("rel", OUTSIDE)
def test_the_path_rule_refuses_a_path_outside_the_set(rel):
    assert find_sets.outside_set(rel)


@pytest.mark.parametrize("rel", ["dump/toc.dat", "a..b/c", "./x", "20261014T080000Z/.published"])
def test_the_path_rule_keeps_a_path_inside_the_set(rel):
    assert not find_sets.outside_set(rel)


def _set_listing(root: Path, rel: str) -> Path:
    path = root / "duckdb" / "20261015T100000Z"
    path.mkdir(parents=True)
    (path / "payload.bin").write_bytes(b"x" * 10)
    files = [{"path": "payload.bin", "bytes": 10, "sha256": None}, {"path": rel, "bytes": 1}]
    (path / "manifest.json").write_text(json.dumps({"bytes": 11, "files": files}))
    return path


@pytest.mark.parametrize("rel", OUTSIDE)
def test_the_data_backup_reader_refuses_a_path_outside_the_set(tmp_path, rel):
    _set_listing(tmp_path, rel)
    (info,) = find_sets.complete_sets(tmp_path, "duckdb")
    with pytest.raises(BackupError, match="lists a path outside the set"):
        find_sets.read_manifest(info)


@pytest.mark.parametrize("rel", OUTSIDE)
def test_the_offsite_reader_refuses_a_path_outside_the_set(tmp_path, rel):
    path = _set_listing(tmp_path, rel)
    with pytest.raises(OffsiteError, match="lists a path outside the set"):
        find_sets.read_manifest_bytes(path)


def test_the_data_verify_refuses_a_path_outside_the_set_before_it_reads_it(tmp_path, capsys):
    from operations.backup import duckdb_bundle_backup as ds

    outside = tmp_path / "escape.bin"
    outside.write_bytes(b"x")
    _set_listing(tmp_path / "backups", "../../../escape.bin")
    argv = ["--backups-root", str(tmp_path / "backups"), "--verify-set", "20261015T100000Z"]
    assert ds.main(argv) == 1
    out = capsys.readouterr().out
    assert "lists a path outside the set: ../../../escape.bin" in out
    assert "escape.bin is missing" not in out and "escape.bin size" not in out
