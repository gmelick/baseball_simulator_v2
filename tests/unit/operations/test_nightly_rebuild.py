"""The nightly rebuild runs a failed bundle build once more, and only when there is time.

The image's random memory fault can surface as an ordinary exception with exit 1, which
``operations/jobs/with_retry.sh`` does not read as a crash. So
``operations/jobs/nightly_rebuild.sh`` gives the bundle step a second try after any
failure. The data backup waits two hours for the rebuild and then skips the DuckDB copy,
so a second try that could outlast that wait does not start.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import time
from datetime import UTC, datetime
from pathlib import Path

import pytest

from operations.backup.common import DATA_DEFAULTS

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "operations" / "jobs" / "nightly_rebuild.sh"
OFELIA = ROOT / "deploy" / "ofelia" / "config.ini"

PROFILES = "profiles.build_profiles"
BUNDLE = "bundle.build_bundle"

#: The longest of nine published bundle builds (20261207T082110Z) took 96 minutes.
LONGEST_BUILD_S = 96 * 60

pytestmark = pytest.mark.skipif(
    shutil.which("sh") is None or os.name == "nt",
    reason="POSIX shell scripts (CI and the container run them)",
)


class Night:
    """One run of the rebuild with a stand-in ``python`` that exits as told."""

    def __init__(self, tmp_path: Path) -> None:
        self.marks = tmp_path / "marks"
        self.marks.mkdir()
        # The finals load ran today, so the wait lets the rebuild go at once.
        today = datetime.now(UTC).strftime("%Y-%m-%d")
        (self.marks / "nightly-finals.last").write_text(f"{today} 0 x\n")
        self.calls = tmp_path / "calls"
        self.calls.write_text("")
        self.codes = tmp_path / "codes"
        self.codes.mkdir()
        self.bin = tmp_path / "bin"
        self.bin.mkdir()
        fake = self.bin / "python"
        # Called as `python -m <module> ...`: the n-th call of a module exits with
        # line n of its code file, and with 0 when the file has no such line.
        fake.write_text(
            "#!/bin/sh\n"
            f'echo "$2" >> "{self.calls}"\n'
            f'n=$(grep -cx "$2" "{self.calls}")\n'
            f'code=$(sed -n "${{n}}p" "{self.codes}/$2" 2>/dev/null)\n'
            'if [ "${code:-0}" -eq 139 ]; then echo "Fatal Python error: Segmentation fault"; fi\n'
            'exit "${code:-0}"\n'
        )
        fake.chmod(0o755)

    def exits(self, module: str, *codes: int) -> None:
        (self.codes / module).write_text("".join(f"{c}\n" for c in codes))

    def backup_waits_since(self, seconds: int) -> None:
        (self.marks / "nightly-backup.running").write_text(f"{int(time.time()) - seconds}\n")

    def run(self, command: list[str] | None = None) -> subprocess.CompletedProcess[str]:
        env = {
            **os.environ,
            "PATH": f"{self.bin}{os.pathsep}{os.environ.get('PATH', '')}",
            "BASEBALL_DB_DSN": "a-stand-in",
            "INGEST_MARK_DIR": str(self.marks),
            "INGEST_GRACE_S": "0",
            "RETRY_SLEEP_S": "0",
        }
        return subprocess.run(
            command or ["sh", str(SCRIPT)],
            env=env,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )

    def ran(self, module: str) -> int:
        return self.calls.read_text().split().count(module)


@pytest.fixture
def night(tmp_path: Path) -> Night:
    return Night(tmp_path)


def test_a_good_night_builds_once(night: Night) -> None:
    res = night.run()
    assert res.returncode == 0, res.stdout + res.stderr
    assert (night.ran(PROFILES), night.ran(BUNDLE)) == (1, 1)


def test_a_failed_bundle_build_runs_once_more(night: Night) -> None:
    """Exit 1 is how the memory fault looked on 2026-12-01 and 2026-12-17."""
    night.exits(BUNDLE, 1, 0)
    res = night.run()
    assert res.returncode == 0, res.stdout + res.stderr
    # The profiles of the first pass stand; only the bundle step runs again.
    assert (night.ran(PROFILES), night.ran(BUNDLE)) == (1, 2)
    assert "the bundle build exited 1; running it once more" in res.stdout


def test_a_build_that_fails_twice_fails_the_job(night: Night) -> None:
    night.exits(BUNDLE, 1, 3, 0)
    res = night.run()
    assert res.returncode == 3
    assert night.ran(BUNDLE) == 2


def test_no_second_try_when_the_backup_waited_too_long(night: Night) -> None:
    night.exits(BUNDLE, 1, 0)
    night.backup_waits_since(25 * 60)
    res = night.run()
    assert res.returncode == 1
    assert night.ran(BUNDLE) == 1
    assert "too late for a second try" in res.stdout


def test_a_second_try_while_the_backup_has_just_started_to_wait(night: Night) -> None:
    night.exits(BUNDLE, 1, 0)
    night.backup_waits_since(5 * 60)
    assert night.run().returncode == 0
    assert night.ran(BUNDLE) == 2


def test_a_dead_backup_mark_does_not_stop_the_second_try(night: Night) -> None:
    night.exits(BUNDLE, 1, 0)
    night.backup_waits_since(int(DATA_DEFAULTS["stale_s"]) + 60)
    assert night.run().returncode == 0
    assert night.ran(BUNDLE) == 2


def test_the_limit_leaves_room_for_the_longest_build() -> None:
    """A build that starts at the limit ends before the backup stops waiting."""
    found = re.search(r"REBUILD_RETRY_LIMIT_S:-(\d+)", SCRIPT.read_text(encoding="utf-8"))
    assert found is not None
    assert int(found.group(1)) + LONGEST_BUILD_S < DATA_DEFAULTS["wait_s"]


def test_a_profile_step_that_fails_stops_the_job(night: Night) -> None:
    night.exits(PROFILES, 2)
    assert night.run().returncode == 2
    assert (night.ran(PROFILES), night.ran(BUNDLE)) == (1, 0)


def test_a_profile_step_that_crashes_runs_again(night: Night) -> None:
    night.exits(PROFILES, 139, 0)
    assert night.run().returncode == 0
    assert (night.ran(PROFILES), night.ran(BUNDLE)) == (2, 1)


def test_the_scheduled_command_never_multiplies_the_tries(night: Night) -> None:
    """A bundle build that always crashes runs twice in the whole night, not six times."""
    section = OFELIA.read_text(encoding="utf-8").split('[job-exec "nightly-rebuild"]', 1)[1]
    found = re.search(r"^command = (.+)$", section, re.MULTILINE)
    assert found is not None
    night.exits(BUNDLE, *[139] * 9)
    res = night.run(shlex.split(found.group(1).replace("/app/", f"{ROOT}/")))
    assert res.returncode == 139
    assert (night.ran(PROFILES), night.ran(BUNDLE)) == (1, 2)
    assert (night.marks / "nightly-rebuild.last").read_text().split()[1] == "139"
