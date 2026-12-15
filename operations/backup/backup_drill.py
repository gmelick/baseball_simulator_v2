"""operations/backup/backup_drill.py — prove that a backup set restores.

The drill runs on the host with the Windows ``py`` launcher and uses only the
standard library. It never touches the live database:

1. It refuses to start while another drill holds the drill lock, or while
   any ``sim525_*`` container or volume exists.
2. It starts a scratch Postgres cluster with no network, with the backup set
   mounted read-only at ``/restore``.
3. It runs the real ``pg_restore.sh`` against the scratch cluster.
4. It asks the jobs container to verify the DuckDB and bundle copies.
5. It removes the scratch container and its volume, whatever happened.
6. It writes ``<backup dir>/drills/<start time>.json`` and prints a report.

``--offsite`` (or a ``--backup-dir`` that is the off-site folder) restores from
the OneDrive copy; the jobs container reads it at ``/offsite``. A copy that
OneDrive made online-only downloads in full first, so that drill takes longer.

``--scheduled`` is for a run that no one watches (``schedule_drill.py``
registers two). Before step 1 the drill waits, up to seven hours, until Docker
answers, the time is outside 05:00 to 11:15 UTC (so a drill of up to two hours
ends before the 07:00 finals load), no nightly job runs and no other drill
holds the lock. When it refuses, it still writes a report, with the reason in
``refused``; when it crashes, the report holds the error in ``crashed``.

The drill reads ``BACKUP_DIR`` and ``OFFSITE_BACKUP_DIR`` as docker compose
does, so it names the same folders as the jobs container's mounts.

Exit 0 when every step passes, 1 when a step fails, 2 when the drill refuses
to start (another drill runs, a leftover scratch container, no complete set, a
backup folder the jobs container does not read, or a scheduled wait that ran
out).

Usage::

    py operations/backup/backup_drill.py [--set TS|latest] [--data-set TS|latest]
                               [--backup-dir PATH] [--offsite] [--scheduled]
                               [--keep-cluster] [--skip-data]
                               [--timeout-s 7200]
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Sequence
from datetime import datetime, timezone
from datetime import time as dtime
from pathlib import Path, PurePosixPath
from typing import Any

REPO = Path(__file__).resolve().parents[2]
# timezone.utc, not datetime.UTC, so the drill also runs on Python 3.10.
UTC = timezone.utc  # noqa: UP017

NAME = "sim525_drill_pg"
IMAGE = "postgres:15-alpine"
PG_USER = "baseball_user"
PG_DB = "baseball_sim"
RESTORE_SCRIPT = "/opt/baseball/backup/pg_restore.sh"
TAIL_LINES = 40
READY_TIMEOUT_S = 120.0
READY_POLL_S = 2.0
# Where the jobs container mounts the two backup folders.
LOCAL_ROOT = "/backups"
OFFSITE_ROOT = "/offsite"
# Where the jobs container keeps the nightly jobs' marks.
MARK_DIR = "/data/ingest_marks"
# A running mark at most this many minutes old belongs to a job that runs
# (the off-site copy's limit for a stale mark).
MARK_FRESH_MIN = 360
# A scheduled drill never starts inside this UTC window. The finals load starts
# at 07:00 and the off-site copy ends at about 10:45; the two hours before 07:00
# let a drill that starts at 04:59 end before the finals load.
NIGHTLY_WINDOW_UTC = (dtime(5, 0), dtime(11, 15))
# How long a scheduled drill waits for a free moment, and how often it looks.
# The wait outlasts the window, so a drill that wakes at 05:00 starts at 11:15.
SCHEDULED_WAIT_S = 7 * 3600.0
SCHEDULED_POLL_S = 60.0
# How long one Docker probe of the wait may take.
DOCKER_PROBE_TIMEOUT_S = 60.0
MARK_PROBE_TIMEOUT_S = 120.0
# One drill at a time on this laptop. A lock older than the stale limit
# belongs to a drill that died, and the next drill removes it.
LOCK_PATH = Path(tempfile.gettempdir()) / "sim525_drill.lock"
LOCK_STALE_S = 12 * 3600.0
STAMP_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
ID_FORMAT = "%Y%m%dT%H%M%SZ"


class DrillError(Exception):
    """A reason the drill refuses to start."""


def _sleep(seconds: float) -> None:
    """Sleep; the tests replace this function."""
    time.sleep(seconds)


def _utcnow() -> datetime:
    """Return the time now in UTC; the tests replace this function."""
    return datetime.now(UTC)


def _run(
    argv: Sequence[str],
    cwd: Path | None = None,
    capture: bool = True,
    timeout: float | None = None,
) -> subprocess.CompletedProcess[str]:
    """Run one command with no shell. Return its result.

    With ``capture`` the output comes back quietly. Without it the output also
    streams to the console, line by line. A captured command with a ``timeout``
    raises ``subprocess.TimeoutExpired`` (see ``_run_bounded``).
    """
    args = list(argv)
    if capture and timeout is not None:
        return _run_bounded(args, cwd, timeout)
    if capture:
        return subprocess.run(
            args,
            cwd=cwd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            shell=False,
        )
    lines: list[str] = []
    with subprocess.Popen(
        args,
        cwd=cwd,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        shell=False,
    ) as proc:
        stream = proc.stdout
        assert stream is not None

        def pump() -> None:
            # A daemon thread reads the output, so a silent hang cannot block the timeout.
            for line in stream:
                sys.stdout.write(line)
                sys.stdout.flush()
                lines.append(line)

        reader = threading.Thread(target=pump, daemon=True)
        reader.start()
        try:
            rc = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            proc.kill()
            rc = proc.wait()
            reader.join(timeout=5)
            lines.append(f"[drill] the command passed its {timeout:.0f} s timeout\n")
            code = rc if rc != 0 else -9
            return subprocess.CompletedProcess(args, code, "".join(lines), "")
        reader.join(timeout=5)
    return subprocess.CompletedProcess(args, rc, "".join(lines), "")


def _kill_tree(proc: subprocess.Popen[bytes]) -> None:
    """Kill a process and its children.

    ``docker compose`` runs as a child of ``docker.exe``; killing only the parent
    leaves the child running.
    """
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, check=False
        )
    proc.kill()
    try:
        proc.wait(timeout=5)
    except subprocess.TimeoutExpired:
        pass


def _run_bounded(
    args: list[str], cwd: Path | None, timeout: float
) -> subprocess.CompletedProcess[str]:
    """Run one command with its output in temporary files. Raise TimeoutExpired after ``timeout``.

    ``subprocess.run`` reads a pipe to its end after a timeout, and a child that
    holds the pipe (the compose plugin) then blocks it. A file has no end to wait for.
    """
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        proc = subprocess.Popen(args, cwd=cwd, stdout=out, stderr=err, shell=False)
        try:
            code = proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            _kill_tree(proc)
            raise
        out.seek(0)
        err.seek(0)
        stdout = out.read().decode("utf-8", errors="replace")
        stderr = err.read().decode("utf-8", errors="replace")
    return subprocess.CompletedProcess(args, code, stdout, stderr)


def log(message: str) -> None:
    """Print one stamped line."""
    stamp = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"[backup-drill {stamp}] {message}", flush=True)


def read_env_file(path: Path) -> dict[str, str]:
    """Return the KEY=VALUE lines of a dotenv file, each value without one pair of quotes."""
    values: dict[str, str] = {}
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return values
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if key:
            values[key] = value
    return values


def resolve_dir(flag: str | None, repo: Path, *, offsite: bool = False) -> Path:
    """Pick the backup folder, or with ``offsite`` the off-site folder.

    The flag wins. Else the variable (BACKUP_DIR or OFFSITE_BACKUP_DIR) as
    docker compose reads it: the shell environment first, then the repo's
    .env. An empty value takes the compose file's default (./backups or
    ./backups_offsite), as ``${VAR:-default}`` does.
    """
    if flag:
        return Path(flag).resolve()
    key, default = (
        ("OFFSITE_BACKUP_DIR", "backups_offsite") if offsite else ("BACKUP_DIR", "backups")
    )
    if key in os.environ:
        configured = os.environ[key]
    else:
        configured = read_env_file(repo / ".env").get(key, "")
    path = Path(configured) if configured else Path(default)
    if not path.is_absolute():
        path = repo / path
    return path.resolve()


def _manifest_reads(set_dir: Path) -> bool:
    """True when the set's manifest parses as a JSON object."""
    try:
        return isinstance(json.loads((set_dir / "manifest.json").read_text(encoding="utf-8")), dict)
    except (OSError, ValueError):
        return False


