"""Tests for the proof job check (v0.6.18 slice 07): `hyper_spec.py proof` against a job log.

Every test works in a temp git repository built from dev/tests/fixtures/specs/ and a fixture job
log under tmp_path. `HACF_HEAVY_LOCK_PATH` and `XDG_STATE_HOME` point at tmp_path, so no test reads
the real `heavy-job.log` or anything under `~/.local/state`, and none writes a log or touches the
lease. T5 compares the switch-off run with a golden recorded from the Start's `hyper_spec.py`.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from conftest import FIXTURES_DIR, SCRIPTS_DIR, GitRepo

SPECS = FIXTURES_DIR / "specs"
GOLDEN = FIXTURES_DIR / "proof_jobs" / "golden.json"
SCRIPT = SCRIPTS_DIR / "hyper_spec.py"
BETA = "missions/release-9.1.0/slices/02-beta"
RIG = "rig-one"
DROPPED = ("HACF_OUTBOX", "HACF_PROOF_JOBS", "HACF_PROOF_RIG", "OPENRIG_SESSION_NAME")
NOTE = "proof: job check: "


def build_spec_repo(repo: GitRepo) -> GitRepo:
    """Copy the v6 fixture tree into repo and commit it."""
    shutil.copytree(SPECS / "v6", repo.path, dirs_exist_ok=True)
    repo.commit("fixture specs")
    return repo


@pytest.fixture
def spec_repo(tmp_git_repo: GitRepo, monkeypatch: pytest.MonkeyPatch) -> GitRepo:
    """Return tmp_git_repo holding the v6 fixture tree; cwd is the repo."""
    build_spec_repo(tmp_git_repo)
    monkeypatch.chdir(tmp_git_repo.path)
    return tmp_git_repo


def _env(repo: GitRepo, extra: dict[str, str]) -> dict[str, str]:
    scratch = repo.scratch
    env = {k: v for k, v in repo.env.items() if k not in DROPPED}
    env["HACF_HEAVY_LOCK_PATH"] = str(scratch / "state" / "heavy-job.lock")
    env["XDG_STATE_HOME"] = str(scratch / "xdg-state")
    env.update(extra)
    return env


def run(repo: GitRepo, *args: str, script: Path = SCRIPT, **env: str):
    """Run hyper_spec.py in the repository with a clean job-log environment."""
    path = os.pathsep.join(
        d
        for d in os.environ.get("PATH", "").split(os.pathsep)
        if d and not (Path(d) / "rig").exists()
    )
    return subprocess.run(
        [sys.executable, str(script), *args],
        cwd=repo.path,
        env=_env(repo, {"PATH": path, **env}),
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def stamp(delta: timedelta, base: datetime) -> str:
    """Return base + delta as the log's UTC time."""
    return (base + delta).strftime("%Y-%m-%dT%H:%M:%SZ")


def release(at: str, job: str, rig: str | None = RIG, exit_code: int | None = 0) -> str:
    """Return one release line of the job log, as hacf-host.py writes it."""
    line = f"{at} release pid=1234 job={job} held=1.0s rig={rig or '-'} needs=0/0"
    return line + (f" exit={exit_code}" if exit_code is not None else "")


def write_log(repo: GitRepo, *lines: str) -> Path:
    """Write the fixture job log beside the fixture lock and return its path."""
    log = repo.scratch / "state" / "heavy-job.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    log.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return log


def begin(repo: GitRepo) -> datetime:
    """Record the beta slice's first `executing` event now and return its time."""
    detail = repo.scratch / "detail.txt"
    detail.write_text("start: test\n", encoding="utf-8")
    proc = run(
        repo, "progress", "--slice", BETA, "--event", "executing", "--detail-file", str(detail)
    )
    assert proc.returncode == 0, proc.stderr
    text = (repo.path / BETA / "PROGRESS.md").read_text(encoding="utf-8")
    found = re.search(r"^- (\d{4}-\S+) executing", text, re.MULTILINE)
    assert found
    return datetime.fromisoformat(found.group(1)).astimezone(timezone.utc)


