"""SIM-658 — the two monthly restore drills as Windows scheduled tasks.

``operations/backup/schedule_drill.py`` writes one Task Scheduler definition per
backup folder and registers it with ``schtasks``. These tests replace the
``schtasks`` call with a fake, so they run on any OS and register nothing.
"""

from __future__ import annotations

import subprocess
import xml.etree.ElementTree as ET
from collections.abc import Sequence
from pathlib import Path

import pytest

import operations.backup.schedule_drill as sched

NS = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}
PYTHON = r"C:\Python313\python.exe"
USER = r"LAPTOP\owner"


def _parse(xml: str) -> ET.Element:
    # The declaration says UTF-16, the encoding of the file schtasks reads; drop it to parse a str.
    return ET.fromstring(xml.split("?>", 1)[1])


def _text(root: ET.Element, path: str) -> str:
    node = root.find(path, NS)
    assert node is not None, path
    return node.text or ""


@pytest.mark.parametrize("task", sched.TASKS, ids=lambda t: t.name)
def test_each_task_runs_the_drill_monthly_on_its_day(task: sched.DrillTask) -> None:
    root = _parse(sched.task_xml(task, PYTHON, USER))
    trigger = "t:Triggers/t:CalendarTrigger"
    assert _text(root, f"{trigger}/t:StartBoundary").endswith("T14:00:00")
    assert _text(root, f"{trigger}/t:ScheduleByMonth/t:DaysOfMonth/t:Day") == str(task.day)
    months = root.find(f"{trigger}/t:ScheduleByMonth/t:Months", NS)
    assert months is not None and len(months) == 12


def test_the_local_task_runs_on_the_1st_and_the_offsite_task_on_the_15th() -> None:
    days = {t.name: (t.day, t.offsite) for t in sched.TASKS}
    assert days == {"restore-drill-local": (1, False), "restore-drill-offsite": (15, True)}


@pytest.mark.parametrize("task", sched.TASKS, ids=lambda t: t.name)
def test_the_action_runs_the_scheduled_drill_hidden_from_the_checkout(
    task: sched.DrillTask,
) -> None:
    root = _parse(sched.task_xml(task, PYTHON, USER))
    exec_ = "t:Actions/t:Exec"
    assert _text(root, f"{exec_}/t:Command") == "powershell.exe"
    assert _text(root, f"{exec_}/t:WorkingDirectory") == str(sched.REPO)
    args = _text(root, f"{exec_}/t:Arguments")
    assert "-WindowStyle Hidden" in args
    script = sched.REPO / "operations" / "backup" / "backup_drill.py"
    expected = f"$ErrorActionPreference = 'Stop'; & '{PYTHON}' '{script}' --scheduled"
    if task.offsite:
        expected += " --offsite"
    assert f'-Command "{expected}; exit $LASTEXITCODE"' in args


def test_the_settings_suit_a_laptop() -> None:
    root = _parse(sched.task_xml(sched.TASKS[0], PYTHON, USER))
    settings = {
        "StartWhenAvailable": "true",
        "DisallowStartIfOnBatteries": "false",
        "StopIfGoingOnBatteries": "false",
        "MultipleInstancesPolicy": "IgnoreNew",
        "WakeToRun": "false",
        "ExecutionTimeLimit": "PT12H",
    }
    for name, value in settings.items():
        assert _text(root, f"t:Settings/t:{name}") == value, name
    assert _text(root, "t:Principals/t:Principal/t:LogonType") == "InteractiveToken"
    assert _text(root, "t:Principals/t:Principal/t:UserId") == USER
    assert _text(root, "t:Principals/t:Principal/t:RunLevel") == "LeastPrivilege"


def test_no_user_name_leaves_the_user_to_schtasks() -> None:
    root = _parse(sched.task_xml(sched.TASKS[0], PYTHON, ""))
    assert root.find("t:Principals/t:Principal/t:UserId", NS) is None