def complete_sets(store_dir: Path) -> list[str]:
    """Return the complete set names in a store folder, oldest first.

    This copy of ``find_sets.complete_sets`` exists because the drill runs as a
    host script and cannot import the package. Both count a set only when its
    manifest reads; tests/unit/operations/test_backup_sets.py holds the two,
    and the Postgres backup's shell lister, to the same sets.
    """
    if not store_dir.is_dir():
        return []
    return sorted(
        p.name
        for p in store_dir.iterdir()
        if p.is_dir() and not p.name.endswith(".partial") and _manifest_reads(p)
    )


def pick_set(store_dir: Path, which: str) -> str:
    """Return the named complete set, or the newest one for 'latest'."""
    names = complete_sets(store_dir)
    if which == "latest":
        if not names:
            raise DrillError(f"no complete set in {store_dir}")
        return names[-1]
    if which not in names:
        raise DrillError(
            f"set {which} is missing or has no manifest.json that reads in {store_dir}"
        )
    return which


def pick_data_set(backup_dir: Path, which: str) -> str:
    """Return one set id that is complete in both the duckdb and the bundle store.

    One data run writes both stores under one id. 'latest' picks the newest
    such id.
    """
    duckdb_sets = complete_sets(backup_dir / "duckdb")
    bundle_sets = complete_sets(backup_dir / "bundle")
    if which == "latest":
        if not duckdb_sets:
            raise DrillError(f"no complete set in {backup_dir / 'duckdb'}")
        if not bundle_sets:
            raise DrillError(f"no complete set in {backup_dir / 'bundle'}")
        shared = sorted(set(duckdb_sets) & set(bundle_sets))
        if not shared:
            raise DrillError("no set id is complete in both the duckdb and the bundle store")
        return shared[-1]
    for store, names in (("duckdb", duckdb_sets), ("bundle", bundle_sets)):
        if which not in names:
            raise DrillError(
                f"set {which} is missing or has no manifest.json that reads in {backup_dir / store}"
            )
    return which


