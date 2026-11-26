"""The restore drill for the scheduled backups.

``operations/backup/backup_drill.py`` runs on the host. It restores the newest Postgres
backup set into a scratch cluster, verifies the DuckDB and bundle copies, and
removes the scratch cluster. These tests replace every docker call with a fake
seam, so they run on any OS and never touch Docker.
"""

from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

import operations.backup.backup_drill as drill


@pytest.fixture(autouse=True)
def _no_compose_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Clear the two folder variables, so each test reads only its own .env.

    The drill reads the shell environment before .env, as docker compose
    does, and the app container hands the owner's .env to every process.
    """
    monkeypatch.delenv("BACKUP_DIR", raising=False)
    monkeypatch.delenv("OFFSITE_BACKUP_DIR", raising=False)


@pytest.fixture(autouse=True)
def _private_lock(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Give each test its own drill lock, so no test touches the real one."""
    lock = tmp_path / "drill.lock"
    monkeypatch.setattr(drill, "LOCK_PATH", lock)
    return lock


def _make_set(root: Path, store: str, ts: str, complete: bool = True) -> Path:
    path = root / store / ts
    path.mkdir(parents=True)
    if complete:
        (path / "manifest.json").write_text("{}", encoding="utf-8")
    return path


class FakeDocker:
    """A stand-in for the ``_run`` seam that records every call."""

    def __init__(
        self,
        leftovers: str = "",
        volumes: str = "",
        restore_rc: int = 0,
        restore_out: str = "raw.games 10 OK\nRESTORE OK /restore\n",
        verify_rc: int = 0,
        run_rc: int = 0,
    ) -> None:
        self.calls: list[list[str]] = []
        self.leftovers = leftovers
        self.volumes = volumes
        self.restore_rc = restore_rc
        self.restore_out = restore_out
        self.verify_rc = verify_rc
        self.run_rc = run_rc

    def __call__(
        self,
        argv: Sequence[str],
        cwd: Path | None = None,
        capture: bool = True,
        timeout: float | None = None,
    ) -> subprocess.CompletedProcess[str]:
        args = list(argv)
        self.calls.append(args)
        out, rc = "", 0
        if args[:3] == ["docker", "ps", "-a"]:
            out = self.leftovers
        elif args[:3] == ["docker", "volume", "ls"]:
            out = self.volumes
        elif args[:2] == ["docker", "run"]:
            rc = self.run_rc
            out = "abc123\n"
        elif "pg_isready" in args:
            rc = 0
        elif "/opt/baseball/backup/pg_restore.sh" in args:
            rc, out = self.restore_rc, self.restore_out
        elif args[:3] == ["docker", "compose", "run"]:
            rc, out = self.verify_rc, "VERIFY OK\n"
        return subprocess.CompletedProcess(args, rc, out, "")

    def find(self, *prefix: str) -> list[list[str]]:
        return [c for c in self.calls if c[: len(prefix)] == list(prefix)]


# ---------------------------------------------------------------- .env parser


def test_the_env_parser_reads_keys_strips_quotes_and_skips_comments(tmp_path: Path) -> None:
    env = tmp_path / ".env"
    env.write_text(
        "# a comment\n"
        "\n"
        'BACKUP_DIR="C:/Users/grego/Documents/baseball_backups"\n'
        "OTHER='single'\n"
        "  SPACED = value  \n"
        "# BACKUP_KEEP=3\n"
        "NOEQUALS\n",
        encoding="utf-8",
    )
    values = drill.read_env_file(env)
    assert values["BACKUP_DIR"] == "C:/Users/grego/Documents/baseball_backups"
    assert values["OTHER"] == "single"
    assert values["SPACED"] == "value"
    assert "BACKUP_KEEP" not in values
    assert "NOEQUALS" not in values


def test_a_missing_env_file_reads_empty(tmp_path: Path) -> None:
    assert drill.read_env_file(tmp_path / "absent.env") == {}


