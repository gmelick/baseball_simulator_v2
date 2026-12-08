"""operations/backup/wait_for_quiet.py — step 2: wait until no job writes what this job reads.

A job marks itself running with ``<name>.running`` in the mark folder
(``operations/jobs/with_mark.sh``). The data backup waits while the rebuild or
the finals load runs. The off-site copy takes its copy lock, then waits while
the data backup or the Postgres backup runs.
"""

from __future__ import annotations

import os
import socket
import time
from collections.abc import Callable, Iterable
from pathlib import Path

from operations.backup.common import (
    DATA_DEFAULTS,
    OFFSITE_DEFAULTS,
    Clock,
    Sleep,
    _unlink_quiet,
    log_data,
    log_offsite,
)

# --- Both jobs ---------------------------------------------------------------------------------


def fresh_marks(mark_dir: Path, names: Iterable[str], stale_s: float, now: float) -> list[str]:
    """Return the jobs among ``names`` that run now.

    A job runs while its ``<name>.running`` mark (written by
    ``operations/jobs/with_mark.sh``) holds a start epoch younger than
    ``stale_s``. An older mark is one a dead job left.
    """
    fresh: list[str] = []
    for name in names:
        path = mark_dir / f"{name}.running"
        try:
            started = float(path.read_text(encoding="utf-8").strip() or 0)
        except (OSError, ValueError):
            continue
        if now - started < stale_s:
            fresh.append(name)
    return fresh


def wait_while_busy(
    busy: Callable[[float], list[str]],
    *,
    grace_s: float,
    wait_s: float,
    poll_s: float,
    clock: Clock,
    sleep: Sleep,
    log: Callable[[str], None],
) -> bool:
    """Wait while ``busy(now)`` names a running job. Return False on a timeout.

    The wait starts with ``grace_s``, so a job fired in the same second has
    time to write its mark.
    """
    if grace_s > 0:
        sleep(grace_s)
    deadline = clock() + wait_s
    while True:
        running = busy(clock())
        if not running:
            return True
        if clock() >= deadline:
            log(f"{', '.join(running)} still runs after {wait_s:.0f} s; the wait gives up")
            return False
        log(f"{', '.join(running)} runs; waiting {poll_s:.0f} s")
        sleep(poll_s)


# --- The data backup (10:00 UTC) --------------------------------------------------------------


#: The jobs that write the data stores. A backup waits while one runs.
WRITER_MARKS = ("nightly-rebuild", "nightly-finals")


def wait_for_marks(
    mark_dir: Path,
    *,
    grace_s: float = DATA_DEFAULTS["grace_s"],
    wait_s: float = DATA_DEFAULTS["wait_s"],
    poll_s: float = DATA_DEFAULTS["poll_s"],
    stale_s: float = DATA_DEFAULTS["stale_s"],
    clock: Clock = time.time,
    sleep: Sleep = time.sleep,
) -> bool:
    """Wait while a job that writes the data stores runs. Return False on a timeout."""
    return wait_while_busy(
        lambda now: fresh_marks(mark_dir, WRITER_MARKS, stale_s, now),
        grace_s=grace_s,
        wait_s=wait_s,
        poll_s=poll_s,
        clock=clock,
        sleep=sleep,
        log=log_data,
    )


# --- The off-site copy (10:30 UTC) ------------------------------------------------------------


#: The mark of the data backup job. The copy waits while it runs.
DATA_JOB_MARK = "nightly-backup"

#: The Postgres backup's lock file under the backup root: "<pid> <start epoch>".
POSTGRES_LOCK_OWNER = Path("postgres") / ".lock" / "owner"

#: The copy lock in the mark folder: "<pid> <start epoch> <host>".
COPY_LOCK = "offsite-copy.lock"


def postgres_lock_epoch(backups_root: Path) -> float | None:
    """Return the start epoch in the Postgres backup's lock, or None when none is readable."""
    try:
        fields = (backups_root / POSTGRES_LOCK_OWNER).read_text(encoding="utf-8").split()
    except OSError:
        return None
    if len(fields) < 2:
        return None
    try:
        return float(fields[1])
    except ValueError:
        return None