def docker_run_argv(set_dir: Path, backup_scripts: Path) -> list[str]:
    """Return the argv that starts the scratch cluster."""
    return [
        "docker",
        "run",
        "-d",
        "--name",
        NAME,
        "--network",
        "none",
        "-e",
        "POSTGRES_HOST_AUTH_METHOD=trust",
        "-e",
        f"POSTGRES_USER={PG_USER}",
        "-e",
        f"POSTGRES_DB={PG_DB}",
        "-v",
        f"{NAME}:/var/lib/postgresql/data",
        "-v",
        f"{set_dir.resolve().as_posix()}:/restore:ro",
        "-v",
        f"{backup_scripts.resolve().as_posix()}:/opt/baseball/backup:ro",
        IMAGE,
    ]


def restore_ok(exit_code: int, output: str) -> bool:
    """Return True on exit 0, no ignored errors and a last line that starts 'RESTORE OK'."""
    if exit_code != 0 or "errors ignored" in output:
        return False
    lines = [line for line in output.splitlines() if line.strip()]
    return bool(lines) and lines[-1].startswith("RESTORE OK")


def leftovers() -> list[str]:
    """Return every sim525_* container and volume that exists."""
    found: list[str] = []
    for argv in (
        ["docker", "ps", "-a", "--filter", "name=sim525_", "--format", "{{.Names}}"],
        ["docker", "volume", "ls", "--filter", "name=sim525_", "--format", "{{.Name}}"],
    ):
        result = _run(argv)
        if result.returncode != 0:
            raise DrillError(f"'{' '.join(argv[:3])}' failed: {result.stderr.strip()}")
        found.extend(n.strip() for n in result.stdout.splitlines() if n.strip())
    return found


def ready_argv() -> list[str]:
    """Return the pg_isready probe of the final server.

    The image's entrypoint first runs a temporary server on the unix socket
    only, and a socket probe answers then. Only the final server listens on
    127.0.0.1, so a probe there answers once the real server is up.
    """
    return ["docker", "exec", NAME, "pg_isready", "-h", "127.0.0.1", "-U", PG_USER, "-d", PG_DB]


