"""Tests for the kept refs of proof candidates (B44): proof, the lint warning and keep-refs.

Every test works in a temp git repository; nothing runs the real rig or reads another repository.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

import hyper_openrig
import test_spec
from conftest import GitRepo
from test_spec import ALPHA, BETA, GAMMA, MISSION, _no_rig_path, body_file, lint, run

_no_git_env = test_spec._no_git_env  # autouse here too
spec_repo = test_spec.spec_repo

SLICE_ID = "OPR.9.1.0.2"
KEPT = f"refs/hacf/kept/{SLICE_ID}"
GONE = "deadbeef" * 5
GONE_TOO = "feedface" * 5
BETA_PROOF = f"{BETA}/proof"


def _proof(
    repo: GitRepo,
    tmp_path: Path,
    name: str,
    sha: str,
    *extra: str,
    folder: str = BETA,
    **env: str,
):
    args = ["--artifact-type", "qa", "--verdict", "PASS", "--money-evidence", "tests pass"]
    tail = ["--file", str(body_file(tmp_path)), "--name", name, *extra]
    return run(repo, "proof", "--slice", folder, "--candidate-sha", sha, *args, *tail, **env)


def _candidate(repo: GitRepo, name: str) -> str:
    text = (repo.path / BETA_PROOF / name).read_text(encoding="utf-8")
    return hyper_openrig.split_frontmatter(text)[2]["candidate_sha"]


def _dangling(repo: GitRepo, message: str) -> str:
    """Return a new commit no ref reaches."""
    return repo.git("commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", message).strip()


def _refs(repo: GitRepo) -> dict[str, str]:
    lines = repo.git("for-each-ref", "--format=%(refname) %(objectname)").splitlines()
    return dict(line.split(" ") for line in lines)


def _exists(repo: GitRepo, sha: str) -> bool:
    return repo.run(["git", "cat-file", "-e", f"{sha}^{{commit}}"]).returncode == 0


def _git_failing(tmp_path: Path, repo: GitRepo, command: str) -> tuple[str, Path]:
    """Return a PATH whose git logs each call and fails `command`, and the log."""
    bin_dir, log = tmp_path / "git-stub", tmp_path / "git-stub.log"
    bin_dir.mkdir(exist_ok=True)
    stub = bin_dir / "git"
    stub.write_text(
        f'#!/bin/sh\necho "$@" >> "{log}"\n'
        f'if [ "$1" = "{command}" ]; then echo "fatal: broken on purpose" >&2; exit 128; fi\n'
        f'exec "{shutil.which("git")}" "$@"\n',
        encoding="utf-8",
    )
    stub.chmod(0o700)
    return f"{bin_dir}{os.pathsep}{_no_rig_path()}", log


def _no_fixture_proofs(repo: GitRepo) -> None:
    for folder in (ALPHA, BETA, GAMMA):
        shutil.rmtree(repo.path / folder / "proof", ignore_errors=True)


# T1


def test_auto_candidate_outlives_gc(spec_repo: GitRepo, tmp_path: Path) -> None:
    """Clean files keep HEAD; two snapshots in a row both survive a full gc."""
    spec_repo.write("src/beta.py", "VALUE = 1\n")
    head = spec_repo.commit("beta v1")
    proc = _proof(spec_repo, tmp_path, "01-qa.md", "auto")
    assert proc.returncode == 0, proc.stderr
    assert f"proof: kept {KEPT}-proof01\n" in proc.stdout
    assert _refs(spec_repo)[f"{KEPT}-proof01"] == head

    snapshots = []
    for name, value in (("02-qa.md", 2), ("03-qa.md", 3)):
        spec_repo.write("src/beta.py", f"VALUE = {value}\n")
        proc = _proof(spec_repo, tmp_path, name, "auto")
        assert proc.returncode == 0, proc.stderr
        snapshots.append(_candidate(spec_repo, name))
    assert snapshots[0] != snapshots[1]
    assert _refs(spec_repo)[f"refs/hacf/candidates/{SLICE_ID}"] == snapshots[1]
    spec_repo.git("reflog", "expire", "--expire=now", "--all")
    spec_repo.git("gc", "-q", "--prune=now")
    assert all(_exists(spec_repo, sha) for sha in snapshots)


# T2


def test_explicit_sha_is_kept_and_no_ref_is_touched(spec_repo: GitRepo, tmp_path: Path) -> None:
    """Explicit and short shas are kept; a missing one is not; taken names are never moved."""
    head = spec_repo.git("rev-parse", "HEAD").strip()
    first, second = _dangling(spec_repo, "one"), _dangling(spec_repo, "two")

    proc = _proof(spec_repo, tmp_path, "01-qa.md", first[:10])
    assert proc.returncode == 0, proc.stderr
    assert _refs(spec_repo)[f"{KEPT}-proof01"] == first

    before = _refs(spec_repo)
    proc = _proof(spec_repo, tmp_path, "02-qa.md", GONE)
    assert proc.returncode == 0, proc.stderr
    assert "kept" not in proc.stdout and "warning" not in proc.stdout
    assert (spec_repo.path / BETA_PROOF / "02-qa.md").is_file() and _refs(spec_repo) == before

    spec_repo.git("update-ref", f"{KEPT}-proof03", head)  # taken by another commit
    proc = _proof(spec_repo, tmp_path, "03-qa.md", second)
    assert f"proof: kept {KEPT}-proof03-{second[:12]}\n" in proc.stdout
    refs = _refs(spec_repo)
    assert refs[f"{KEPT}-proof03"] == head and refs[f"{KEPT}-proof03-{second[:12]}"] == second

    spec_repo.git("update-ref", f"{KEPT}-proof04", second)  # equal: left alone
    before = _refs(spec_repo)
    proc = _proof(spec_repo, tmp_path, "04-qa.md", second)
    assert f"proof: kept {KEPT}-proof04\n" in proc.stdout and _refs(spec_repo) == before


def test_taken_names_and_symbolic_refs_are_left_alone(spec_repo: GitRepo, tmp_path: Path) -> None:
    """Both names taken is a warning; a dangling symbolic ref is not followed or replaced."""
    head = spec_repo.git("rev-parse", "HEAD").strip()
    first = _dangling(spec_repo, "one")
    spec_repo.git("update-ref", f"{KEPT}-proof01", head)
    spec_repo.git("update-ref", f"{KEPT}-proof01-{first[:12]}", head)
    before = _refs(spec_repo)
    proc = _proof(spec_repo, tmp_path, "01-qa.md", first)
    assert proc.returncode == 0, proc.stderr
    assert f"warning: no kept ref for {first[:12]}: " in proc.stdout
    assert _refs(spec_repo) == before

    spec_repo.git("symbolic-ref", f"{KEPT}-proof02", "refs/heads/nowhere")
    proc = _proof(spec_repo, tmp_path, "02-qa.md", first)
    assert proc.returncode == 0, proc.stderr
    assert f"proof: kept {KEPT}-proof02-{first[:12]}\n" in proc.stdout
    assert spec_repo.git("symbolic-ref", f"{KEPT}-proof02").strip() == "refs/heads/nowhere"
    assert "refs/heads/nowhere" not in _refs(spec_repo)


# T3


def test_lint_warns_about_a_commit_no_ref_reaches(spec_repo: GitRepo, tmp_path: Path) -> None:
    """One warning per proof and sha, exit 0, lint only; gone once a ref reaches the commit."""
    _no_fixture_proofs(spec_repo)
    loose, other = _dangling(spec_repo, "loose"), _dangling(spec_repo, "other")
    outbox = str(tmp_path / "outbox")  # proof writes no ref there
    _proof(spec_repo, tmp_path, "01-qa.md", loose, "--swimlane-sha", other, HACF_OUTBOX=outbox)
    _proof(spec_repo, tmp_path, "02-qa.md", loose, "--swimlane-sha", loose, HACF_OUTBOX=outbox)
    _proof(spec_repo, tmp_path, "03-qa.md", "legacy-unrecorded", HACF_OUTBOX=outbox)

    def message(key: str, sha: str) -> str:
        return (
            f"{key} {sha} exists but no ref reaches it, so git gc can delete it; "
            "run hyper_spec.py keep-refs --apply"
        )

    code, findings = lint(spec_repo, BETA)
    assert code == 0
    assert [(f["severity"], f["path"], f["code"], f["message"]) for f in findings] == [
        ("warning", f"{BETA_PROOF}/{name}", "proof_candidate_unref", message(key, sha))
        for name, key, sha in (
            ("01-qa.md", "candidate_sha", loose),
            ("01-qa.md", "swimlane_sha", other),
            ("02-qa.md", "candidate_sha", loose),
        )
    ]
    for command in (("resolve", BETA, "--json"), ("status", "--json")):
        proc = run(spec_repo, *command)
        assert proc.returncode == 0 and "no ref reaches" not in proc.stdout

    spec_repo.git("update-ref", "refs/heads/holds-loose", loose)
    spec_repo.git("update-ref", "refs/tags/holds-other", other)
    assert lint(spec_repo, BETA) == (0, [])


def test_lint_asks_git_once_and_says_when_it_cannot(spec_repo: GitRepo, tmp_path: Path) -> None:
    """All specs share one rev-list; when it fails there is one warning and exit 0."""
    _no_fixture_proofs(spec_repo)
    loose, other = _dangling(spec_repo, "loose"), _dangling(spec_repo, "other")
    outbox = str(tmp_path / "outbox")
    for folder, sha in ((ALPHA, loose), (BETA, other)):
        proc = _proof(spec_repo, tmp_path, "01-qa.md", sha, folder=folder, HACF_OUTBOX=outbox)
        assert proc.returncode == 0, proc.stderr

    path, log = _git_failing(tmp_path, spec_repo, "no-such-command")
    proc = run(spec_repo, "lint", "--mission", MISSION, path=path)
    assert proc.stdout.count("proof_candidate_unref") == 2, proc.stdout + proc.stderr
    assert log.read_text().count("rev-list --stdin --not --all") == 1

    path, _ = _git_failing(tmp_path, spec_repo, "rev-list")
    proc = run(spec_repo, "lint", BETA, path=path)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.count("proof_ref_check_failed: the proof ref check did not run") == 1
    assert "proof_candidate_unref" not in proc.stdout


# T4


def test_keep_refs_dry_apply_and_again(spec_repo: GitRepo, tmp_path: Path) -> None:
    """Dry run writes nothing, apply only adds refs, a second run has nothing to keep."""
    _no_fixture_proofs(spec_repo)
    loose, other = _dangling(spec_repo, "loose"), _dangling(spec_repo, "other")
    held, swim = _dangling(spec_repo, "held"), _dangling(spec_repo, "swim")
    spec_repo.git("update-ref", f"refs/hacf/kept/recovered-{held[:12]}", held)
    outbox = str(tmp_path / "outbox")
    for name, sha, swimlane in (
        ("01-qa.md", loose, swim),
        ("01-rev.md", other, None),  # the same <NN>
        ("02-qa.md", held, None),
        ("03-qa.md", GONE, swim),
        ("04-qa.md", GONE_TOO, None),
        ("05-qa.md", loose, None),  # already named above
    ):
        extra = ["--swimlane-sha", swimlane] if swimlane else []
        proc = _proof(spec_repo, tmp_path, name, sha, *extra, HACF_OUTBOX=outbox)
        assert proc.returncode == 0, proc.stderr
    closed = spec_repo.path / GAMMA / "proof"  # closed/ is swept too
    closed.mkdir()
    text = (spec_repo.path / BETA_PROOF / "02-qa.md").read_text(encoding="utf-8")
    shut = _dangling(spec_repo, "closed")
    (closed / "01-qa.md").write_text(text.replace(held, shut), encoding="utf-8")

    planned = [
        (f"{KEPT}-proof01", loose, f"{BETA_PROOF}/01-qa.md"),
        (f"{KEPT}-proof01-swimlane", swim, f"{BETA_PROOF}/01-qa.md"),
        (f"{KEPT}-proof01-{other[:12]}", other, f"{BETA_PROOF}/01-rev.md"),
        ("refs/hacf/kept/OPR.9.1.0.3-proof01", shut, f"{GAMMA}/proof/01-qa.md"),
    ]
    missing = [
        f"missing {GONE[:12]} ({BETA_PROOF}/03-qa.md): covered by swimlane_sha",
        f"missing {GONE_TOO[:12]} ({BETA_PROOF}/04-qa.md): not recoverable here",
    ]
    before = _refs(spec_repo)
    proc = run(spec_repo, "keep-refs")
    assert proc.returncode == 0, proc.stderr
    want = [f"would keep {ref} {sha[:12]} ({rel})" for ref, sha, rel in planned]
    assert sorted(proc.stdout.splitlines()) == sorted(want + missing)
    assert _refs(spec_repo) == before

    proc = run(spec_repo, "keep-refs", "--apply")
    assert proc.returncode == 0, proc.stderr
    want = [f"kept {ref} {sha[:12]}" for ref, sha, _ in planned]
    assert sorted(proc.stdout.splitlines()) == sorted(want + missing)
    assert _refs(spec_repo) == {**before, **{ref: sha for ref, sha, _ in planned}}

    after = _refs(spec_repo)
    proc = run(spec_repo, "keep-refs", "--apply")
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.splitlines() == [*missing, "keep-refs: nothing to keep"]
    assert _refs(spec_repo) == after


def test_keep_refs_reports_a_ref_it_cannot_write(spec_repo: GitRepo, tmp_path: Path) -> None:
    """A failed write is named and exits 1; the other refs are still written."""
    _no_fixture_proofs(spec_repo)
    loose, other = _dangling(spec_repo, "loose"), _dangling(spec_repo, "other")
    outbox = str(tmp_path / "outbox")
    _proof(spec_repo, tmp_path, "01-qa.md", loose, HACF_OUTBOX=outbox)
    _proof(spec_repo, tmp_path, "02-qa.md", other, HACF_OUTBOX=outbox)
    lock = spec_repo.path / ".git" / f"{KEPT}-proof01.lock"
    lock.parent.mkdir(parents=True)
    lock.write_text("", encoding="utf-8")
    proc = run(spec_repo, "keep-refs", "--apply")
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert f"warning: no kept ref for {loose[:12]}: " in proc.stdout
    assert _refs(spec_repo)[f"{KEPT}-proof02"] == other

    path, _ = _git_failing(tmp_path, spec_repo, "rev-list")
    before = _refs(spec_repo)
    proc = run(spec_repo, "keep-refs", "--apply", path=path)
    assert proc.returncode == 4 and "broken on purpose" in proc.stderr
    assert _refs(spec_repo) == before


def test_keep_refs_both_commits_missing(spec_repo: GitRepo, tmp_path: Path) -> None:
    """A missing candidate whose swimlane commit is missing too is not covered by it."""
    _no_fixture_proofs(spec_repo)
    outbox = str(tmp_path / "outbox")
    _proof(spec_repo, tmp_path, "01-qa.md", GONE, "--swimlane-sha", GONE_TOO, HACF_OUTBOX=outbox)
    proc = run(spec_repo, "keep-refs")
    assert proc.returncode == 0, proc.stderr
    rel = f"{BETA_PROOF}/01-qa.md"
    assert proc.stdout.splitlines() == [
        f"missing {GONE[:12]} ({rel}): not recoverable here",
        f"missing {GONE_TOO[:12]} ({rel}): not recoverable here",
        "keep-refs: nothing to keep",
    ]


def test_no_keep_ref_writes_the_proof_and_no_ref(spec_repo: GitRepo, tmp_path: Path) -> None:
    """--no-keep-ref is the engine's: the proof as always, no kept ref and no kept line."""
    loose = _dangling(spec_repo, "loose")
    before = _refs(spec_repo)
    proc = _proof(spec_repo, tmp_path, "01-qa.md", loose, "--no-keep-ref")
    assert proc.returncode == 0, proc.stderr
    assert "kept" not in proc.stdout and "warning" not in proc.stdout
    assert _candidate(spec_repo, "01-qa.md") == loose and _refs(spec_repo) == before


