"""Tests of the scheduler's live must-fixes (OPR.99.0.22.1).

A measured GPU check, no reservation for a head that cannot start on a HACF-empty host, and a
queued or holding job's own processes never foreign. Every test runs on conftest.py's isolated
host: temp state and lock, a fake `nvidia-smi` and a fake `rig` (no real queue row is made), and
the P129 guard.
"""

from __future__ import annotations

import contextlib
import fcntl
import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from . import test_scheduler as scheduler
from .conftest import TOOL
from .test_autopark import SEAT_CONFIG

PY = sys.executable
sched = scheduler.sched
finish, wait_for = scheduler.finish, scheduler.wait_for
CREATE = "queue create *"
GRAPHICS = tuple(
    (1000 + i, name, mb)
    for i, (name, mb) in enumerate(
        [("Xorg", 120), ("gnome-shell", 90), ("chrome", 210), ("code", 80), ("slack", 40),
         ("firefox", 150), ("nautilus", 10)]
    )
)  # fmt: skip
UNFIT = "{job}: cannot start on this host now ({why}); not reserved; keeps its place"


@pytest.fixture
def here(host, tool, monkeypatch: pytest.MonkeyPatch, sched):
    """The in-process tool on the isolated host, with no pause between GPU readings."""
    monkeypatch.setattr(tool, "GPU_SAMPLE_GAP_S", 0, raising=False)
    return tool


def stamp(minutes_ago: float = 0) -> str:
    """A UTC time as a ticket writes it."""
    moment = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    return moment.strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def put_ticket(
    sched, job: str, *, ram: int = 0, gpu: bool = False, minutes: float = 0,
    pid: int | None = None, rig: str | None = None, **extra: object,
) -> str:  # fmt: skip
    """A queue ticket as a v1 client writes it (no `lane`, no `fit_polls`); its file name."""
    name = f"{job}.json"
    sched.put_state(
        f"queue/{name}",
        {"schema": "hacf.host/v1", "job": job, "rig": rig, "pid": pid or os.getpid(), "tier": 0,
         "token": "t" * 16, "needs": {"ram_mb": ram, "gpu": gpu},
         "enqueued_at": stamp(minutes), **extra},
    )  # fmt: skip
    return name


def behind(tool, sched, mine: str, mem: int):
    """`_behind` for the ticket file `mine`, as a poll decides it."""
    tickets = tool.waiting_tickets(sched.host.state, sched.lock)
    config = tool.load_config()[0]
    return tool._behind(mine, tickets, mem, config, False)