def wait_ready(
    timeout_s: float = READY_TIMEOUT_S,
    poll_s: float = READY_POLL_S,
    sleep: Callable[[float], None] | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> bool:
    """Poll pg_isready until the scratch cluster answers. Return False on a timeout."""
    pause = sleep if sleep is not None else _sleep
    deadline = clock() + timeout_s
    while True:
        result = _run(ready_argv())
        if result.returncode == 0:
            return True
        if clock() >= deadline:
            return False
        pause(poll_s)


def take_lock() -> bool:
    """Create the drill lock. Return False while another drill holds it.

    A lock older than ``LOCK_STALE_S`` belongs to a drill that died; the drill
    removes it and tries again.
    """
    for _ in range(2):
        try:
            fd = os.open(LOCK_PATH, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            try:
                age = time.time() - LOCK_PATH.stat().st_mtime
            except OSError:
                continue  # The holder released it a moment ago.
            if age < LOCK_STALE_S:
                return False
            log(f"removing a stale drill lock ({age / 3600:.1f} h old)")
            LOCK_PATH.unlink(missing_ok=True)
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(f"{os.getpid()}\n")
        return True
    return False


def release_lock() -> None:
    """Remove the drill lock."""
    LOCK_PATH.unlink(missing_ok=True)


def docker_answers() -> bool:
    """Return True when the Docker engine answers within ``DOCKER_PROBE_TIMEOUT_S``."""
    argv = ["docker", "info", "--format", "{{.ServerVersion}}"]
    try:
        return _run(argv, timeout=DOCKER_PROBE_TIMEOUT_S).returncode == 0
    except subprocess.TimeoutExpired:
        return False


def running_marks() -> list[str]:
    """Return the names of the fresh running marks in the jobs container.

    A failed exec (no jobs container) returns none: with no jobs container, no
    nightly job runs. An exec that passes ``MARK_PROBE_TIMEOUT_S`` raises
    ``subprocess.TimeoutExpired``.
    """
    argv = ["docker", "compose", "exec", "-T", "jobs", "find", MARK_DIR, "-maxdepth", "1"]
    argv += ["-name", "*.running", "-mmin", f"-{MARK_FRESH_MIN}"]
    result = _run(argv, cwd=REPO, timeout=MARK_PROBE_TIMEOUT_S)
    if result.returncode != 0:
        return []
    names = (PurePosixPath(line.strip()).name for line in result.stdout.splitlines())
    return sorted(name for name in names if name)


def busy_reason(now: datetime) -> str | None:
    """Return why a scheduled drill must wait now, or None when it may start."""
    if not docker_answers():
        return "Docker does not answer"
    start, end = NIGHTLY_WINDOW_UTC
    if start <= now.time() < end:
        return f"the time is inside the nightly jobs' window ({start:%H:%M}-{end:%H:%M} UTC)"
    try:
        marks = running_marks()
    except subprocess.TimeoutExpired:
        return "the jobs container does not answer"
    if marks:
        return "a nightly job runs (" + ", ".join(marks) + ")"
    return None


def wait_for_a_free_moment(
    timeout_s: float = SCHEDULED_WAIT_S,
    poll_s: float = SCHEDULED_POLL_S,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """Wait until ``busy_reason`` gives None and the drill takes the lock.

    On return the drill holds the lock. Raise DrillError after ``timeout_s``.
    """
    deadline = clock() + timeout_s
    last: str | None = None
    while True:
        reason = busy_reason(_utcnow())
        if reason is None:
            if take_lock():
                return
            reason = f"another drill runs (the lock {LOCK_PATH})"
        if reason != last:
            log(f"waiting: {reason}")
            last = reason
        if clock() >= deadline:
            raise DrillError(f"waited {timeout_s / 3600:.1f} h, and {reason}")
        _sleep(poll_s)


def write_report(backup_dir: Path, drill_id: str, report: dict[str, Any]) -> Path:
    """Write one report to ``<backup dir>/drills/<drill id>.json``. Return its path."""
    drills = backup_dir / "drills"
    drills.mkdir(parents=True, exist_ok=True)
    path = drills / f"{drill_id}.json"
    path.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return path


def _scheduled_report(
    backup_dir: Path, asked_at: datetime, source: str, key: str, reason: str
) -> None:
    """Write the report of a scheduled run that refused or crashed, when the folder exists."""
    if not backup_dir.is_dir():
        return
    report = {
        "started_at": asked_at.strftime(STAMP_FORMAT),
        "finished_at": _utcnow().strftime(STAMP_FORMAT),
        "source": source,
        key: reason,
        "postgres": None,
        "data": None,
        "ok": False,
    }
    try:
        write_report(backup_dir, asked_at.strftime(ID_FORMAT), report)
    except OSError as exc:
        print(f"backup_drill: the report did not write: {exc}", file=sys.stderr)


def _step(set_id: str, started: float, code: int, ok: bool, output: str) -> dict[str, Any]:
    """Return one step's part of the report, with the output's last lines."""
    return {
        "set": set_id,
        "seconds": round(time.monotonic() - started, 1),
        "ok": ok,
        "exit_code": code,
        "output_tail": output.splitlines()[-TAIL_LINES:],
    }


def _restore_postgres(set_id: str, set_dir: Path, timeout_s: float) -> dict[str, Any]:
    """Start the scratch cluster and restore the Postgres set into it. Return the step."""
    started = time.monotonic()
    log(f"starting the scratch cluster {NAME} for postgres set {set_id}")
    run = _run(docker_run_argv(set_dir, REPO / "operations" / "backup" / "postgres"))
    if run.returncode != 0:
        output = run.stdout + run.stderr
        log(f"docker run failed (exit {run.returncode})")
        return _step(set_id, started, run.returncode, False, output)
    if not wait_ready(timeout_s=READY_TIMEOUT_S, poll_s=READY_POLL_S):
        log(f"the scratch cluster did not answer pg_isready in {READY_TIMEOUT_S:.0f} s")
        return _step(set_id, started, -1, False, "pg_isready timed out\n")
    log("restoring the dump with pg_restore.sh")
    result = _run(
        ["docker", "exec", "-u", "postgres", NAME, "sh", RESTORE_SCRIPT, "/restore"],
        capture=False,
        timeout=timeout_s,
    )
    output = result.stdout + result.stderr
    return _step(set_id, started, result.returncode, restore_ok(result.returncode, output), output)


def verify_argv(data_set: str, container_root: str = LOCAL_ROOT) -> list[str]:
    """Return the argv of the data verify in the jobs container.

    A root other than the default ``/backups`` adds ``--backups-root <root>``.
    """
    argv = ["docker", "compose", "run", "--rm", "-T", "jobs", "python", "-m"]
    argv += ["operations.backup.duckdb_bundle_backup", "--verify-set", data_set]
    if container_root != LOCAL_ROOT:
        argv += ["--backups-root", container_root]
    return argv


def _verify_data(
    data_set: str, timeout_s: float, container_root: str = LOCAL_ROOT
) -> dict[str, Any]:
    """Verify the DuckDB and bundle copies in the jobs container. Return the step."""
    started = time.monotonic()
    log(
        f"verifying the duckdb and bundle copies (set {data_set}) "
        f"under {container_root} in the jobs container"
    )
    argv = verify_argv(data_set, container_root)
    result = _run(argv, cwd=REPO, capture=False, timeout=timeout_s)
    output = result.stdout + result.stderr
    return _step(data_set, started, result.returncode, result.returncode == 0, output)


def _cleanup() -> None:
    """Remove the scratch container and its volume."""
    log(f"removing the scratch container and volume {NAME}")
    for argv in (["docker", "rm", "-f", NAME], ["docker", "volume", "rm", NAME]):
        result = _run(argv)
        if result.returncode != 0:
            log(f"'{' '.join(argv)}' failed: {result.stderr.strip()}")


def _parse(argv: Sequence[str] | None) -> argparse.Namespace:
    """Return the parsed command line."""
    parser = argparse.ArgumentParser(
        description="Restore a backup set into a scratch cluster and verify the data copies."
    )
    parser.add_argument("--set", default="latest", help="postgres set TS or 'latest'")
    parser.add_argument("--data-set", default="latest", help="duckdb/bundle set TS or 'latest'")
    parser.add_argument(
        "--backup-dir",
        default=None,
        help="the backup folder (default: BACKUP_DIR from the shell, then .env)",
    )
    parser.add_argument(
        "--offsite",
        action="store_true",
        help="restore from the off-site copy (OFFSITE_BACKUP_DIR from the shell, then .env)",
    )
    parser.add_argument(
        "--scheduled",
        action="store_true",
        help="a run no one watches: wait up to 7 h for Docker and the nightly jobs, "
        "and write a report on a refusal",
    )
    parser.add_argument(
        "--keep-cluster", action="store_true", help="leave the scratch cluster for inspection"
    )
    parser.add_argument("--skip-data", action="store_true", help="skip the duckdb/bundle verify")
    parser.add_argument("--timeout-s", type=float, default=7200.0, help="per-step timeout")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the drill. Return its exit code."""
    args = _parse(argv)
    compose_dir = resolve_dir(None, REPO)
    offsite_dir = resolve_dir(None, REPO, offsite=True)
    backup_dir = offsite_dir if args.offsite else resolve_dir(args.backup_dir, REPO)
    # A --backup-dir that is the off-site folder also reads the off-site copy.
    # The local folder wins when the two are one folder.
    offsite = args.offsite or (backup_dir == offsite_dir and backup_dir != compose_dir)
    source = "offsite" if offsite else "local"
    container_root = OFFSITE_ROOT if offsite else LOCAL_ROOT
    asked_at = _utcnow()
    locked = False
    try:
        try:
            if args.offsite and args.backup_dir:
                flagged = resolve_dir(args.backup_dir, REPO)
                if flagged != offsite_dir:
                    raise DrillError(
                        f"--offsite reads {offsite_dir} (OFFSITE_BACKUP_DIR), "
                        f"not --backup-dir {flagged}; drop one of the two"
                    )
            if args.scheduled:
                wait_for_a_free_moment(SCHEDULED_WAIT_S, SCHEDULED_POLL_S)
            elif not take_lock():
                raise DrillError(
                    f"another drill runs (the lock {LOCK_PATH}; delete it if no drill runs)"
                )
            locked = True
            found = leftovers()
            if found:
                raise DrillError(
                    "a scratch container or volume already exists: "
                    + ", ".join(found)
                    + f" (remove it: docker rm -f {NAME}; docker volume rm {NAME})"
                )
            set_id = pick_set(backup_dir / "postgres", args.set)
            data_set_id: str | None = None
            if not args.skip_data:
                # The jobs container can verify only a folder it mounts.
                if not offsite and compose_dir != backup_dir:
                    raise DrillError(
                        f"--backup-dir {backup_dir} is not a folder the jobs container "
                        f"reads ({compose_dir}, BACKUP_DIR; {offsite_dir}, "
                        "OFFSITE_BACKUP_DIR); pass --skip-data or drop --backup-dir"
                    )
                data_set_id = pick_data_set(backup_dir, args.data_set)
            if not (REPO / "operations" / "backup" / "postgres").is_dir():
                raise DrillError(f"{REPO / 'operations' / 'backup' / 'postgres'} is missing")
        except DrillError as exc:
            print(f"backup_drill: refused: {exc}", file=sys.stderr)
            # No one watches a scheduled run, so its refusal goes into a report too.
            if args.scheduled:
                _scheduled_report(backup_dir, asked_at, source, "refused", str(exc))
            return 2
        return _run_drill(args, backup_dir, source, container_root, set_id, data_set_id)
    except Exception as exc:
        if args.scheduled:
            _scheduled_report(
                backup_dir, asked_at, source, "crashed", f"{type(exc).__name__}: {exc}"
            )
        raise
    finally:
        if locked:
            release_lock()


def _run_drill(
    args: argparse.Namespace,
    backup_dir: Path,
    source: str,
    container_root: str,
    set_id: str,
    data_set_id: str | None,
) -> int:
    """Restore the Postgres set, verify the data set, clean up and report. Return the exit code."""
    started_at = _utcnow()
    drill_id = started_at.strftime(ID_FORMAT)
    log(f"drill {drill_id}: backup folder {backup_dir} (source {source})")
    postgres: dict[str, Any] | None = None
    data: dict[str, Any] | None = None
    try:
        postgres = _restore_postgres(set_id, backup_dir / "postgres" / set_id, args.timeout_s)
        if data_set_id is not None:
            data = _verify_data(data_set_id, args.timeout_s, container_root)
    finally:
        if args.keep_cluster:
            log(f"keeping {NAME}; remove it with: docker rm -f {NAME}; docker volume rm {NAME}")
        else:
            _cleanup()

    ok = bool(postgres and postgres["ok"]) and (args.skip_data or bool(data and data["ok"]))
    report = {
        "started_at": started_at.strftime(STAMP_FORMAT),
        "finished_at": _utcnow().strftime(STAMP_FORMAT),
        "source": source,
        "postgres": postgres,
        "data": data,
        "ok": ok,
    }
    report_path = write_report(backup_dir, drill_id, report)

    print()
    print(f"Restore drill {drill_id}: {'PASS' if ok else 'FAIL'}")
    for label, part in (("postgres", postgres), ("data", data)):
        if part is None:
            print(f"  {label:<9} skipped")
            continue
        verdict = "ok" if part["ok"] else "FAILED"
        print(
            f"  {label:<9} set {part['set']}: {verdict} "
            f"(exit {part['exit_code']}, {part['seconds']} s)"
        )
    print(f"  source    {source} ({backup_dir})")
    print(f"  report    {report_path}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