def test_a_quote_in_a_path_stays_one_powershell_string() -> None:
    command = sched.drill_command(r"C:\O'Neil\python.exe", offsite=False)
    assert r"; & 'C:\O''Neil\python.exe' " in command


def test_the_user_is_domain_backslash_name(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("USERNAME", "owner")
    monkeypatch.setenv("USERDOMAIN", "LAPTOP")
    assert sched.current_user() == r"LAPTOP\owner"
    monkeypatch.delenv("USERDOMAIN")
    assert sched.current_user() == "owner"
    monkeypatch.delenv("USERNAME")
    assert sched.current_user() == ""


class FakeSchtasks:
    """Records each schtasks call and keeps the XML each /Create read."""

    def __init__(self, rc: int = 0) -> None:
        self.calls: list[list[str]] = []
        self.xml: list[str] = []
        self.rc = rc

    def __call__(self, argv: Sequence[str]) -> subprocess.CompletedProcess[str]:
        args = list(argv)
        self.calls.append(args)
        if "/XML" in args:
            self.xml.append(Path(args[args.index("/XML") + 1]).read_text(encoding="utf-16"))
        return subprocess.CompletedProcess(
            args, self.rc, "", "ERROR: access denied" if self.rc else ""
        )


@pytest.fixture
def _main_checkout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point the script at a checkout that is not a worktree."""
    repo = tmp_path / "baseball_simulator_v2"
    monkeypatch.setattr(sched, "REPO", repo)
    return repo


@pytest.mark.parametrize(
    ("path", "worktree"),
    [
        (r"C:\Users\me\baseball_simulator_v2", False),
        (r"C:\Users\me\baseball_simulator_v2\.claude\worktrees\sim658-x", True),
        ("/app", False),
    ],
)
def test_a_worktree_is_recognised(path: str, worktree: bool) -> None:
    from pathlib import PureWindowsPath

    assert sched.in_worktree(Path(PureWindowsPath(path).as_posix())) is worktree


def test_register_refuses_in_a_worktree(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeSchtasks()
    monkeypatch.setattr(sched, "_run", fake)
    monkeypatch.setattr(sched, "REPO", tmp_path / ".claude" / "worktrees" / "sim658")
    assert sched.register(PYTHON, USER) == 2
    assert not fake.calls
    assert "register from the main checkout" in capsys.readouterr().err


@pytest.mark.usefixtures("_main_checkout")
def test_register_creates_both_tasks_from_utf16_files(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeSchtasks()
    monkeypatch.setattr(sched, "_run", fake)
    assert sched.register(PYTHON, USER) == 0
    names = [c[c.index("/TN") + 1] for c in fake.calls]
    assert names == [r"\baseball-sim\restore-drill-local", r"\baseball-sim\restore-drill-offsite"]
    for call in fake.calls:
        assert call[:2] == ["schtasks", "/Create"]
        assert call[-1] == "/F"
    assert fake.xml == [sched.task_xml(t, PYTHON, USER) for t in sched.TASKS]


@pytest.mark.usefixtures("_main_checkout")
def test_register_stops_and_exits_1_when_schtasks_fails(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeSchtasks(rc=1)
    monkeypatch.setattr(sched, "_run", fake)
    assert sched.register(PYTHON, USER) == 1
    assert len(fake.calls) == 1
    assert "access denied" in capsys.readouterr().err


def test_remove_deletes_both_tasks(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeSchtasks()
    monkeypatch.setattr(sched, "_run", fake)
    assert sched.main(["--remove"]) == 0
    assert fake.calls == [
        ["schtasks", "/Delete", "/TN", r"\baseball-sim\restore-drill-local", "/F"],
        ["schtasks", "/Delete", "/TN", r"\baseball-sim\restore-drill-offsite", "/F"],
    ]


def test_show_prints_both_definitions_and_registers_nothing(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake = FakeSchtasks()
    monkeypatch.setattr(sched, "_run", fake)
    assert sched.main(["--show"]) == 0
    out = capsys.readouterr().out
    assert out.count("<CalendarTrigger>") == 2
    assert not fake.calls