@contextlib.contextmanager
def lock_held(sched):
    """Hold the (temp) heavy lock with no record, so an in-process poll never takes it."""
    sched.lock.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(sched.lock, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def poll(tool, sched, waiter, mem: int) -> str:
    """One admission check of `waiter` with `mem` MB available; why it still waits."""
    lease, reason = tool._take(waiter, sched.lock, lambda: mem, lambda: 0.0, "lock ")
    assert lease is None, reason
    return reason


def new_waiter(tool, job: str, *, ram: int = 0, gpu: bool = False, rig: str | None = None,
               minutes: float = 0):  # fmt: skip
    """A waiter as `job run` makes it, enqueued `minutes` ago."""
    waiter = tool._Waiter(job, rig, ram, gpu)
    waiter.enqueued_at = stamp(minutes)
    return waiter


def edit_ticket(sched, job: str, **changed: object) -> None:
    """Set keys of one job's ticket, keeping the others."""
    ticket = sched.tickets()[job]
    path = ticket.pop("file")
    path.write_text(json.dumps({**ticket, **changed}))


def creates(sched) -> list[dict]:
    """Each `rig queue create` call's options."""
    return [
        dict(zip(c[2::2], c[3::2], strict=False))
        for c in sched.host.rig.calls
        if c[:2] == ["queue", "create"]
    ]


def map_rig(sched, name: str, destination: str = "orch-lead@kernel") -> None:
    """Map `name` to a project whose kit routes updates to `destination`, with a fake `rig`."""
    root = sched.host.project(name)
    script = root / "openrig" / "hacf" / "bin" / "seat-config.py"
    script.parent.mkdir(parents=True)
    reply = sched.host.base / f"routing-{name}.json"
    routing = {"update.destination": {"value": {"session": destination}}}
    reply.write_text(json.dumps({"stdout": json.dumps({"routing": routing}), "rc": 0}))
    script.write_text(
        SEAT_CONFIG.format(log=str(sched.host.base / "seat-config.log"), reply=str(reply))
    )
    sched.host.write_config(f"projects:\n  {name}: {root}\n")
    sched.host.rig.reply("specs ls --json", [])
    sched.host.rig.reply(CREATE, {"qitemId": "qitem-1"})


def supervisor_log(sched) -> list[str]:
    """The host log's `fyi` lines."""
    path = sched.host.state / "supervisor.log"
    lines = path.read_text().splitlines() if path.exists() else []
    return [line for line in lines if line.split()[1] == "fyi"]


# ------------------------------------------------------------------------- M1: the measured GPU


def test_idle_graphics_clients_do_not_hold_a_gpu_job(sched) -> None:
    """R270, the live case: 7 listed clients, utilisation 0, 6,300 MB free: admitted."""
    sched.host.smi.set(util=(0,), free=6300, apps=GRAPHICS)
    code, _, err = finish(sched.job("gpu", "--gpu", "--wait-s", "0"))
    assert code == 0, err
    assert sched.ran() == ["gpu"]


@pytest.mark.parametrize(
    ("answers", "reason"),
    [
        ({"util": (95, 95)}, "gpu busy: utilisation 95% and 95% (≥ 30%)"),
        ({"util": (30, 41)}, "gpu busy: utilisation 30% and 41% (≥ 30%)"),
        ({"util": (95, 0)}, None),
        ({"util": (29,)}, None),
        ({"free": 1000}, "gpu busy: 1000 MB free (< 2048 MB)"),
        ({"free": 2048}, None),
        ({"rc": 9}, "gpu busy: nvidia-smi failed (exit 9)"),
        ({"free": "[N/A]"}, "gpu busy: nvidia-smi failed (unparsable: 0, [N/A], 8192)"),
    ],
    ids=["95-95", "30-41", "95-0", "29", "free-1000", "free-2048", "rc-9", "unparsable"],
)
def test_the_gpu_is_busy_only_when_measured_so(here, sched, answers, reason) -> None:
    """R270: two readings at or above the percentage, or too little free VRAM, or a failure."""
    sched.host.smi.set(apps=GRAPHICS, **answers)
    config = here.load_config()[0]
    assert here._gpu_busy(config, sched.host.state, sched.lock) == reason


def test_the_two_readings_are_one_second_apart_and_only_when_needed(tool, sched) -> None:
    """R270: the pause is injectable; an idle first reading needs no second one."""
    config = tool.load_config()[0]
    pauses: list[float] = []
    sched.host.smi.set(util=(95, 95))
    assert tool._gpu_busy(config, sched.host.state, sched.lock, sleep=pauses.append)
    assert pauses == [1.0]
    sched.host.smi.set()
    assert tool._gpu_busy(config, sched.host.state, sched.lock, sleep=pauses.append) is None
    assert pauses == [1.0]


def test_the_thresholds_come_from_the_config(here, sched) -> None:
    """gpu_busy_util_pct and gpu_min_free_mb."""
    sched.host.write_config("gpu_busy_util_pct: 50\ngpu_min_free_mb: 7000\n")
    config = here.load_config()[0]
    sched.host.smi.set(util=(49,), free=7000)
    assert here._gpu_busy(config, sched.host.state, sched.lock) is None
    sched.host.smi.set(util=(49,), free=6999)
    reason = here._gpu_busy(config, sched.host.state, sched.lock)
    assert reason == "gpu busy: 6999 MB free (< 7000 MB)"


def test_a_foreign_pattern_still_makes_the_gpu_busy(here, sched) -> None:
    """R270(1): unchanged."""
    marker = f"hacf-s0-foreign-{os.getpid()}-{time.monotonic_ns()}"
    sched.host.write_config(f"foreign_heavy_patterns: ['{marker}']\n")
    config = here.load_config()[0]
    foreign = sched.start([PY, "-c", "import time; time.sleep(30)", marker])
    wait_for(lambda: here._gpu_busy(config, sched.host.state, sched.lock))
    reason = here._gpu_busy(config, sched.host.state, sched.lock)
    assert reason.startswith(f"gpu busy: {foreign.pid} ")


def test_job_status_lists_gpu_apps_for_information(sched) -> None:
    """R270: the compute-apps list is shown, in text and as `gpu_apps`, and decides nothing."""
    sched.host.smi.set(apps=((1000, "Xorg", 120), (1002, "chrome", 210)))
    data = sched.status()
    assert data["gpu_apps"] == [
        {"pid": 1000, "name": "Xorg", "used_mb": 120},
        {"pid": 1002, "name": "chrome", "used_mb": 210},
    ]
    text = finish(sched.start([PY, str(TOOL), "job", "status"]))[1].splitlines()
    at = text.index("gpu apps (information only):")
    assert text[at + 1 : at + 3] == ["  1000, Xorg, 120 MiB", "  1002, chrome, 210 MiB"]
    sched.host.smi.set(rc=9)
    assert "gpu_apps" not in sched.status()


# ---------------------------------------------------------------- M2: no reservation when unfit


@pytest.mark.parametrize("variant", ["ram", "gpu", "v1"])
def test_an_unfit_head_holds_no_reservation(here, sched, variant: str) -> None:
    """R271, the 12-01 case: H is head for 30 min and cannot start; B behind it is not held."""
    extra: dict = {}
    mem = 12262
    if variant == "gpu":
        mem = 16000
        sched.host.smi.set(util=(95,))
    if variant == "v1":
        extra = {"blocked": {"kind": "ram", "reason": "MemAvailable 12262 MB < 12288 MB"}}
    head = put_ticket(sched, "H", ram=10240, gpu=True, minutes=30, **extra)
    assert "lane" not in json.loads((sched.queue / head).read_text())
    mine = put_ticket(sched, "B")
    assert behind(here, sched, mine, mem) is None
    order = here.waiting_tickets(sched.host.state, sched.lock)
    assert [t.job for t in order] == ["H", "B"]  # H keeps its place


def test_the_next_fittable_ticket_gets_the_reservation(here, sched) -> None:
    """R271: the clock is the next ticket's own enqueued time."""
    put_ticket(sched, "H", ram=10240, minutes=30)
    second = put_ticket(sched, "second", ram=9000, minutes=20, blocked={"kind": "ram"})
    mine = put_ticket(sched, "B")
    assert behind(here, sched, mine, 12262).name == second
    put_ticket(sched, "second", ram=9000, minutes=5, blocked={"kind": "ram"})
    assert behind(here, sched, mine, 12262) is None
    assert behind(here, sched, second, 12262) is None


def test_the_head_is_reserved_again_after_two_fitting_polls(
    here, sched, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R271: one fitting poll is not enough; after two, a new 0 MB arrival waits."""
    waiter = new_waiter(here, "H", ram=10240, gpu=True, minutes=30)
    with lock_held(sched):
        poll(here, sched, waiter, 12262)
        assert sched.tickets()["H"]["fit_polls"] == 0
        sched.memory(12700)
        poll(here, sched, waiter, 12700)
        assert sched.tickets()["H"]["fit_polls"] == 1
        assert here.job_status()["reserved"] is None
        poll(here, sched, waiter, 12700)
        assert sched.tickets()["H"]["fit_polls"] == 2
        assert here.job_status()["reserved"].startswith("reserved for: H (no rig, tier 0) since ")
        arrival = put_ticket(sched, "late")
        assert behind(here, sched, arrival, 12262 + 500).job == "H"
        poll(here, sched, waiter, 12262)  # unfit again: the count starts over
        assert sched.tickets()["H"]["fit_polls"] == 0
        assert behind(here, sched, arrival, 12262) is None


def test_a_holders_memory_counts_for_the_head(here, sched) -> None:
    """R271: unfit means it would not fit on a HACF-empty host; the holder's RSS is added back."""
    holder, done = sched.blocker()
    config = here.load_config()[0]
    used = here._rss_mb(here._holder_tree(sched.lock))
    assert used > 10
    sched.memory(10240)
    head = put_ticket(sched, "H", ram=10250 - 2048, minutes=30, blocked={"kind": "ram"})
    mine = put_ticket(sched, "B")
    assert behind(here, sched, mine, 10240).name == head
    assert config["reserve_mb"] == 2048
    done.touch()
    assert finish(holder)[0] == 0
    assert behind(here, sched, mine, 10240) is None


def test_a_holders_own_gpu_use_does_not_make_the_head_unfit(here, sched) -> None:
    """R271: busy because of a HACF holder is not busy 'for another reason'."""
    holder, done = sched.blocker("held", "--gpu")
    sched.host.smi.set(util=(95,))
    head = put_ticket(sched, "H", gpu=True, minutes=30)
    mine = put_ticket(sched, "B")
    assert behind(here, sched, mine, 16000).name == head
    done.touch()
    assert finish(holder)[0] == 0
    assert behind(here, sched, mine, 16000) is None


def test_the_unfit_line_is_printed_and_shown(sched) -> None:
    """R271: the waiter prints it and `job status` shows it, exactly."""
    sched.memory(12262)
    head = sched.job("H", "--ram-mb", "10240", "--gpu", "--wait-s", "3")
    sched.queued("H")
    line = UNFIT.format(
        job="H", why="need 12288 MB, available 12262 MB (0 MB of it in HACF holders)"
    )
    assert sched.status()["blocked_head"] == line
    text = finish(sched.start([PY, str(TOOL), "job", "status"]))[1]
    assert line in text.splitlines()
    code, _, err = finish(head)
    assert code == 75
    assert f"hacf-host: {line}" in err.splitlines(), err


def test_the_gpu_unfit_line_names_the_gpu_reason(sched) -> None:
    """R271: the MR 1 reason, with its numbers."""
    sched.host.smi.set(free=1000)
    sched.job("H", "--gpu", "--wait-s", "20")
    sched.queued("H")
    why = "gpu busy: 1000 MB free (< 2048 MB)"
    assert sched.status()["blocked_head"] == UNFIT.format(job="H", why=why)


def test_one_fyi_row_after_30_minutes_unfit(here, sched) -> None:
    """R271: one row to the rig's update destination, never twice."""
    map_rig(sched, "alpha")
    waiter = new_waiter(here, "H", ram=10240, rig="alpha", minutes=45)
    with lock_held(sched):
        poll(here, sched, waiter, 12262)
        assert creates(sched) == []  # 45 min queued, but only just seen unfit
        edit_ticket(sched, "H", unfit_since=stamp(29))
        poll(here, sched, waiter, 12262)
        assert creates(sched) == []
        edit_ticket(sched, "H", unfit_since=stamp(31))
        poll(here, sched, waiter, 12262)
        poll(here, sched, waiter, 12262)
    (sent,) = creates(sched)
    assert sent["--destination"] == "orch-lead@kernel"
    assert sent["--summary"] == "HACF host: H cannot start on this host"
    assert sent["--tags"] == "hacf:update,rig:alpha"
    assert "need 12288 MB, available 12262 MB" in sent["--body"]
    assert "for 31 minutes" in sent["--body"]
    assert "--human-intent" not in sent
    assert sched.tickets()["H"]["unfit_fyi_at"]
    (logged,) = supervisor_log(sched)
    assert " fyi alpha sent to orch-lead@kernel" in logged


def test_a_v1_heads_fyi_is_sent_once_by_a_waiter_that_sees_it(here, sched) -> None:
    """R271: a v1 head writes nothing of this itself."""
    map_rig(sched, "alpha")
    put_ticket(sched, "H", ram=10240, minutes=40, rig="alpha")
    first, second = new_waiter(here, "B"), new_waiter(here, "C")
    with lock_held(sched):
        poll(here, sched, first, 12262)
        assert creates(sched) == []
        edit_ticket(sched, "H", unfit_since=stamp(31))
        for waiter in (first, second, first):
            poll(here, sched, waiter, 12262)
    assert len(creates(sched)) == 1


def test_a_v1_head_that_fits_again_starts_its_clock_over(here, sched) -> None:
    """The 30 minutes are of being unfit, not of waiting."""
    put_ticket(sched, "H", ram=10240, minutes=40)
    waiter = new_waiter(here, "B")
    with lock_held(sched):
        poll(here, sched, waiter, 12262)
        assert sched.tickets()["H"]["unfit_since"]
        poll(here, sched, waiter, 16000)
        assert "unfit_since" not in sched.tickets()["H"]


@pytest.mark.parametrize("rig_name", [None, "unmapped"])
def test_an_unfit_head_with_no_project_gets_one_log_line(here, sched, rig_name) -> None:
    """R271: no row; one `fyi` log line."""
    sched.host.rig.reply(CREATE, {"qitemId": "qitem-1"})
    waiter = new_waiter(here, "H", ram=10240, rig=rig_name, minutes=40)
    with lock_held(sched):
        poll(here, sched, waiter, 12262)
        edit_ticket(sched, "H", unfit_since=stamp(31))
        poll(here, sched, waiter, 12262)
        poll(here, sched, waiter, 12262)
    assert creates(sched) == []
    (logged,) = supervisor_log(sched)
    assert f" fyi {rig_name or '-'} not sent: " in logged


def test_job_status_sends_nothing_and_marks_nothing(sched) -> None:
    """`job status` shows an unfit head; the FYI and its marks are the waiters' work."""
    map_rig(sched, "alpha")
    put_ticket(sched, "H", ram=900000, minutes=40, rig="alpha", unfit_since=stamp(31))
    before = scheduler.tree(sched.queue)
    assert sched.status()["blocked_head"].startswith("H: cannot start on this host now (")
    assert scheduler.tree(sched.queue) == before
    assert creates(sched) == []


# ------------------------------------------------------- M3, M4: HACF's own processes


SLEEP = "import time\ntime.sleep(60)\n"


def spawn(sched, argv: list[str], cwd: Path, **kwargs: object) -> subprocess.Popen:
    """Start argv in `cwd`; stopped at teardown with the rest of the sched's processes."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTEST_", "PYTHONSAFE"))}
    proc = subprocess.Popen(
        argv, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        start_new_session=True, **kwargs,
    )  # fmt: skip
    sched.procs.append(proc)
    return proc


def test_a_waiting_tickets_child_is_not_foreign(here, sched) -> None:
    """R272: a waiting pytest's worker that matches a foreign pattern."""
    marker = f"hacf-s0-worker-{os.getpid()}-{time.monotonic_ns()}"
    pid_file = sched.host.base / "worker.pid"
    code = (
        "import pathlib, subprocess, sys, time\n"
        "child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)',\n"
        f"                          {marker!r}])\n"
        f"pathlib.Path({str(pid_file)!r}).write_text(str(child.pid))\n"
        "try:\n    time.sleep(60)\nfinally:\n    child.kill()\n"
    )
    script = sched.host.base / "waiter.py"
    script.write_text("import signal, sys\nsignal.signal(15, lambda *a: sys.exit(0))\n" + code)
    owner = spawn(sched, [PY, str(script)], sched.host.base)
    wait_for(lambda: pid_file.exists() and pid_file.read_text())
    child = int(pid_file.read_text())
    put_ticket(sched, "W", pid=owner.pid)
    found = here.foreign_heavy([marker], sched.host.state, sched.lock)
    assert found == [], (child, found)


def heavy_family(sched) -> tuple[int, int, int, int]:
    """A `uv run`-style heavy parent, a `-m pytest` owner, its heavy child, and a stranger."""
    base = sched.host.base / "family"
    base.mkdir()
    pids = base / "pids"
    pids.mkdir()
    (base / "pytest.py").write_text(
        "import os, pathlib, subprocess, sys, time\n"
        f"pids = pathlib.Path({str(pids)!r})\n"
        "role = sys.argv[1]\n"
        "if role == 'owner':\n"
        "    subprocess.Popen([sys.executable, '-m', 'pytest', 'child'])\n"
        "(pids / role).write_text(str(os.getpid()))\n"
        "time.sleep(60)\n"
    )
    (base / "run").write_text(
        "import os, pathlib, subprocess, sys, time\n"
        f"(pathlib.Path({str(pids)!r}) / 'parent').write_text(str(os.getpid()))\n"
        f"subprocess.Popen([{PY!r}, '-m', 'pytest', 'owner'])\n"
        "time.sleep(60)\n"
    )
    uv = base / "uv"
    uv.symlink_to(os.path.realpath(PY))
    spawn(sched, [str(uv), "run", "pytest"], base)
    spawn(sched, [PY, "-m", "pytest", "stranger"], base)
    roles = ("parent", "owner", "child", "stranger")
    wait_for(lambda: all((pids / r).exists() and (pids / r).read_text() for r in roles))
    return tuple(int((pids / r).read_text()) for r in roles)


@contextlib.contextmanager
def family(sched):
    """The heavy family; every member's process group is killed afterwards."""
    found = heavy_family(sched)
    try:
        yield found
    finally:
        for proc in sched.procs:
            with contextlib.suppress(ProcessLookupError):
                os.killpg(proc.pid, 9)


def listed(lines: list[str]) -> set[int]:
    """The pids of `<pid> <args>` lines."""
    return {int(line.split()[0]) for line in lines}


def test_a_queued_jobs_own_processes_are_cooperating(here, sched) -> None:
    """R273: the owner, its wrapper and its worker; a heavy process with no ticket is not."""
    with family(sched) as (parent, owner, child, stranger):
        everyone = {parent, owner, child, stranger}
        wait_for(lambda: listed(here.non_cooperating()) >= everyone)  # no ticket: all listed
        put_ticket(sched, "W", pid=owner)
        assert listed(here.non_cooperating()) & everyone == {stranger}
        data = sched.status()
        assert listed(data["non_cooperating"]) & everyone == {stranger}
        assert owner in data["ticket_pids"] and data["ticket_pids"] == sorted(data["ticket_pids"])
        assert {parent, owner, child} <= set(data["cooperating_pids"])
        assert stranger not in data["cooperating_pids"]
        assert data["cooperating_pids"] == sorted(data["cooperating_pids"])
        assert {parent, owner, child} <= here.cooperating_pids(sched.host.state, sched.lock)
        text = finish(sched.start([PY, str(TOOL), "job", "status"]))[1].splitlines()
        assert f"cooperating processes: {len(data['cooperating_pids'])}" in text


def test_the_holder_records_pid_is_cooperating(sched) -> None:
    """R273: with its ancestors and its command."""
    holder, done = sched.blocker()
    data = sched.status()
    assert holder.pid in data["ticket_pids"]
    assert {holder.pid, os.getpid()} <= set(data["cooperating_pids"])
    done.touch()
    assert finish(holder)[0] == 0
    idle = sched.status()
    assert idle["ticket_pids"] == [] and idle["cooperating_pids"] == []


def test_a_holder_is_not_taken_and_requeued_by_a_waiting_job(sched) -> None:
    """R273, the take-and-requeue regression: eta's in-slot check beside a waiting pytest."""
    work = sched.host.base / "requeue"
    work.mkdir()
    go = work / "go"
    seen = work / "seen.json"
    checker = work / "checker.py"
    checker.write_text(
        "import json, pathlib, subprocess, sys, time\n"
        f"go = pathlib.Path({str(go)!r})\n"
        "while not go.exists():\n    time.sleep(0.02)\n"
        f"done = subprocess.run([sys.executable, {str(TOOL)!r}, 'job', 'status', '--json'],\n"
        "                      capture_output=True, text=True, check=True)\n"
        "data = json.loads(done.stdout)\n"
        "ours = set(data.get('cooperating_pids', []))\n"
        f"foreign = [ln for ln in data['non_cooperating'] if {str(work)!r} in ln\n"
        "           and int(ln.split()[0]) not in ours]\n"
        f"pathlib.Path({str(seen)!r}).write_text(json.dumps(foreign))\n"
        "if foreign:\n    sys.exit(3)  # requeue at once\n"
        "time.sleep(1.5)\n"
    )
    waiting = work / "pytest"  # a pytest executable name: a conftest pytest blocked on the lock
    waiting.write_text(
        "import types\n"
        "module = types.ModuleType('hacf_host')\n"
        f"module.__file__ = {str(TOOL)!r}\n"
        f"exec(compile(open({str(TOOL)!r}).read(), {str(TOOL)!r}, 'exec'), module.__dict__)\n"
        "with module.acquire('second'):\n    pass\n"
    )
    holder = sched.job("first", command=[PY, str(checker)])
    wait_for(lambda: sched.holder().get("job") == "first")
    second = spawn(sched, [PY, str(waiting)], work)
    sched.queued("second")
    go.touch()
    assert finish(holder)[0] == 0, seen.read_text()
    assert finish(second)[0] == 0
    log = (sched.lock.parent / "heavy-job.log").read_text().splitlines()
    first = [line for line in log if " job=first " in f"{line} "]
    assert [line.split()[1] for line in first] == ["acquire", "release"], log
    held = float(first[1].split("held=")[1].split()[0].rstrip("s"))
    assert held >= 1.5, first