def prove(repo: GitRepo, body: str, name: str = "01-qa.md", **env: str):
    """Write `proof` for the beta slice with this body; return (process, artifact text)."""
    path = repo.scratch / f"body-{name}"
    path.write_text(body, encoding="utf-8")
    head = repo.git("rev-parse", "HEAD").strip()
    proc = run(
        repo,
        "proof",
        "--slice",
        BETA,
        "--artifact-type",
        "qa",
        "--verdict",
        "PASS",
        "--candidate-sha",
        head,
        "--money-evidence",
        "tests pass",
        "--file",
        str(path),
        "--name",
        name,
        "--no-keep-ref",
        **env,
    )
    target = repo.path / BETA / "proof" / name
    return proc, target.read_text(encoding="utf-8") if target.is_file() else ""


def notes(proc: subprocess.CompletedProcess) -> list[str]:
    """Return the job-check warnings on stderr."""
    return [line[len(NOTE) :] for line in proc.stderr.splitlines() if line.startswith(NOTE)]


CHECK = {"HACF_PROOF_JOBS": "check", "HACF_PROOF_RIG": RIG}


def test_t1_cited_rc_differs_from_the_log(spec_repo: GitRepo) -> None:
    """A cited rc=0 where the line says exit=1: one warning, in the artifact, exit code as off."""
    now = begin(spec_repo)
    write_log(spec_repo, release(stamp(timedelta(minutes=5), now), "oracle", exit_code=1))
    body = "The oracle passed: job=oracle rc=0\n"
    off, _ = prove(spec_repo, body, "01-qa.md")
    proc, artifact = prove(spec_repo, body, "02-qa.md", **CHECK)
    assert proc.returncode == off.returncode == 0, proc.stderr
    found = notes(proc)
    assert len(found) == 1 and "job=oracle" in found[0] and "exit=1" in found[0]
    assert 'job_check: "1 cited, 0 manual, 1 warnings"' in artifact
    section = artifact.split("## Job check\n", 1)[1]
    assert "job=oracle" in section and "exit=1" in section
    assert artifact.startswith("---\n") and artifact.index("job_check") < artifact.index(
        "\n---\n", 4
    )
    assert "proof/02-qa.md" in (spec_repo.path / BETA / "PROOF.md").read_text(encoding="utf-8")


def test_t1_a_matching_rc_has_no_warning(spec_repo: GitRepo) -> None:
    """The cited rc equals the line's exit=: no warning, and the section says so."""
    now = begin(spec_repo)
    write_log(spec_repo, release(stamp(timedelta(minutes=5), now), "oracle", exit_code=0))
    proc, artifact = prove(spec_repo, "job=oracle rc=0\n", **CHECK)
    assert proc.returncode == 0 and notes(proc) == []
    assert 'job_check: "1 cited, 0 manual, 0 warnings"' in artifact
    assert artifact.endswith("## Job check\n\nno warnings\n")


def test_t2_no_citation_and_manual_only(spec_repo: GitRepo) -> None:
    """No citation at all is one warning; run=manual alone is counted and has none."""
    now = begin(spec_repo)
    write_log(spec_repo, release(stamp(timedelta(minutes=5), now), "oracle"))
    proc, artifact = prove(spec_repo, "The oracle passed.\n", "01-qa.md", **CHECK)
    assert proc.returncode == 0 and len(notes(proc)) == 1
    assert "cites no" in notes(proc)[0]
    assert 'job_check: "0 cited, 0 manual, 1 warnings"' in artifact
    proc, artifact = prove(spec_repo, "ran it by hand: run=manual rc=0\n", "02-qa.md", **CHECK)
    assert proc.returncode == 0 and notes(proc) == []
    assert 'job_check: "0 cited, 1 manual, 0 warnings"' in artifact


def test_t3_missing_job_no_exit_and_repeated_names(spec_repo: GitRepo) -> None:
    """No such job, a line without exit=, and a repeated name each warn once; at= settles it."""
    now = begin(spec_repo)
    first, second = stamp(timedelta(minutes=5), now), stamp(timedelta(minutes=9), now)
    write_log(
        spec_repo,
        release(stamp(timedelta(minutes=4), now), "release_export", exit_code=None),
        release(first, "again", exit_code=0),
        release(second, "again", exit_code=1),
    )
    proc, _ = prove(spec_repo, "job=nothing rc=0\n", "01-qa.md", **CHECK)
    assert len(notes(proc)) == 1 and "job=nothing" in notes(proc)[0]
    assert "no such release line" in notes(proc)[0]
    proc, _ = prove(spec_repo, "job=release_export rc=0\n", "02-qa.md", **CHECK)
    assert len(notes(proc)) == 1 and "release_export lines never do" in notes(proc)[0]
    proc, _ = prove(spec_repo, "job=again rc=0\n", "03-qa.md", **CHECK)
    assert len(notes(proc)) == 1 and "different exits" in notes(proc)[0]
    proc, _ = prove(spec_repo, f"job=again rc=0 at={first}\n", "04-qa.md", **CHECK)
    assert proc.returncode == 0 and notes(proc) == []
    proc, _ = prove(spec_repo, f"job=again rc=0 at={second}\n", "05-qa.md", **CHECK)
    assert len(notes(proc)) == 1 and "exit=1" in notes(proc)[0]