def test_kept_ref_git_calls_do_not_fetch(spec_repo: GitRepo, tmp_path: Path) -> None:
    """Every git call of the kept-ref code runs with GIT_NO_LAZY_FETCH=1."""
    bin_dir, log = tmp_path / "git-env", tmp_path / "git-env.log"
    bin_dir.mkdir()
    stub = bin_dir / "git"
    stub.write_text(
        f'#!/bin/sh\necho "lazy=${{GIT_NO_LAZY_FETCH:-unset}} $*" >> "{log}"\n'
        f'exec "{shutil.which("git")}" "$@"\n',
        encoding="utf-8",
    )
    stub.chmod(0o700)
    path = f"{bin_dir}{os.pathsep}{_no_rig_path()}"
    loose = _dangling(spec_repo, "loose")
    args = ["--artifact-type", "qa", "--verdict", "PASS", "--money-evidence", "fine"]
    tail = ["--file", str(body_file(tmp_path)), "--name", "01-qa.md"]
    proc = run(
        spec_repo, "proof", "--slice", BETA, "--candidate-sha", loose, *args, *tail, path=path
    )
    assert proc.returncode == 0, proc.stderr
    _proof(spec_repo, tmp_path, "02-qa.md", _dangling(spec_repo, "two"), "--no-keep-ref")
    proc = run(spec_repo, "keep-refs", "--apply", path=path)
    assert proc.returncode == 0, proc.stderr

    marks = ("^{commit}", "rev-list ", "symbolic-ref ", "show-ref ", "update-ref ")
    calls = [line for line in log.read_text().splitlines() if any(m in line for m in marks)]
    assert all(any(m in line for line in calls) for m in marks), calls
    assert [line for line in calls if not line.startswith("lazy=1 ")] == []


