"""operations/backup/schedule_drill.py — run the restore drill once a month on each backup folder.

The script registers two Windows scheduled tasks on this laptop, in the task
folder ``\\baseball-sim\\``:

- ``restore-drill-local`` drills the local folder (``BACKUP_DIR``) on the 1st
  of each month at 14:00 local time.
- ``restore-drill-offsite`` drills the off-site folder (``OFFSITE_BACKUP_DIR``)
  on the 15th at 14:00.

Each task runs ``backup_drill.py --scheduled`` from this checkout in a hidden
PowerShell window. The drill waits up to seven hours for Docker and for the
nightly jobs, and it writes a report even when it refuses. A task whose time
passes while the laptop is off or asleep runs at the next chance. A task runs
only while you are logged on, because Docker Desktop runs only then, so it
needs no stored password. ``make backup-status`` shows the newest drill of
each folder.

The script runs on the host with the ``py`` launcher and uses only the
standard library. Run it from the main checkout: each task runs this
checkout's drill with the Python that registered it, so the script refuses to
register from a worktree. Run it again after a Python reinstall. A task whose
Python is gone exits 1 (Task Scheduler's last result), and the status line
turns OVERDUE after 35 days.

Usage::

    py operations/backup/schedule_drill.py           # register both tasks (replaces them)
    py operations/backup/schedule_drill.py --show    # print the two task definitions only
    py operations/backup/schedule_drill.py --remove  # delete both tasks

Exit 0 on success, 1 when schtasks fails, 2 when the checkout is a worktree.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from xml.sax.saxutils import escape

REPO = Path(__file__).resolve().parents[2]

#: The Task Scheduler folder that holds both tasks.
TASK_FOLDER = "\\baseball-sim\\"

#: The local time of day each task starts.
START_TIME = "14:00:00"

#: Task Scheduler stops a task after this long; the drill's own wait is seven hours.
TIME_LIMIT = "PT12H"

MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


@dataclass(frozen=True)
class DrillTask:
    """One scheduled drill: its task name, its day of the month and its folder."""

    name: str
    day: int
    offsite: bool
    description: str


TASKS = (
    DrillTask(
        "restore-drill-local",
        1,
        False,
        "The monthly restore drill of the local backup folder (BACKUP_DIR).",
    ),
    DrillTask(
        "restore-drill-offsite",
        15,
        True,
        "The monthly restore drill of the off-site backup folder (OFFSITE_BACKUP_DIR).",
    ),
)


def _run(argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
    """Run one command with no shell. The tests replace this function."""
    return subprocess.run(list(argv), capture_output=True, text=True, errors="replace", check=False)


def _ps_quote(text: str) -> str:
    """Return ``text`` as a single-quoted PowerShell string."""
    return "'" + text.replace("'", "''") + "'"


def drill_command(python: str, offsite: bool) -> str:
    """Return the PowerShell command a task runs. Its exit code is the drill's.

    ``$ErrorActionPreference = 'Stop'`` makes a missing Python exit 1; without
    it, PowerShell exits 0.
    """
    script = REPO / "operations" / "backup" / "backup_drill.py"
    command = "$ErrorActionPreference = 'Stop'; "
    command += f"& {_ps_quote(python)} {_ps_quote(str(script))} --scheduled"
    if offsite:
        command += " --offsite"
    return command + "; exit $LASTEXITCODE"


def task_xml(task: DrillTask, python: str, user: str) -> str:
    """Return the Task Scheduler definition of one drill task."""
    arguments = (
        "-NoProfile -NonInteractive -ExecutionPolicy Bypass -WindowStyle Hidden "
        f'-Command "{drill_command(python, task.offsite)}"'
    )
    months = "".join(f"<{month} />" for month in MONTHS)
    user_id = f"<UserId>{escape(user)}</UserId>" if user else ""
    return f"""<?xml version="1.0" encoding="UTF-16"?>