def busy_reasons(
    backups_root: Path,
    mark_dir: Path,
    *,
    stale_s: float,
    lock_stale_s: float,
    now: float,
) -> list[str]:
    """Return the backup jobs that run now. An empty list means the copy may start.

    A ``postgres/*.partial`` folder with no lock is a dead run, so the copy
    never waits on one.
    """
    reasons = [f"the {name} job" for name in fresh_marks(mark_dir, (DATA_JOB_MARK,), stale_s, now)]
    epoch = postgres_lock_epoch(backups_root)
    if epoch is not None and now - epoch < lock_stale_s:
        reasons.append("the Postgres backup (postgres/.lock)")
    return reasons


def wait_until_quiet(
    backups_root: Path,
    mark_dir: Path,
    *,
    grace_s: float = OFFSITE_DEFAULTS["grace_s"],
    wait_s: float = OFFSITE_DEFAULTS["wait_s"],
    poll_s: float = OFFSITE_DEFAULTS["poll_s"],
    stale_s: float = OFFSITE_DEFAULTS["stale_s"],
    lock_stale_s: float = OFFSITE_DEFAULTS["lock_stale_s"],
    clock: Clock = time.time,
    sleep: Sleep = time.sleep,
) -> bool:
    """Wait while a backup job runs. Return False on a timeout."""
    return wait_while_busy(
        lambda now: busy_reasons(
            backups_root, mark_dir, stale_s=stale_s, lock_stale_s=lock_stale_s, now=now
        ),
        grace_s=grace_s,
        wait_s=wait_s,
        poll_s=poll_s,
        clock=clock,
        sleep=sleep,
        log=log_offsite,
    )


def _pid_alive(pid: int) -> bool:
    """Return True when a process with this pid runs here. Only POSIX can probe a pid."""
    if os.name != "posix":
        return True  # on Windows os.kill(pid, 0) sends a signal; the lock's age decides
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except OSError:
        return True  # the process exists but belongs to another user
    return True


def lock_holder(lock: Path, *, lock_stale_s: float, now: float) -> str | None:
    """Return who holds the copy lock, or None when no live run holds it.

    A lock is stale when it is older than ``lock_stale_s``, or when this host
    took it and its pid is gone, so a crash rerun can take it. Another host's
    pid cannot be probed, so there only the age decides.
    """
    try:
        text = lock.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError as exc:
        return f"the lock cannot be read ({exc})"
    fields = text.split()
    try:
        pid: int | None = int(fields[0])
    except (IndexError, ValueError):
        pid = None
    try:
        epoch = float(fields[1])
    except (IndexError, ValueError):
        try:
            epoch = lock.stat().st_mtime
        except OSError:
            return None
    host = fields[2] if len(fields) > 2 else None
    age_s = now - epoch
    if age_s >= lock_stale_s:
        return None
    if pid is not None and host == socket.gethostname() and not _pid_alive(pid):
        return None
    owner = f"pid {pid}" if pid is not None else "an unknown pid"
    return f"{owner} on {host or 'an unknown host'}, {age_s:.0f} s old"


def take_lock(mark_dir: Path, *, lock_stale_s: float, now: float) -> tuple[Path | None, str | None]:
    """Take the copy lock. Return (the lock, None), or (None, the reason for a refusal).

    O_EXCL stops two runs from both creating the lock. A stale lock is removed
    and taken once more. When the mark folder cannot be written, the run goes
    on unlocked and says so, as ``with_mark.sh`` does.
    """
    lock = mark_dir / COPY_LOCK
    try:
        mark_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        log_offsite(f"cannot write the mark folder {mark_dir} ({exc}); the copy runs unlocked")
        return None, None
    for _attempt in range(2):
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
        except FileExistsError:
            holder = lock_holder(lock, lock_stale_s=lock_stale_s, now=now)
            if holder is not None:
                return None, f"another off-site copy run holds {lock} ({holder})"
            log_offsite(f"removing a stale copy lock {lock}")
            _unlink_quiet(lock)
            continue
        except OSError as exc:
            log_offsite(f"cannot create the copy lock {lock} ({exc}); the copy runs unlocked")
            return None, None
        try:
            os.write(fd, f"{os.getpid()} {int(now)} {socket.gethostname()}\n".encode())
        finally:
            os.close(fd)
        return lock, None
    return None, f"another off-site copy run took {lock}"


def release_lock(lock: Path) -> None:
    """Delete the copy lock when this run still owns it."""
    try:
        fields = lock.read_text(encoding="utf-8").split()
    except OSError:
        return
    if fields and fields[0] == str(os.getpid()):
        _unlink_quiet(lock)