# T5


def test_outbox_writes_no_ref(spec_repo: GitRepo, tmp_path: Path) -> None:
    """Under HACF_OUTBOX keep-refs is refused and proof writes no ref."""
    loose = _dangling(spec_repo, "loose")
    before = _refs(spec_repo)
    outbox = str(tmp_path / "outbox")
    proc = _proof(spec_repo, tmp_path, "01-qa.md", loose, HACF_OUTBOX=outbox)
    assert proc.returncode == 0, proc.stderr
    assert "kept" not in proc.stdout and "warning" not in proc.stdout
    for args in (("keep-refs", "--apply"), ("keep-refs",)):
        proc = run(spec_repo, *args, HACF_OUTBOX=outbox)
        assert proc.returncode == 4 and "HACF_OUTBOX" in proc.stderr
    assert _refs(spec_repo) == before


# T6


def test_proof_stands_when_its_ref_cannot_be_written(spec_repo: GitRepo, tmp_path: Path) -> None:
    """A git failure on the ref is a warning with git's reason; the proof is there and exit is 0."""
    loose = _dangling(spec_repo, "loose")
    before = _refs(spec_repo)
    path, _ = _git_failing(tmp_path, spec_repo, "update-ref")
    args = ["--artifact-type", "qa", "--verdict", "PASS", "--money-evidence", "fine"]
    tail = ["--file", str(body_file(tmp_path)), "--name", "01-qa.md"]
    proc = run(
        spec_repo, "proof", "--slice", BETA, "--candidate-sha", loose, *args, *tail, path=path
    )
    assert proc.returncode == 0, proc.stderr
    assert f"warning: no kept ref for {loose[:12]}: fatal: broken on purpose" in proc.stdout
    assert _candidate(spec_repo, "01-qa.md") == loose and _refs(spec_repo) == before
    assert "- proof/01-qa.md - qa PASS: fine" in (spec_repo.path / BETA / "PROOF.md").read_text()