def test_t4_other_rig_and_before_the_first_executing_event(spec_repo: GitRepo) -> None:
    """A line from another rig, or from before the slice began, is not matched."""
    now = begin(spec_repo)
    after = stamp(timedelta(minutes=5), now)
    write_log(
        spec_repo,
        release(stamp(timedelta(hours=-1), now), "early", exit_code=0),
        release(after, "elsewhere", rig="rig-two", exit_code=0),
        release(after, "rigless", rig=None, exit_code=0),
        release(after, "mine", exit_code=0),
    )
    for n, job in enumerate(("early", "elsewhere", "rigless"), start=1):
        proc, _ = prove(spec_repo, f"job={job} rc=0\n", f"0{n}-qa.md", **CHECK)
        assert len(notes(proc)) == 1 and "no such release line" in notes(proc)[0], job
    proc, _ = prove(spec_repo, "job=mine rc=0\n", "04-qa.md", **CHECK)
    assert notes(proc) == []
    proc, _ = prove(spec_repo, "job=mine rc=0\n", "05-qa.md", HACF_PROOF_JOBS="check")
    assert any("no rig named" in n for n in notes(proc)) and proc.returncode == 0


def capture(repo: GitRepo, script: Path, **env: str) -> dict:
    """Run two proofs (one with --swimlane-sha) and return what they print and write."""
    head = repo.git("rev-parse", "HEAD").strip()
    now = datetime.now(timezone.utc)
    write_log(repo, release(stamp(timedelta(minutes=5), now), "oracle", exit_code=1))
    out: dict = {}
    for name, extra in (("01-qa.md", []), ("02-qa.md", ["--swimlane-sha", head])):
        body = repo.scratch / f"golden-{name}"
        body.write_text("Passed: job=oracle rc=0 and job=gone rc=0, run=manual rc=0\n", "utf-8")
        args = ["proof", "--slice", BETA, "--artifact-type", "qa", "--verdict", "PASS"]
        args += ["--candidate-sha", head, "--money-evidence", "tests pass", "--file", str(body)]
        proc = run(repo, *args, "--name", name, "--no-keep-ref", *extra, script=script, **env)
        artifact = (repo.path / BETA / "proof" / name).read_text(encoding="utf-8")
        out[name] = {
            "rc": proc.returncode,
            "stdout": proc.stdout.replace(head, "<HEAD>"),
            "stderr": proc.stderr,
            "artifact": artifact.replace(head, "<HEAD>"),
        }
    proof_md = (repo.path / BETA / "PROOF.md").read_text(encoding="utf-8")
    out["PROOF.md"] = proof_md.replace(head, "<HEAD>")
    return out


def test_t5_switch_unset_is_byte_for_byte_the_start(spec_repo: GitRepo) -> None:
    """Switch unset: stdout, stderr, exit code, artifacts and PROOF.md equal the golden."""
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert capture(spec_repo, SCRIPT) == golden


def test_t5_the_golden_can_fail(spec_repo: GitRepo) -> None:
    """The same comparison fails once the check runs: it is not vacuous."""
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert capture(spec_repo, SCRIPT, **CHECK) != golden


def test_t6_another_value_warns_and_the_config_key_checks(spec_repo: GitRepo) -> None:
    """HACF_PROOF_JOBS=yes warns once and checks nothing; proofs.job_log: check checks."""
    now = begin(spec_repo)
    write_log(spec_repo, release(stamp(timedelta(minutes=5), now), "oracle", exit_code=1))
    proc, artifact = prove(spec_repo, "job=oracle rc=0\n", "01-qa.md", HACF_PROOF_JOBS="yes")
    assert proc.returncode == 0 and len(notes(proc)) == 1 and "'yes'" in notes(proc)[0]
    assert "job_check" not in artifact and "## Job check" not in artifact
    local = spec_repo.path / ".agents" / "local"
    local.mkdir(parents=True)
    (local / "hacf.yml").write_text("proofs:\n  job_log: check\n", encoding="utf-8")
    proc, artifact = prove(spec_repo, "job=oracle rc=0\n", "02-qa.md", HACF_PROOF_RIG=RIG)
    assert len(notes(proc)) == 1 and "exit=1" in notes(proc)[0]
    assert 'job_check: "1 cited, 0 manual, 1 warnings"' in artifact
    (local / "hacf.yml").write_text("proofs:\n  job_log: sometimes\n", encoding="utf-8")
    proc, artifact = prove(spec_repo, "job=oracle rc=0\n", "03-qa.md", HACF_PROOF_RIG=RIG)
    assert len(notes(proc)) == 1 and "sometimes" in notes(proc)[0] and "job_check" not in artifact


