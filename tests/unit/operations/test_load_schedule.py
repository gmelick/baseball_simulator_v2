"""The two 07:30 UTC load jobs in the scheduler file, and the rebuild that waits for them."""

from __future__ import annotations

from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
OFELIA = ROOT / "deploy" / "ofelia" / "config.ini"
WAIT = ROOT / "operations" / "jobs" / "wait_for_ingest.sh"

JOBS = {
    "nightly-savant": "python -m ingest.savant.load_nightly",
    "nightly-bullpen": "python -m ingest.bullpens.load_bullpen_availability --missing",
}


@pytest.mark.parametrize(("job", "command"), JOBS.items())
def test_the_load_runs_nightly_in_the_jobs_container(job: str, command: str) -> None:
    text = OFELIA.read_text(encoding="utf-8")
    section = text.split(f'[job-exec "{job}"]', 1)[1].split("\n[", 1)[0]
    lines = [ln for ln in section.splitlines() if ln and not ln.startswith(";")]
    assert lines == [
        "schedule = 0 30 7 * * *",
        "container = baseball_simulator_v2-jobs-1",
        "user = appuser",
        "no-overlap = true",
        f"command = sh /app/operations/jobs/with_mark.sh {job} "
        f"sh /app/operations/jobs/with_retry.sh 6 {command}",
    ]


@pytest.mark.parametrize("job", JOBS)
def test_the_rebuild_waits_for_the_load(job: str) -> None:
    assert f"running {job}" in WAIT.read_text(encoding="utf-8")


@pytest.mark.parametrize("command", JOBS.values())
def test_the_command_names_a_module_that_exists(command: str) -> None:
    module = command.split()[2]
    assert (ROOT / (module.replace(".", "/") + ".py")).is_file()