def test_the_backup_dir_comes_from_the_flag_then_env_then_default(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("BACKUP_DIR=elsewhere/sets\n", encoding="utf-8")
    flag = tmp_path / "flagged"
    assert drill.resolve_dir(str(flag), tmp_path) == flag.resolve()
    assert drill.resolve_dir(None, tmp_path) == (tmp_path / "elsewhere/sets").resolve()
    (tmp_path / ".env").write_text("# nothing\n", encoding="utf-8")
    assert drill.resolve_dir(None, tmp_path) == (tmp_path / "backups").resolve()


# ---------------------------------------------------------------- set picker


def test_the_picker_takes_the_newest_complete_set(tmp_path: Path) -> None:
    _make_set(tmp_path, "postgres", "20261013T100000Z")
    _make_set(tmp_path, "postgres", "20261014T100000Z")
    _make_set(tmp_path, "postgres", "20261015T100000Z", complete=False)
    _make_set(tmp_path, "postgres", "20261016T100000Z.partial", complete=False)
    assert drill.pick_set(tmp_path / "postgres", "latest") == "20261014T100000Z"


def test_the_picker_takes_an_explicit_complete_set(tmp_path: Path) -> None:
    _make_set(tmp_path, "postgres", "20261013T100000Z")
    _make_set(tmp_path, "postgres", "20261014T100000Z")
    assert drill.pick_set(tmp_path / "postgres", "20261013T100000Z") == "20261013T100000Z"


def test_the_picker_refuses_a_missing_or_incomplete_set(tmp_path: Path) -> None:
    _make_set(tmp_path, "postgres", "20261015T100000Z", complete=False)
    with pytest.raises(drill.DrillError):
        drill.pick_set(tmp_path / "postgres", "latest")
    with pytest.raises(drill.DrillError):
        drill.pick_set(tmp_path / "postgres", "20261015T100000Z")
    with pytest.raises(drill.DrillError):
        drill.pick_set(tmp_path / "postgres", "20991231T000000Z")
    with pytest.raises(drill.DrillError):
        drill.pick_set(tmp_path / "nothing", "latest")


# ---------------------------------------------------------------- docker run argv


def test_the_docker_run_argv_carries_every_flag_in_order(tmp_path: Path) -> None:
    set_dir = tmp_path / "postgres" / "20261014T100000Z"
    scripts = tmp_path / "operations" / "backup" / "postgres"
    argv = drill.docker_run_argv(set_dir, scripts)
    assert argv == [
        "docker",
        "run",
        "-d",
        "--name",
        "sim525_drill_pg",
        "--network",
        "none",
        "-e",
        "POSTGRES_HOST_AUTH_METHOD=trust",
        "-e",
        "POSTGRES_USER=baseball_user",
        "-e",
        "POSTGRES_DB=baseball_sim",
        "-v",
        "sim525_drill_pg:/var/lib/postgresql/data",
        "-v",
        f"{set_dir.resolve().as_posix()}:/restore:ro",
        "-v",
        f"{scripts.resolve().as_posix()}:/opt/baseball/backup:ro",
        "postgres:15-alpine",
    ]
    assert "-p" not in argv
    assert all(not a.startswith("/c/") for a in argv)


# ---------------------------------------------------------------- success criteria


def test_the_restore_passes_on_exit_0_and_a_final_restore_ok_line() -> None:
    assert drill.restore_ok(0, "raw.games 10 OK\nRESTORE OK /restore\n")


@pytest.mark.parametrize(
    ("code", "output"),
    [
        (1, "RESTORE OK /restore\n"),
        (0, "pg_restore: warning: errors ignored on restore: 3\nRESTORE OK /restore\n"),
        (0, "RESTORE OK /restore\nsomething after\n"),
        (0, ""),
        (3, "target database is not empty\n"),
    ],
)
def test_the_restore_fails_on_each_violation(code: int, output: str) -> None:
    assert not drill.restore_ok(code, output)


def test_the_tail_keeps_the_last_40_lines() -> None:
    text = "\n".join(f"line {i}" for i in range(100))
    tail = drill._step("s", 0.0, 0, True, text)["output_tail"]
    assert len(tail) == 40
    assert tail[-1] == "line 99"


# ---------------------------------------------------------------- the whole drill


def _setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake: FakeDocker) -> Path:
    backups = tmp_path / "backups"
    for store in ("postgres", "duckdb", "bundle"):
        _make_set(backups, store, "20261014T100000Z")
    (tmp_path / "operations" / "backup" / "postgres").mkdir(parents=True)
    monkeypatch.setattr(drill, "REPO", tmp_path)
    monkeypatch.setattr(drill, "_run", fake)
    monkeypatch.setattr(drill, "_sleep", lambda s: None)
    return backups


def _report(backups: Path) -> dict[str, Any]:
    reports = sorted((backups / "drills").glob("*.json"))
    assert len(reports) == 1
    data: dict[str, Any] = json.loads(reports[0].read_text(encoding="utf-8"))
    return data


def test_a_good_drill_exits_0_and_writes_the_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeDocker()
    backups = _setup(tmp_path, monkeypatch, fake)
    code = drill.main(["--backup-dir", str(backups)])
    assert code == 0
    report = _report(backups)
    assert set(report) == {"started_at", "finished_at", "source", "postgres", "data", "ok"}
    assert report["source"] == "local"
    assert report["ok"] is True
    for part in ("postgres", "data"):
        assert set(report[part]) == {"set", "seconds", "ok", "exit_code", "output_tail"}
        assert report[part]["ok"] is True
        assert report[part]["exit_code"] == 0
        assert isinstance(report[part]["output_tail"], list)
    assert report["postgres"]["set"] == "20261014T100000Z"
    assert report["data"]["set"] == "20261014T100000Z"
    restore = [c for c in fake.calls if "/opt/baseball/backup/pg_restore.sh" in c]
    assert restore == [
        [
            "docker",
            "exec",
            "-u",
            "postgres",
            "sim525_drill_pg",
            "sh",
            "/opt/baseball/backup/pg_restore.sh",
            "/restore",
        ]
    ]
    verify = fake.find("docker", "compose", "run")
    assert verify == [
        [
            "docker",
            "compose",
            "run",
            "--rm",
            "-T",
            "jobs",
            "python",
            "-m",
            "operations.backup.duckdb_bundle_backup",
            "--verify-set",
            "20261014T100000Z",
        ]
    ]
    assert fake.find("docker", "rm", "-f", "sim525_drill_pg")
    assert fake.find("docker", "volume", "rm", "sim525_drill_pg")


