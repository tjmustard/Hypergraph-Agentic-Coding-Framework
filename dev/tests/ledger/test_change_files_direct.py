"""Direct mode is unchanged by change files (v0617 slice 02, T1).

The golden set in `golden/direct.json` was recorded from the tree before change files existed.
Each step keeps the exit code, stdout, stderr and a short digest of every file the command left
behind (the repository, its git directory's `hacf/`, and the outbox), with temp paths, commit
ids, dates and times replaced. Of `.git/config` it keeps only `changed` or `unchanged` against
its state before the first command: `git init` writes other keys on other hosts.
`HACF_GOLDEN_RECORD=1` records it again, which is
only right when direct mode is meant to change.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from pathlib import Path

import pytest
import yaml
from conftest import FIXTURES_DIR, REPO_ROOT, SCRIPTS_DIR, GitRepo

GOLDEN = Path(__file__).resolve().parent / "golden" / "direct.json"
RECORD_ENV = "HACF_GOLDEN_RECORD"
LEDGER = "spec/compiled/architecture.yml"
SAMPLE = "ledger_v2_sample.yml"
DIGEST_CHARS = 16  # a short prefix: no 64-hex literal goes in a test file
MISSION = "missions/release-0.6.0"

OUTSIDE = """\
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import hyper_ledger
report, result = hyper_ledger.apply_outbox(Path(sys.argv[2]), Path(sys.argv[3]))
print("\\n".join([*report, result.message]))
"""


class Recorder:
    """Run commands in one repository and collect what each of them did."""

    def __init__(self, repo: GitRepo, tmp_path: Path) -> None:
        """Keep the repository, the outbox and an outside dir, and the steps so far."""
        self.repo = repo
        self.tmp = tmp_path
        self.outbox = tmp_path / "outbox"
        self.outside = tmp_path / "outside"
        self.outside.mkdir()
        self.steps: dict[str, dict] = {}
        self.config = (repo.path / ".git" / "config").read_bytes()

    def text(self, value: str) -> str:
        """Replace what differs from run to run."""
        for path, label in (
            (os.path.realpath(self.tmp), "<tmp>"),
            (str(self.tmp), "<tmp>"),
            (str(REPO_ROOT), "<kit>"),
        ):
            value = value.replace(path, label)
        value = re.sub(r"\b[0-9a-f]{40}\b", "<sha>", value)
        value = re.sub(r"\b[0-9a-f]{64}\b", "<sha256>", value)
        value = re.sub(
            r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d(:\d\d(\.\d+)?)?(Z|[+-]\d\d:\d\d)?", "<time>", value
        )
        return re.sub(r"\b20\d\d-\d\d-\d\d\b", "<date>", value)

    def files(self) -> dict[str, str]:
        """Return a digest of every file a command could have written."""
        found = {}
        roots = [(self.repo.path, ""), (self.outbox, "<outbox>/"), (self.outside, "<outside>/")]
        for root, label in roots:
            for path in sorted(root.rglob("*")):
                rel = path.relative_to(root).as_posix()
                if rel.startswith(".git/") and not (
                    rel == ".git/config" or rel.startswith(".git/hacf/")
                ):
                    continue
                if not path.is_file():
                    continue
                if rel == ".git/config":
                    same = path.read_bytes() == self.config
                    found[label + rel] = "unchanged" if same else "changed"
                    continue
                content = self.text(path.read_bytes().decode("utf-8", "replace"))
                digest = hashlib.sha256(content.encode("utf-8")).hexdigest()
                found[label + rel] = digest[:DIGEST_CHARS]
        return found

    def run(self, name: str, script: str, *args: str, **env: str) -> int:
        """Run one framework script (or `-c <code>`) as a named step."""
        head = ["-c", script] if "\n" in script else [str(SCRIPTS_DIR / script)]
        env = {"HACF_OUTBOX": "", "HACF_AUTONOMOUS": "", "OPENRIG_SESSION_NAME": "", **env}
        proc = self.repo.run([sys.executable, *head, *args], **env)
        assert name not in self.steps, f"step name used twice: {name}"
        assert "Traceback" not in proc.stderr, proc.stderr
        self.steps[name] = {
            "rc": proc.returncode,
            "stdout": self.text(proc.stdout).splitlines(),
            "stderr": self.text(proc.stderr).splitlines(),
            "files": self.files(),
        }
        return proc.returncode

    def ledger(self, name: str, *args: str, **env: str) -> int:
        """Run hyper_ledger.py as a named step."""
        return self.run(name, "hyper_ledger.py", *args, **env)


def _writes(rec: Recorder) -> None:
    """The write operations, each with a success, a refusal and a success after it."""
    repo = rec.repo
    patch = repo.scratch / "patch.json"
    patch.write_text(
        json.dumps({"ledger_validate": {"description": "Reviewed rules."}}), encoding="utf-8"
    )
    bad_patch = repo.scratch / "bad-patch.json"
    bad_patch.write_text(json.dumps({"no_such_node": {}}), encoding="utf-8")
    new = ("ensure-node", "--id", "reporter", "--dimension", "Module", "--files", "src/report.py")
    rec.ledger("ensure_ok", *new)
    rec.ledger("ensure_refused", "ensure-node", "--id", "printer")
    rec.ledger(
        "ensure_after", "ensure-node", "--id", "reporter", "--depends-on", "component_ledger"
    )
    rec.ledger(
        "edges_ok", "set-edges", "--id", "component_ledger", "--add-depends-on", "sample_system"
    )
    rec.ledger(
        "edges_refused", "set-edges", "--id", "component_ledger", "--add-depends-on", "reporter"
    )
    rec.ledger(
        "edges_after",
        "set-edges",
        "--id",
        "component_ledger",
        "--remove-depends-on",
        "sample_system",
    )
    rec.ledger("mark_ok", "mark", "--dirty", "--ids", "component_ledger,reporter")
    rec.ledger("mark_refused", "mark", "--clean", "--ids", "reporter,no_such_node")
    rec.ledger("mark_after", "mark", "--needs-review", "--ids", "ledger_validate")
    rec.ledger("review_ok", "apply-review", "--patch", str(patch), "--slice", "S1")
    rec.ledger("review_refused", "apply-review", "--patch", str(bad_patch), "--slice", "S1")
    rec.ledger("review_after", "apply-review", "--patch", str(patch), "--slice", "S2")
    rec.ledger("remove_refused", "remove-node", "component_ledger", "--reason", "still used")
    rec.ledger("remove_ok", "remove-node", "reporter", "--reason", "not needed", "--slice", "S1")
    rec.ledger("remove_after", "mark", "--clean", "--ids", "component_ledger")
    rec.ledger("init_refused", "init")
    rec.ledger("init_elsewhere", "init", str(rec.outside / "fresh.yml"))


def _updater_and_reads(rec: Recorder) -> None:
    """Both updater forms and every ledger reader."""
    repo = rec.repo
    updater = "hypergraph_updater.py"
    rec.run("positional_ok", updater, LEDGER, "component_ledger")
    rec.run("positional_refused", updater, LEDGER, "no_such_node")
    repo.write("src/ledger/validate.py", "# validate, changed\n")
    repo.write("src/nobody.py", "# no node covers this\n")
    repo.write(".agents/ledger/README.txt", "not a change file\n")
    rec.run("diff_read", updater, "--from-diff", "HEAD")
    rec.run("diff_apply", updater, "--from-diff", "HEAD", "--apply", "--slice", "S1", "--json")
    rec.ledger("show", "show")
    rec.ledger("validate", "validate")
    rec.ledger("validate_json", "validate", "--json")
    rec.ledger("impact_nodes", "impact", "--nodes", "component_ledger")
    rec.ledger("impact_files", "impact", "--files", "src/ledger.py,src/nobody.py")
    rec.ledger("impact_diff", "impact", "--from-diff", "HEAD")
    rec.ledger("review_template", "review-template")
    rec.ledger("review_template_json", "review-template", "--json")


def _outbox_and_copy(rec: Recorder) -> None:
    """A write under HACF_OUTBOX, and apply-outbox on a copy outside the repository."""
    outbox = str(rec.outbox)
    rec.ledger("outbox_write", "mark", "--dirty", "--ids", "ledger_validate", HACF_OUTBOX=outbox)
    copy = rec.outside / "copy.yml"
    copy.write_bytes((rec.repo.path / LEDGER).read_bytes())
    rec.run("apply_outbox_copy", OUTSIDE, str(SCRIPTS_DIR), str(copy), outbox)


def _broken_config(rec: Recorder) -> None:
    """A hacf.yml that does not parse changes nothing in the ledger commands."""
    rec.repo.write(".agents/local/hacf.yml", "codegraph: [unclosed\n")
    rec.ledger("broken_config_mark", "mark", "--needs-review", "--ids", "ledger_validate")
    rec.run("broken_config_diff", "hypergraph_updater.py", "--from-diff", "HEAD", "--json")
    (rec.repo.path / ".agents" / "local" / "hacf.yml").unlink()


def _slices(rec: Recorder) -> None:
    """Run slice create with and without --touches."""
    scope = "hyper_scope.py"
    rec.run("project_init", scope, "project", "init")
    rec.run(
        "mission_create", scope, "mission", "create", "--name", "release-0.6.0", "--intent", "x."
    )
    base = ("slice", "create", "--mission", MISSION, "--intent", "One slice.")
    rec.run("slice_touches", scope, *base, "--name", "01-alpha", "--touches", "src/**,docs/*.md")
    rec.run("slice_whole_tree", scope, *base, "--name", "02-beta")


def record(repo: GitRepo, tmp_path: Path) -> dict[str, dict]:
    """Run every step and return what each did."""
    data = yaml.safe_load((FIXTURES_DIR / SAMPLE).read_text(encoding="utf-8"))
    repo.write(LEDGER, yaml.safe_dump(data, sort_keys=False))
    for rel in ("src/ledger.py", "src/ledger/validate.py", "README.md"):
        repo.write(rel, f"# {rel}\n")
    repo.commit("seed the ledger and its components")
    rec = Recorder(repo, tmp_path)
    _writes(rec)
    _updater_and_reads(rec)
    _outbox_and_copy(rec)
    _broken_config(rec)
    _slices(rec)
    return rec.steps


def test_direct_mode_matches_the_golden_set(tmp_git_repo: GitRepo, tmp_path: Path) -> None:
    """Every step ends with the recorded exit code, output and files."""
    steps = record(tmp_git_repo, tmp_path)
    if os.environ.get(RECORD_ENV) == "1":
        GOLDEN.parent.mkdir(exist_ok=True)
        GOLDEN.write_text(json.dumps(steps, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        pytest.skip(f"recorded {len(steps)} steps")
    golden = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert sorted(steps) == sorted(golden)
    for name, step in steps.items():
        assert step == golden[name], name