<Task version="1.2" xmlns="http://schemas.microsoft.com/windows/2004/02/mit/task">
  <RegistrationInfo>
    <Description>{escape(task.description)}</Description>
  </RegistrationInfo>
  <Triggers>
    <CalendarTrigger>
      <StartBoundary>2026-01-01T{START_TIME}</StartBoundary>
      <Enabled>true</Enabled>
      <ScheduleByMonth>
        <DaysOfMonth><Day>{task.day}</Day></DaysOfMonth>
        <Months>{months}</Months>
      </ScheduleByMonth>
    </CalendarTrigger>
  </Triggers>
  <Principals>
    <Principal id="Author">
      {user_id}
      <LogonType>InteractiveToken</LogonType>
      <RunLevel>LeastPrivilege</RunLevel>
    </Principal>
  </Principals>
  <Settings>
    <MultipleInstancesPolicy>IgnoreNew</MultipleInstancesPolicy>
    <DisallowStartIfOnBatteries>false</DisallowStartIfOnBatteries>
    <StopIfGoingOnBatteries>false</StopIfGoingOnBatteries>
    <StartWhenAvailable>true</StartWhenAvailable>
    <RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>
    <IdleSettings>
      <StopOnIdleEnd>false</StopOnIdleEnd>
      <RestartOnIdle>false</RestartOnIdle>
    </IdleSettings>
    <AllowStartOnDemand>true</AllowStartOnDemand>
    <Enabled>true</Enabled>
    <RunOnlyIfIdle>false</RunOnlyIfIdle>
    <WakeToRun>false</WakeToRun>
    <ExecutionTimeLimit>{TIME_LIMIT}</ExecutionTimeLimit>
  </Settings>
  <Actions Context="Author">
    <Exec>
      <Command>powershell.exe</Command>
      <Arguments>{escape(arguments)}</Arguments>
      <WorkingDirectory>{escape(str(REPO))}</WorkingDirectory>
    </Exec>
  </Actions>
</Task>
"""


def current_user() -> str:
    """Return this Windows user as DOMAIN\\name, or "" when the environment has no name."""
    name = os.environ.get("USERNAME", "")
    domain = os.environ.get("USERDOMAIN", "")
    if not name:
        return ""
    return f"{domain}\\{name}" if domain else name


def in_worktree(repo: Path) -> bool:
    """Return True when ``repo`` is a git worktree under ``.claude/worktrees``."""
    parts = [part.lower() for part in repo.parts]
    return any(a == ".claude" and b == "worktrees" for a, b in zip(parts, parts[1:], strict=False))


def register(python: str, user: str) -> int:
    """Register (or replace) both tasks. Return 0, 1 when schtasks fails, 2 in a worktree."""
    if in_worktree(REPO):
        print(
            f"schedule_drill: refused: {REPO} is a worktree, which is deleted on merge; "
            "register from the main checkout",
            file=sys.stderr,
        )
        return 2
    for task in TASKS:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / f"{task.name}.xml"
            path.write_text(task_xml(task, python, user), encoding="utf-16")
            result = _run(
                ["schtasks", "/Create", "/TN", TASK_FOLDER + task.name, "/XML", str(path), "/F"]
            )
        if result.returncode != 0:
            message = (result.stderr or result.stdout).strip()
            print(f"schedule_drill: schtasks failed for {task.name}: {message}", file=sys.stderr)
            return 1
        where = "the off-site folder" if task.offsite else "the local folder"
        print(
            f"registered {TASK_FOLDER}{task.name}: {where}, "
            f"day {task.day} of each month at {START_TIME[:5]}"
        )
    return 0


def remove() -> int:
    """Delete both tasks. Return 0, or 1 when schtasks fails for one."""
    code = 0
    for task in TASKS:
        result = _run(["schtasks", "/Delete", "/TN", TASK_FOLDER + task.name, "/F"])
        if result.returncode != 0:
            message = (result.stderr or result.stdout).strip()
            print(f"schedule_drill: schtasks failed for {task.name}: {message}", file=sys.stderr)
            code = 1
        else:
            print(f"removed {TASK_FOLDER}{task.name}")
    return code


def main(argv: Sequence[str] | None = None) -> int:
    """Run the command line. Return its exit code."""
    parser = argparse.ArgumentParser(
        description="Register the two monthly restore drills as Windows scheduled tasks."
    )
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--show", action="store_true", help="print the task definitions only")
    action.add_argument("--remove", action="store_true", help="delete both tasks")
    args = parser.parse_args(argv)
    if args.remove:
        return remove()
    if args.show:
        for task in TASKS:
            print(f"--- {TASK_FOLDER}{task.name}")
            print(task_xml(task, sys.executable, current_user()))
        return 0
    return register(sys.executable, current_user())


if __name__ == "__main__":
    sys.exit(main())