def test_t7_jobs_prints_the_line_to_cite(spec_repo: GitRepo) -> None:
    """`jobs --name` prints one citation line per release line of this rig, newest last."""
    now = begin(spec_repo)
    first, second, third = (stamp(timedelta(minutes=m), now) for m in (5, 9, 12))
    write_log(
        spec_repo,
        release(second, "again", exit_code=1),
        release(first, "again", exit_code=0),
        release(third, "again", exit_code=None),
        release(first, "again", rig="rig-two", exit_code=7),
        release(first, "other", exit_code=0),
    )
    proc = run(spec_repo, "jobs", "--name", "again", HACF_PROOF_RIG=RIG)
    assert proc.returncode == 0 and proc.stderr == ""
    assert proc.stdout.splitlines() == [
        f"job=again rc=1 at={second}",
        f"job=again rc=0 at={first}",
        f"job=again rc=? at={third}",
    ]
    proc = run(
        spec_repo, "jobs", "--name", "again", "--since", second, "--json", HACF_PROOF_RIG=RIG
    )
    rows = json.loads(proc.stdout)
    assert [(r["rc"], r["at"]) for r in rows] == [(1, second), (None, third)]
    proc = run(spec_repo, "jobs", "--name", "again", "--since", "yesterday", HACF_PROOF_RIG=RIG)
    assert proc.returncode == 2


def test_t8_no_log_file_is_one_warning(spec_repo: GitRepo) -> None:
    """A missing log is one warning; the proof is written and the exit code is 0."""
    begin(spec_repo)
    proc, artifact = prove(spec_repo, "job=oracle rc=0\n", **CHECK)
    assert proc.returncode == 0 and len(notes(proc)) == 1 and "cannot be read" in notes(proc)[0]
    assert artifact and 'job_check: "1 cited, 0 manual, 1 warnings"' in artifact
    proc = run(spec_repo, "jobs", "--name", "oracle", HACF_PROOF_RIG=RIG)
    assert proc.returncode == 0 and proc.stdout == "" and "cannot be read" in proc.stderr


def test_f1_the_first_executing_event_sets_the_start(spec_repo: GitRepo) -> None:
    """A release line between the first and a later `executing` event is matched."""
    first = begin(spec_repo)
    outcomes = spec_repo.path / BETA / "PROGRESS.md"
    with outcomes.open("a", encoding="utf-8") as handle:
        for minutes, event in ((10, "executed"), (20, "audit_failed"), (30, "executing")):
            handle.write(f"- {(first + timedelta(minutes=minutes)).isoformat()} {event} - x\n")
    write_log(spec_repo, release(stamp(timedelta(minutes=25), first), "between", exit_code=0))
    proc, _ = prove(spec_repo, "job=between rc=0\n", **CHECK)
    assert proc.returncode == 0 and notes(proc) == [], proc.stderr


def test_f2_the_rig_comes_from_the_session_name(spec_repo: GitRepo) -> None:
    """OPENRIG_SESSION_NAME names the rig: this rig matches, another does not, a@b@c names none."""
    now = begin(spec_repo)
    write_log(spec_repo, release(stamp(timedelta(minutes=5), now), "mine", exit_code=0))
    on = {"HACF_PROOF_JOBS": "check"}
    proc, _ = prove(
        spec_repo, "job=mine rc=0\n", "01-qa.md", **on, OPENRIG_SESSION_NAME="a@rig-one"
    )
    assert proc.returncode == 0 and notes(proc) == [], proc.stderr
    proc, _ = prove(
        spec_repo, "job=mine rc=0\n", "02-qa.md", **on, OPENRIG_SESSION_NAME="a@rig-two"
    )
    assert len(notes(proc)) == 1 and "no such release line" in notes(proc)[0]
    proc, _ = prove(spec_repo, "job=mine rc=0\n", "03-qa.md", **on, OPENRIG_SESSION_NAME="a@b@c")
    assert any("no rig named" in n for n in notes(proc)) and proc.returncode == 0