def test_the_cleanup_runs_after_a_failed_restore(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeDocker(restore_rc=1, restore_out="pg_restore: error: boom\n")
    backups = _setup(tmp_path, monkeypatch, fake)
    code = drill.main(["--backup-dir", str(backups), "--skip-data"])
    assert code == 1
    report = _report(backups)
    assert report["ok"] is False
    assert report["postgres"]["ok"] is False
    assert report["postgres"]["exit_code"] == 1
    assert report["data"] is None
    assert not fake.find("docker", "compose", "run")
    rm_index = fake.calls.index(["docker", "rm", "-f", "sim525_drill_pg"])
    vol_index = fake.calls.index(["docker", "volume", "rm", "sim525_drill_pg"])
    assert rm_index < vol_index


def test_the_cleanup_runs_when_a_step_raises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeDocker()
    backups = _setup(tmp_path, monkeypatch, fake)

    def boom(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("the docker daemon went away")

    monkeypatch.setattr(drill, "wait_ready", boom)
    with pytest.raises(RuntimeError):
        drill.main(["--backup-dir", str(backups)])
    assert fake.find("docker", "rm", "-f", "sim525_drill_pg")
    assert fake.find("docker", "volume", "rm", "sim525_drill_pg")


def test_a_failed_data_verify_fails_the_drill(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeDocker(verify_rc=1)
    backups = _setup(tmp_path, monkeypatch, fake)
    assert drill.main(["--backup-dir", str(backups), "--data-set", "20261014T100000Z"]) == 1
    report = _report(backups)
    assert report["postgres"]["ok"] is True
    assert report["data"]["ok"] is False
    assert report["data"]["set"] == "20261014T100000Z"
    assert report["ok"] is False


def test_keep_cluster_skips_the_rm_calls(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeDocker()
    backups = _setup(tmp_path, monkeypatch, fake)
    assert drill.main(["--backup-dir", str(backups), "--keep-cluster", "--skip-data"]) == 0
    assert not fake.find("docker", "rm")
    assert not fake.find("docker", "volume", "rm")


@pytest.mark.parametrize(
    ("containers", "volumes"),
    [("sim525_drill_pg\n", ""), ("", "sim525_drill_pg\n")],
)
def test_a_leftover_container_or_volume_refuses_with_exit_2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, containers: str, volumes: str
) -> None:
    fake = FakeDocker(leftovers=containers, volumes=volumes)
    backups = _setup(tmp_path, monkeypatch, fake)
    assert drill.main(["--backup-dir", str(backups)]) == 2
    assert not fake.find("docker", "run")
    assert not fake.find("docker", "rm")
    assert not (backups / "drills").exists()
    listing = fake.find("docker", "ps", "-a")[0]
    assert listing == [
        "docker",
        "ps",
        "-a",
        "--filter",
        "name=sim525_",
        "--format",
        "{{.Names}}",
    ]
    assert fake.find("docker", "volume", "ls")[0] == [
        "docker",
        "volume",
        "ls",
        "--filter",
        "name=sim525_",
        "--format",
        "{{.Name}}",
    ]


def test_no_complete_postgres_set_refuses_with_exit_2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeDocker()
    backups = _setup(tmp_path, monkeypatch, fake)
    assert drill.main(["--backup-dir", str(backups), "--set", "20991231T000000Z"]) == 2
    assert not fake.find("docker", "run")


def test_a_missing_restore_script_folder_refuses_with_exit_2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeDocker()
    backups = _setup(tmp_path, monkeypatch, fake)
    (tmp_path / "operations" / "backup" / "postgres").rmdir()
    assert drill.main(["--backup-dir", str(backups)]) == 2
    assert not fake.find("docker", "run")
    assert not (backups / "drills").exists()


def test_the_wait_polls_pg_isready_until_ready(monkeypatch: pytest.MonkeyPatch) -> None:
    answers = iter([1, 1, 0])
    calls: list[list[str]] = []

    def fake_run(argv: Sequence[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(list(argv))
        return subprocess.CompletedProcess(list(argv), next(answers), "", "")

    clock = iter([0.0, 0.0, 2.0, 4.0, 6.0])
    monkeypatch.setattr(drill, "_run", fake_run)
    slept: list[float] = []
    assert drill.wait_ready(timeout_s=120, poll_s=2, sleep=slept.append, clock=lambda: next(clock))
    assert calls[0] == [
        "docker",
        "exec",
        "sim525_drill_pg",
        "pg_isready",
        "-h",
        "127.0.0.1",
        "-U",
        "baseball_user",
        "-d",
        "baseball_sim",
    ]
    assert len(calls) == 3
    assert slept == [2, 2]


def test_the_wait_gives_up_after_the_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_run(argv: Sequence[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(list(argv), 2, "", "")

    now = [0.0]

    def sleep(s: float) -> None:
        now[0] += s

    monkeypatch.setattr(drill, "_run", fake_run)
    assert not drill.wait_ready(timeout_s=10, poll_s=2, sleep=sleep, clock=lambda: now[0])


def test_a_cluster_that_never_starts_fails_and_cleans_up(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeDocker()
    backups = _setup(tmp_path, monkeypatch, fake)
    monkeypatch.setattr(drill, "wait_ready", lambda **kwargs: False)
    assert drill.main(["--backup-dir", str(backups)]) == 1
    report = _report(backups)
    assert report["postgres"]["ok"] is False
    assert fake.find("docker", "volume", "rm", "sim525_drill_pg")


def test_the_probe_asks_the_final_server_over_loopback() -> None:
    argv = drill.ready_argv()
    assert argv[argv.index("-h") + 1] == "127.0.0.1"
    assert argv[argv.index("-d") + 1] == "baseball_sim"


# ---------------------------------------------------------------- the data set


@pytest.mark.parametrize("missing", ["duckdb", "bundle"])
def test_no_complete_data_set_refuses_with_exit_2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    fake = FakeDocker()
    backups = _setup(tmp_path, monkeypatch, fake)
    (backups / missing / "20261014T100000Z" / "manifest.json").unlink()
    assert drill.main(["--backup-dir", str(backups)]) == 2
    assert not fake.find("docker", "run")
    assert not fake.find("docker", "compose", "run")


def test_skip_data_needs_no_data_set(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeDocker()
    backups = _setup(tmp_path, monkeypatch, fake)
    (backups / "duckdb" / "20261014T100000Z" / "manifest.json").unlink()
    assert drill.main(["--backup-dir", str(backups), "--skip-data"]) == 0


def test_latest_resolves_to_the_newest_id_complete_in_both_stores(tmp_path: Path) -> None:
    _make_set(tmp_path, "duckdb", "20261013T100000Z")
    _make_set(tmp_path, "bundle", "20261013T100000Z")
    _make_set(tmp_path, "bundle", "20261014T100000Z")
    _make_set(tmp_path, "duckdb", "20261014T100000Z", complete=False)
    assert drill.pick_data_set(tmp_path, "latest") == "20261013T100000Z"
    with pytest.raises(drill.DrillError):
        drill.pick_data_set(tmp_path, "20261014T100000Z")
    assert drill.pick_data_set(tmp_path, "20261013T100000Z") == "20261013T100000Z"


def test_the_resolved_data_set_is_passed_to_the_verify(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeDocker()
    backups = _setup(tmp_path, monkeypatch, fake)
    for store in ("duckdb", "bundle"):
        _make_set(backups, store, "20261015T100000Z")
    assert drill.main(["--backup-dir", str(backups)]) == 0
    verify = fake.find("docker", "compose", "run")[0]
    assert verify[-2:] == ["--verify-set", "20261015T100000Z"]
    assert "latest" not in verify
    assert _report(backups)["data"]["set"] == "20261015T100000Z"


def test_a_backup_dir_unlike_the_compose_folder_refuses_the_data_verify(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeDocker()
    backups = _setup(tmp_path, monkeypatch, fake)
    other = tmp_path / "other"
    for store in ("postgres", "duckdb", "bundle"):
        _make_set(other, store, "20261014T100000Z")
    assert drill.main(["--backup-dir", str(other)]) == 2
    assert not fake.find("docker", "run")
    assert drill.main(["--backup-dir", str(other), "--skip-data"]) == 0
    assert backups.is_dir()


# ---------------------------------------------------------------- the off-site copy


def _setup_offsite(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fake: FakeDocker) -> Path:
    """Give the repo an .env that names an off-site folder holding one set per store."""
    _setup(tmp_path, monkeypatch, fake)
    offsite = tmp_path / "onedrive" / "baseball_backups"
    for store in ("postgres", "duckdb", "bundle"):
        _make_set(offsite, store, "20261015T100000Z")
    (tmp_path / ".env").write_text(
        f"BACKUP_DIR={(tmp_path / 'backups').as_posix()}\n"
        f"OFFSITE_BACKUP_DIR={offsite.as_posix()}\n",
        encoding="utf-8",
    )
    return offsite


def test_the_offsite_dir_comes_from_the_flag_then_env_then_default(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("OFFSITE_BACKUP_DIR=elsewhere/copy\n", encoding="utf-8")
    flag = tmp_path / "flagged"
    assert drill.resolve_dir(str(flag), tmp_path, offsite=True) == flag.resolve()
    assert (
        drill.resolve_dir(None, tmp_path, offsite=True) == (tmp_path / "elsewhere/copy").resolve()
    )
    (tmp_path / ".env").write_text('OFFSITE_BACKUP_DIR="quoted/copy"\n', encoding="utf-8")
    assert drill.resolve_dir(None, tmp_path, offsite=True) == (tmp_path / "quoted/copy").resolve()
    (tmp_path / ".env").write_text("BACKUP_DIR=b\n", encoding="utf-8")
    assert (
        drill.resolve_dir(None, tmp_path, offsite=True) == (tmp_path / "backups_offsite").resolve()
    )


def test_the_shell_environment_wins_over_the_env_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Compose reads the shell before .env, so the drill does too."""
    (tmp_path / ".env").write_text(
        "BACKUP_DIR=env/local\nOFFSITE_BACKUP_DIR=env/copy\n", encoding="utf-8"
    )
    monkeypatch.setenv("BACKUP_DIR", str(tmp_path / "shell" / "local"))
    monkeypatch.setenv("OFFSITE_BACKUP_DIR", str(tmp_path / "shell" / "copy"))
    assert drill.resolve_dir(None, tmp_path) == (tmp_path / "shell/local").resolve()
    assert drill.resolve_dir(None, tmp_path, offsite=True) == (tmp_path / "shell/copy").resolve()
    # A flag still wins over both.
    flag = tmp_path / "flagged"
    assert drill.resolve_dir(str(flag), tmp_path, offsite=True) == flag.resolve()
    # An empty shell value is set: compose's ${VAR:-default} then takes the default.
    monkeypatch.setenv("BACKUP_DIR", "")
    monkeypatch.setenv("OFFSITE_BACKUP_DIR", "")
    assert drill.resolve_dir(None, tmp_path) == (tmp_path / "backups").resolve()
    assert (
        drill.resolve_dir(None, tmp_path, offsite=True) == (tmp_path / "backups_offsite").resolve()
    )
    # With no shell value, .env answers.
    monkeypatch.delenv("BACKUP_DIR")
    monkeypatch.delenv("OFFSITE_BACKUP_DIR")
    assert drill.resolve_dir(None, tmp_path) == (tmp_path / "env/local").resolve()
    assert drill.resolve_dir(None, tmp_path, offsite=True) == (tmp_path / "env/copy").resolve()


def test_offsite_reads_the_folder_the_shell_names_over_the_env_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeDocker()
    env_offsite = _setup_offsite(tmp_path, monkeypatch, fake)
    shell_offsite = tmp_path / "shell" / "baseball_backups"
    for store in ("postgres", "duckdb", "bundle"):
        _make_set(shell_offsite, store, "20261016T100000Z")
    monkeypatch.setenv("OFFSITE_BACKUP_DIR", shell_offsite.as_posix())
    assert drill.main(["--offsite"]) == 0
    run = fake.find("docker", "run")[0]
    restore_mount = (shell_offsite / "postgres" / "20261016T100000Z").resolve().as_posix()
    assert f"{restore_mount}:/restore:ro" in run
    verify = fake.find("docker", "compose", "run")[0]
    assert verify[-4:] == ["--verify-set", "20261016T100000Z", "--backups-root", "/offsite"]
    assert _report(shell_offsite)["source"] == "offsite"
    assert not (env_offsite / "drills").exists()


def test_the_local_verify_argv_carries_no_backups_root() -> None:
    assert "--backups-root" not in drill.verify_argv("20261014T100000Z")
    assert "--backups-root" not in drill.verify_argv("20261014T100000Z", "/backups")
    assert drill.verify_argv("20261014T100000Z", "/offsite")[-2:] == ["--backups-root", "/offsite"]


def test_offsite_restores_from_the_env_folder_and_verifies_under_offsite(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeDocker()
    offsite = _setup_offsite(tmp_path, monkeypatch, fake)
    assert drill.main(["--offsite"]) == 0
    run = fake.find("docker", "run")[0]
    restore_mount = (offsite / "postgres" / "20261015T100000Z").resolve().as_posix()
    assert f"{restore_mount}:/restore:ro" in run
    verify = fake.find("docker", "compose", "run")
    assert verify == [
        [
            "docker",
            "compose",
            "run",
            "--rm",
            "-T",
            "jobs",
            "python",
            "-m",
            "operations.backup.duckdb_bundle_backup",
            "--verify-set",
            "20261015T100000Z",
            "--backups-root",
            "/offsite",
        ]
    ]
    report = _report(offsite)
    assert report["source"] == "offsite"
    assert report["ok"] is True
    assert report["postgres"]["set"] == "20261015T100000Z"
    assert report["data"]["set"] == "20261015T100000Z"
    assert not (tmp_path / "backups" / "drills").exists()


def test_a_backup_dir_equal_to_the_offsite_folder_is_accepted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeDocker()
    offsite = _setup_offsite(tmp_path, monkeypatch, fake)
    assert drill.main(["--backup-dir", str(offsite)]) == 0
    verify = fake.find("docker", "compose", "run")[0]
    assert verify[-2:] == ["--backups-root", "/offsite"]
    assert _report(offsite)["source"] == "offsite"


def test_offsite_with_the_same_backup_dir_is_accepted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeDocker()
    offsite = _setup_offsite(tmp_path, monkeypatch, fake)
    assert drill.main(["--offsite", "--backup-dir", str(offsite)]) == 0
    assert _report(offsite)["source"] == "offsite"


def test_offsite_with_another_backup_dir_refuses_with_exit_2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeDocker()
    _setup_offsite(tmp_path, monkeypatch, fake)
    assert drill.main(["--offsite", "--backup-dir", str(tmp_path / "backups")]) == 2
    assert not fake.find("docker", "run")
    assert not fake.find("docker", "compose", "run")


def test_another_folder_still_refuses_with_an_offsite_folder_configured(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeDocker()
    _setup_offsite(tmp_path, monkeypatch, fake)
    other = tmp_path / "other"
    for store in ("postgres", "duckdb", "bundle"):
        _make_set(other, store, "20261014T100000Z")
    assert drill.main(["--backup-dir", str(other)]) == 2
    assert not fake.find("docker", "run")
    assert not fake.find("docker", "compose", "run")
    assert not (other / "drills").exists()


def test_the_local_folder_keeps_the_local_verify_with_an_offsite_folder_configured(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeDocker()
    _setup_offsite(tmp_path, monkeypatch, fake)
    backups = tmp_path / "backups"
    assert drill.main([]) == 0
    verify = fake.find("docker", "compose", "run")[0]
    assert "--backups-root" not in verify
    assert verify[-2:] == ["--verify-set", "20261014T100000Z"]
    report = _report(backups)
    assert report["source"] == "local"


@pytest.mark.parametrize(
    ("flags", "source", "root"),
    [([], "local", None), (["--offsite"], "offsite", "/offsite")],
)
def test_one_folder_for_both_settings_reads_local_unless_offsite_is_passed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    flags: list[str],
    source: str,
    root: str | None,
) -> None:
    """BACKUP_DIR and OFFSITE_BACKUP_DIR name one folder: the local folder wins."""
    fake = FakeDocker()
    backups = _setup(tmp_path, monkeypatch, fake)
    (tmp_path / ".env").write_text(
        f"BACKUP_DIR={backups.as_posix()}\nOFFSITE_BACKUP_DIR={backups.as_posix()}\n",
        encoding="utf-8",
    )
    assert drill.main(flags) == 0
    verify = fake.find("docker", "compose", "run")[0]
    if root is None:
        assert "--backups-root" not in verify
        assert verify[-2:] == ["--verify-set", "20261014T100000Z"]
    else:
        assert verify[-2:] == ["--backups-root", root]
    assert _report(backups)["source"] == source


def test_offsite_with_skip_data_runs_no_verify_and_reports_off_site(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeDocker()
    offsite = _setup_offsite(tmp_path, monkeypatch, fake)
    assert drill.main(["--offsite", "--skip-data"]) == 0
    assert fake.find("docker", "run")
    assert not fake.find("docker", "compose", "run")
    report = _report(offsite)
    assert report["source"] == "offsite"
    assert report["data"] is None
    assert report["postgres"]["set"] == "20261015T100000Z"
    assert not (tmp_path / "backups" / "drills").exists()


def test_offsite_with_no_complete_set_refuses_with_exit_2(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = FakeDocker()
    offsite = _setup_offsite(tmp_path, monkeypatch, fake)
    (offsite / "postgres" / "20261015T100000Z" / "manifest.json").unlink()
    assert drill.main(["--offsite"]) == 2
    assert not fake.find("docker", "run")


# ---------------------------------------------------------------- the streaming runner


def test_the_streaming_runner_times_out_a_silent_command() -> None:
    import time as _time

    started = _time.monotonic()
    result = drill._run(
        [sys.executable, "-c", "import time; time.sleep(30)"], capture=False, timeout=1.0
    )
    assert _time.monotonic() - started < 15
    assert result.returncode != 0
    assert "timeout" in result.stdout


def test_the_streaming_runner_returns_the_output_and_exit_code() -> None:
    result = drill._run(
        [sys.executable, "-c", "print('one'); print('two'); raise SystemExit(3)"],
        capture=False,
        timeout=30.0,
    )
    assert result.returncode == 3
    assert result.stdout.splitlines() == ["one", "two"]


def test_the_drill_skips_a_set_whose_manifest_does_not_read(tmp_path):
    for name, body in (("20261013T100000Z", "{}"), ("20261014T100000Z", "{not json")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "manifest.json").write_text(body, encoding="utf-8")
    assert drill.complete_sets(tmp_path) == ["20261013T100000Z"]
    assert drill.pick_set(tmp_path, "latest") == "20261013T100000Z"


# ---------------------------------------------------------------- the scheduled run (SIM-658)


NOON = datetime(2026, 11, 25, 12, 0, tzinfo=UTC)
NIGHT = datetime(2026, 11, 25, 8, 0, tzinfo=UTC)


class BusyDocker(FakeDocker):
    """A FakeDocker whose engine answers only after ``down`` probes, with marks for ``marked`` probes."""

    def __init__(self, down: int = 0, marked: int = 0, **kwargs: Any) -> None:
        super().__init__(**kwargs)
        self.down = down
        self.marked = marked

    def __call__(
        self,
        argv: Sequence[str],
        cwd: Path | None = None,
        capture: bool = True,
        timeout: float | None = None,
    ) -> subprocess.CompletedProcess[str]:
        args = list(argv)
        if args[:2] == ["docker", "info"]:
            self.calls.append(args)
            if self.down > 0:
                self.down -= 1
                return subprocess.CompletedProcess(args, 1, "", "cannot connect")
            return subprocess.CompletedProcess(args, 0, "29.0.1\n", "")
        if args[:3] == ["docker", "compose", "exec"]:
            self.calls.append(args)
            if self.marked > 0:
                self.marked -= 1
                out = "/data/ingest_marks/nightly-rebuild.running\n"
                return subprocess.CompletedProcess(args, 0, out, "")
            return subprocess.CompletedProcess(args, 0, "", "")
        return super().__call__(argv, cwd=cwd, capture=capture, timeout=timeout)


def test_the_busy_reason_checks_docker_then_the_window_then_the_marks(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    window = "the time is inside the nightly jobs' window (05:00-11:15 UTC)"
    # Docker down inside the window: Docker is the reason.
    monkeypatch.setattr(drill, "_run", BusyDocker(down=1))
    assert drill.busy_reason(NIGHT) == "Docker does not answer"
    # A mark inside the window: the window is the reason, and no exec runs.
    fake = BusyDocker(marked=1)
    monkeypatch.setattr(drill, "_run", fake)
    assert drill.busy_reason(NIGHT) == window
    assert not fake.find("docker", "compose", "exec")
    assert drill.busy_reason(NIGHT.replace(hour=5, minute=0)) == window
    assert drill.busy_reason(NOON) == "a nightly job runs (nightly-rebuild.running)"
    # The window's edges, with no mark.
    monkeypatch.setattr(drill, "_run", BusyDocker())
    assert drill.busy_reason(NIGHT.replace(hour=4, minute=59)) is None
    assert drill.busy_reason(NIGHT.replace(hour=11, minute=15)) is None


def test_a_probe_that_hangs_reads_as_busy(monkeypatch: pytest.MonkeyPatch) -> None:
    def hang(argv: Sequence[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        assert kwargs.get("timeout"), argv
        raise subprocess.TimeoutExpired(list(argv), kwargs["timeout"])

    monkeypatch.setattr(drill, "_run", hang)
    assert drill.busy_reason(NOON) == "Docker does not answer"

    def exec_hangs(argv: Sequence[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if list(argv)[:2] == ["docker", "info"]:
            return subprocess.CompletedProcess(list(argv), 0, "29\n", "")
        raise subprocess.TimeoutExpired(list(argv), kwargs["timeout"])

    monkeypatch.setattr(drill, "_run", exec_hangs)
    assert drill.busy_reason(NOON) == "the jobs container does not answer"


def test_the_marks_come_from_find_in_the_jobs_container(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = BusyDocker(marked=1)
    monkeypatch.setattr(drill, "_run", fake)
    assert drill.running_marks() == ["nightly-rebuild.running"]
    assert fake.find("docker", "compose", "exec")[0] == [
        "docker",
        "compose",
        "exec",
        "-T",
        "jobs",
        "find",
        "/data/ingest_marks",
        "-maxdepth",
        "1",
        "-name",
        "*.running",
        "-mmin",
        "-360",
    ]


def test_a_failed_exec_reads_as_no_running_job(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_jobs(argv: Sequence[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(list(argv), 1, "", "service jobs is not running")

    monkeypatch.setattr(drill, "_run", no_jobs)
    assert drill.running_marks() == []


def test_the_wait_returns_once_free_and_logs_each_reason_once(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr(drill, "_run", BusyDocker(down=2, marked=1))
    monkeypatch.setattr(drill, "_utcnow", lambda: NOON)
    sleeps: list[float] = []
    monkeypatch.setattr(drill, "_sleep", sleeps.append)
    drill.wait_for_a_free_moment(timeout_s=600, poll_s=60, clock=lambda: 0.0)
    assert sleeps == [60, 60, 60]
    out = capsys.readouterr().out
    assert out.count("waiting: Docker does not answer") == 1
    assert out.count("waiting: a nightly job runs (nightly-rebuild.running)") == 1


def test_the_wait_refuses_after_its_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(drill, "_run", BusyDocker(down=100))
    monkeypatch.setattr(drill, "_utcnow", lambda: NOON)
    monkeypatch.setattr(drill, "_sleep", lambda s: None)
    ticks = iter(range(0, 100_000, 60))
    with pytest.raises(drill.DrillError, match=r"waited 0\.1 h, and Docker does not answer"):
        drill.wait_for_a_free_moment(timeout_s=360, poll_s=60, clock=lambda: float(next(ticks)))


def test_a_scheduled_drill_waits_for_docker_then_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = BusyDocker(down=2)
    backups = _setup(tmp_path, monkeypatch, fake)
    monkeypatch.setattr(drill, "_utcnow", lambda: NOON)
    assert drill.main(["--backup-dir", str(backups), "--scheduled"]) == 0
    assert len(fake.find("docker", "info")) == 3
    report = _report(backups)
    assert report["ok"] is True
    assert "refused" not in report
    # The probes ran before the leftover check, and the drill ran after them.
    first_ps = fake.calls.index(fake.find("docker", "ps", "-a")[0])
    last_info = max(i for i, c in enumerate(fake.calls) if c[:2] == ["docker", "info"])
    assert last_info < first_ps


def test_a_manual_drill_never_waits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = BusyDocker(down=5)
    backups = _setup(tmp_path, monkeypatch, fake)
    assert drill.main(["--backup-dir", str(backups), "--skip-data"]) == 0
    assert not fake.find("docker", "info")
    assert not fake.find("docker", "compose", "exec")


def test_a_scheduled_refusal_writes_a_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = BusyDocker(leftovers="sim525_drill_pg\n")
    backups = _setup(tmp_path, monkeypatch, fake)
    monkeypatch.setattr(drill, "_utcnow", lambda: NOON)
    assert drill.main(["--backup-dir", str(backups), "--scheduled"]) == 2
    assert not fake.find("docker", "run")
    reports = list((backups / "drills").glob("*.json"))
    assert [p.name for p in reports] == ["20261125T120000Z.json"]
    report = json.loads(reports[0].read_text(encoding="utf-8"))
    assert report["ok"] is False
    assert report["source"] == "local"
    assert report["postgres"] is None and report["data"] is None
    assert "a scratch container or volume already exists" in report["refused"]


def test_a_scheduled_timeout_refuses_with_a_report(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = BusyDocker(down=10_000)
    backups = _setup(tmp_path, monkeypatch, fake)
    monkeypatch.setattr(drill, "_utcnow", lambda: NOON)
    monkeypatch.setattr(drill, "SCHEDULED_WAIT_S", 0.0)
    assert drill.main(["--backup-dir", str(backups), "--scheduled"]) == 2
    report = _report(backups)
    assert report["refused"] == "waited 0.0 h, and Docker does not answer"
    assert not fake.find("docker", "ps")


def test_a_scheduled_refusal_with_no_backup_folder_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = BusyDocker()
    _setup(tmp_path, monkeypatch, fake)
    monkeypatch.setattr(drill, "_utcnow", lambda: NOON)
    missing = tmp_path / "absent"
    assert drill.main(["--backup-dir", str(missing), "--scheduled", "--skip-data"]) == 2
    assert not missing.exists()


# ---------------------------------------------------------------- one drill at a time


def test_the_lock_admits_one_drill_and_frees_on_release(_private_lock: Path) -> None:
    assert drill.take_lock() is True
    assert _private_lock.exists()
    assert drill.take_lock() is False
    drill.release_lock()
    assert not _private_lock.exists()
    assert drill.take_lock() is True


def test_a_stale_lock_is_removed(_private_lock: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _private_lock.write_text("123\n", encoding="utf-8")
    monkeypatch.setattr(drill, "LOCK_STALE_S", 0.0)
    assert drill.take_lock() is True


def test_a_manual_drill_refuses_while_another_holds_the_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _private_lock: Path
) -> None:
    fake = FakeDocker()
    backups = _setup(tmp_path, monkeypatch, fake)
    _private_lock.write_text("123\n", encoding="utf-8")
    assert drill.main(["--backup-dir", str(backups)]) == 2
    assert not fake.find("docker", "ps")
    # The refusal leaves the other drill's lock in place.
    assert _private_lock.exists()


def test_every_drill_releases_the_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _private_lock: Path
) -> None:
    fake = FakeDocker()
    backups = _setup(tmp_path, monkeypatch, fake)
    assert drill.main(["--backup-dir", str(backups)]) == 0
    assert not _private_lock.exists()
    assert drill.main(["--backup-dir", str(backups), "--set", "20991231T000000Z"]) == 2
    assert not _private_lock.exists()
    monkeypatch.setattr(drill, "wait_ready", lambda **kw: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        drill.main(["--backup-dir", str(backups)])
    assert not _private_lock.exists()


def test_a_scheduled_drill_waits_for_the_lock(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _private_lock: Path
) -> None:
    fake = BusyDocker()
    backups = _setup(tmp_path, monkeypatch, fake)
    monkeypatch.setattr(drill, "_utcnow", lambda: NOON)
    _private_lock.write_text("123\n", encoding="utf-8")
    polls: list[float] = []

    def sleep(seconds: float) -> None:
        # The other drill ends after the second look.
        polls.append(seconds)
        if len(polls) == 2:
            _private_lock.unlink()

    monkeypatch.setattr(drill, "_sleep", sleep)
    assert drill.main(["--backup-dir", str(backups), "--scheduled"]) == 0
    assert polls == [60.0, 60.0]
    assert _report(backups)["ok"] is True
    assert not _private_lock.exists()


def test_a_scheduled_crash_writes_a_report_and_raises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, _private_lock: Path
) -> None:
    fake = BusyDocker()
    backups = _setup(tmp_path, monkeypatch, fake)
    monkeypatch.setattr(drill, "_utcnow", lambda: NOON)

    def boom(*args: Any, **kwargs: Any) -> None:
        raise OSError("docker is not on PATH")

    monkeypatch.setattr(drill, "leftovers", boom)
    with pytest.raises(OSError):
        drill.main(["--backup-dir", str(backups), "--scheduled"])
    report = _report(backups)
    assert report["crashed"] == "OSError: docker is not on PATH"
    assert report["ok"] is False
    assert not _private_lock.exists()


def test_a_manual_crash_writes_no_report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeDocker()
    backups = _setup(tmp_path, monkeypatch, fake)
    monkeypatch.setattr(drill, "leftovers", lambda: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        drill.main(["--backup-dir", str(backups)])
    assert not (backups / "drills").exists()


# ---------------------------------------------------------------- the bounded runner


def test_the_bounded_runner_returns_the_output_and_exit_code() -> None:
    code = "import sys; print('out'); print('err', file=sys.stderr); sys.exit(3)"
    result = drill._run([sys.executable, "-c", code], timeout=30)
    assert result.returncode == 3
    assert result.stdout.strip() == "out"
    assert result.stderr.strip() == "err"


def test_the_bounded_runner_does_not_wait_for_a_child_that_holds_the_output() -> None:
    """A parent that times out while its child keeps the output open still returns at once."""
    import time

    child = "import time; time.sleep(8)"
    parent = (
        "import subprocess, sys, time; "
        f"subprocess.Popen([sys.executable, '-c', {child!r}]); time.sleep(8)"
    )
    started = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        drill._run([sys.executable, "-c", parent], timeout=1)
    assert time.monotonic() - started < 6