def test_f3_swimlane_sha_and_the_check_write_both(spec_repo: GitRepo) -> None:
    """One proof with --swimlane-sha and the check on keeps both keys and the section."""
    now = begin(spec_repo)
    write_log(spec_repo, release(stamp(timedelta(minutes=5), now), "oracle", exit_code=1))
    head = spec_repo.git("rev-parse", "HEAD").strip()
    body = spec_repo.scratch / "both.md"
    body.write_text("job=oracle rc=0\n", encoding="utf-8")
    args = ["proof", "--slice", BETA, "--artifact-type", "qa", "--verdict", "PASS"]
    args += ["--candidate-sha", head, "--money-evidence", "tests pass", "--file", str(body)]
    proc = run(
        spec_repo, *args, "--name", "01-qa.md", "--no-keep-ref", "--swimlane-sha", head, **CHECK
    )
    assert proc.returncode == 0 and len(notes(proc)) == 1, proc.stderr
    artifact = (spec_repo.path / BETA / "proof" / "01-qa.md").read_text(encoding="utf-8")
    front = artifact.split("\n---\n", 1)[0]
    assert "swimlane_sha:" in front and head in front
    assert 'job_check: "1 cited, 0 manual, 1 warnings"' in front
    assert "## Job check" in artifact and "exit=1" in artifact.split("## Job check", 1)[1]


def test_p1_the_variable_wins_over_the_config_key(spec_repo: GitRepo) -> None:
    """HACF_PROOF_JOBS=yes beats proofs.job_log: check: one warning, no check."""
    now = begin(spec_repo)
    write_log(spec_repo, release(stamp(timedelta(minutes=5), now), "oracle", exit_code=1))
    local = spec_repo.path / ".agents" / "local"
    local.mkdir(parents=True)
    (local / "hacf.yml").write_text("proofs:\n  job_log: check\n", encoding="utf-8")
    proc, artifact = prove(
        spec_repo, "job=oracle rc=0\n", HACF_PROOF_JOBS="yes", HACF_PROOF_RIG=RIG
    )
    assert len(notes(proc)) == 1 and "'yes'" in notes(proc)[0]
    assert "job_check" not in artifact


def test_p2_a_malformed_config_file_counts_as_absent(spec_repo: GitRepo) -> None:
    """An unparsable hacf.yml leaves the check off, with no warning and exit code 0."""
    begin(spec_repo)
    local = spec_repo.path / ".agents" / "local"
    local.mkdir(parents=True)
    (local / "hacf.yml").write_text("proofs: [unclosed\n  job_log: : :\n", encoding="utf-8")
    proc, artifact = prove(spec_repo, "job=oracle rc=0\n", HACF_PROOF_RIG=RIG)
    assert proc.returncode == 0 and notes(proc) == [] and artifact
    assert "job_check" not in artifact


def test_p3_a_missing_log_warns_only_with_a_job_citation(spec_repo: GitRepo) -> None:
    """No log and no job= citation: only the no-citation warning, not 'cannot be read'."""
    begin(spec_repo)
    proc, _ = prove(spec_repo, "ran it by hand: run=manual rc=0\n", **CHECK)
    assert proc.returncode == 0 and notes(proc) == []
    proc, _ = prove(spec_repo, "Passed.\n", "02-qa.md", **CHECK)
    assert len(notes(proc)) == 1 and "cites no" in notes(proc)[0]


def test_p4_jobs_without_a_rig_lists_every_rig_with_a_notice(spec_repo: GitRepo) -> None:
    """No rig named: `jobs` says so on stderr and lists the line of every rig."""
    now = begin(spec_repo)
    at = stamp(timedelta(minutes=5), now)
    write_log(
        spec_repo,
        release(at, "again", rig="rig-one", exit_code=0),
        release(at, "again", rig="rig-two", exit_code=1),
    )
    proc = run(spec_repo, "jobs", "--name", "again")
    assert proc.returncode == 0 and "no rig named" in proc.stderr
    assert sorted(proc.stdout.splitlines()) == [
        f"job=again rc=0 at={at}",
        f"job=again rc=1 at={at}",
    ]
