"""Two slices on a branch, reviewed with change files on, leave no trace on main (v0617 slice 05).

This is the exit test of slices 02 to 05: it is the first place where the ledger's change files,
the lore change files, the review, the gate and the two skills' text run together. The commands
are not typed here: each one is taken from the text of /hyper-execute or /hyper-audit and run as
the skill gives it, with only its placeholders filled in. So a command that the text gets wrong
fails here.

Every repository is a throwaway one under tmp_path, with its own copy of .agents/scripts. Nothing
here turns the mode on anywhere else, runs a gated lore verb, or writes inside this checkout.
"""

from __future__ import annotations

import hashlib
import json
import re
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from conftest import FIXTURES_DIR, REPO_ROOT, SCRIPTS_DIR, GitRepo

EXECUTE = REPO_ROOT / ".agents/skills/hyper-execute/SKILL.md"
AUDIT = REPO_ROOT / ".agents/skills/hyper-audit/SKILL.md"
BASE = FIXTURES_DIR / "lore" / "base"
LEDGER = "spec/compiled/architecture.yml"
GRAPH = "lore_hypergraph.yml"
CHANGES = ".agents/ledger/changes"
PERSON = {"HACF_OUTBOX": "", "HACF_AUTONOMOUS": "", "OPENRIG_SESSION_NAME": ""}
FENCED = re.compile(r"^[ \t]*```bash[^\n]*\n(.*?)^[ \t]*```", re.M | re.S)
INLINE = re.compile(r"`(python3 \.agents/scripts/[^`]+)`")

# One entry per slice: the node it registers, the existing node it implements, its files.
SLICES = (
    {
        "dir": "missions/demo/slices/01-one",
        "sid": "OPR.1.1.1",
        "node": "feature_one",
        "parent": "alpha_engine",
        "new": "src/one.py",
        "edited": "src/alpha.py",
    },
    {
        "dir": "missions/demo/slices/02-two",
        "sid": "OPR.1.1.2",
        "node": "feature_two",
        "parent": "beta_store",
        "new": "src/two.py",
        "edited": "src/beta.py",
    },
)


def commands_of(path: Path) -> list[str]:
    """Return every `python3 .agents/scripts/...` command a skill gives, fenced or inline."""
    text = path.read_text(encoding="utf-8")
    found = []
    for block in FENCED.findall(text):
        found += [
            line.strip() for line in block.splitlines() if line.strip().startswith("python3 ")
        ]
    return found + INLINE.findall(text)


def command(skill: Path, needle: str) -> str:
    """Return the one command of a skill that holds `needle` (the same text wherever it repeats)."""
    found = {c for c in commands_of(skill) if needle in c}
    assert len(found) == 1, f"{skill.name}: {needle!r} found as {sorted(found)}"
    return found.pop()


class Project:
    """A throwaway project that runs a skill's commands as a person would."""

    def __init__(self, repo: GitRepo) -> None:
        """Seed main with the lore fixture and a copy of the scripts."""
        self.repo = repo
        repo.git("config", "user.name", "Flow Tester")
        repo.git("config", "user.email", "flow@example.invalid")
        for name in ("lore", "src"):
            shutil.copytree(BASE / name, repo.path / name)
        (repo.path / "spec" / "compiled").mkdir(parents=True)
        shutil.copyfile(BASE / "ledger.yml", repo.path / LEDGER)
        shutil.copyfile(BASE / "graph.yml", repo.path / GRAPH)
        shutil.copytree(
            SCRIPTS_DIR,
            repo.path / ".agents" / "scripts",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        repo.commit("seed")

    def run(self, text: str, **subs: str) -> subprocess.CompletedProcess:
        """Run a command of a skill with its placeholders filled in; none may be left."""
        text = text.replace(" --source <spec>", "") if "spec" not in subs else text
        for key, value in subs.items():
            text = text.replace(f"<{key}>", value)
        assert not re.search(r"<[A-Za-z_ ]+>", text), f"placeholder left in: {text}"
        argv = shlex.split(text)
        assert argv[0] == "python3"
        argv[0] = sys.executable
        return self.repo.run(argv, **PERSON)

    def ok(self, text: str, **subs: str) -> subprocess.CompletedProcess:
        """Run a command and assert that it exits 0."""
        proc = self.run(text, **subs)
        assert proc.returncode == 0, f"{text}\n{proc.stdout}{proc.stderr}"
        return proc

    def script(self, name: str, *args: str) -> subprocess.CompletedProcess:
        """Run a script with arguments the tests give (turning the mode on, show)."""
        return self.repo.run([sys.executable, f".agents/scripts/{name}", *args], **PERSON)

    def state(self) -> dict[str, str]:
        """Return the sha256 of the ledger, the lore graph and every file under lore/."""
        paths = [LEDGER, GRAPH] + sorted(
            p.relative_to(self.repo.path).as_posix()
            for p in (self.repo.path / "lore").rglob("*")
            if p.is_file()
        )
        return {p: hashlib.sha256((self.repo.path / p).read_bytes()).hexdigest() for p in paths}

    def change_files(self) -> list[str]:
        """Return the change files in the work tree, by path."""
        folder = self.repo.path / CHANGES
        found = [p for p in folder.rglob("*") if p.is_file()] if folder.exists() else []
        return sorted(p.relative_to(self.repo.path).as_posix() for p in found)

    def ops(self) -> list[tuple[str, str]]:
        """Return (tool, op) of every change file, in file order."""
        return [
            (d["tool"], d["op"])
            for d in (
                json.loads((self.repo.path / p).read_text(encoding="utf-8"))
                for p in self.change_files()
            )
        ]

    def do_slice(
        self, spec: dict, *, leave_out_last: bool = False, writes_files: bool = True
    ) -> list[str]:
        """Run one slice as the two skills say, commit it, and return the change files it wrote."""
        repo = self.repo
        before = set(self.change_files())
        repo.write(
            f"{spec['dir']}/SPEC.md",
            "---\n"
            f"id: {spec['sid']}\nstatus: active\nnode_id: {spec['node']}\n"
            f"parent: {spec['parent']}\n"
            f'hacf_touches: ["{spec["new"]}", "{spec["edited"]}", ".agents/ledger/changes/**"]\n'
            "---\n# demo\n",
        )
        repo.write(spec["new"], "# new\n")
        edited = (repo.path / spec["edited"]).read_text(encoding="utf-8")
        repo.write(spec["edited"], edited + "# changed by the slice\n")
        subs = {
            "spec": f"{spec['dir']}/SPEC.md",
            "SID": spec["sid"],
            "base": repo.git("rev-parse", "HEAD").strip(),
        }
        # execute: register the node, flag the diff
        self.ok(command(EXECUTE, "ensure-node --from-spec") + " --dimension Atomic", **subs)
        flagged = self.ok(command(EXECUTE, "--from-diff <base> --apply"), **subs)
        assert flagged.returncode == 0
        # audit Phase 3: the template, and the read-only second command
        template = json.loads(self.ok(command(AUDIT, "review-template --json")).stdout)
        second = json.loads(
            self.ok(command(AUDIT, "--from-diff <base> --json"), **{**subs, "base": "HEAD"}).stdout
        )
        listed = [node["id"] for node in template["nodes"]]
        assert set(second["blast_radius"]) <= set(listed), "a node of the radius was never flagged"
        assert spec["node"] in listed and spec["parent"] in listed
        patch = repo.scratch / f"patch-{spec['sid']}.json"
        body = {node: {} for node in listed}
        body[spec["node"]] = {"description": f"The demo feature {spec['node']}."}
        patch.write_text(json.dumps(body), encoding="utf-8")
        self.ok(command(AUDIT, "apply-review --patch"), SID=spec["sid"], patch_file=str(patch))
        assert json.loads(self.ok(command(AUDIT, "review-template --json")).stdout)["nodes"] == []
        # audit Phase 3.5: nobody decides; each selected node gets a lore_decision_needed record
        gate = self.ok(
            command(AUDIT, "hyper_gates.py lore-check"),
            SID=spec["sid"],
            radius_ids=",".join(second["blast_radius"]),
        )
        for row in json.loads(gate.stdout):
            self.ok(
                command(AUDIT, "--gate lore_decision_needed").replace("<ID>", row["id"]),
                SID=spec["sid"],
            )
        # the slice commit takes the new change files by name, and the check follows it
        new = [p for p in self.change_files() if p not in before]
        assert bool(new) == writes_files, f"change files written: {new}"
        kept = new[:-1] if leave_out_last else new
        repo.git("add", "--", spec["dir"], spec["new"], spec["edited"], *kept)
        repo.git("commit", "-q", "-m", f"slice {spec['sid']}")
        return new


def turned_on_project(repo: GitRepo) -> Project:
    """Seed main and turn change files on there, as a person does."""
    project = Project(repo)
    proc = project.script("hyper_ledger.py", "change-files", "on")
    assert proc.returncode == 0, proc.stdout + proc.stderr
    repo.commit("change files on")
    return project


def test_two_slices_on_a_branch_leave_no_trace_on_main(tmp_git_repo: GitRepo) -> None:
    """T1: with change files on, two reviewed slices write files, and main is unchanged."""
    repo = tmp_git_repo
    project = turned_on_project(repo)
    status = command(EXECUTE, "change-files status")
    check = command(AUDIT, "change-files check")
    start = project.state()
    shown = project.script("hyper_ledger.py", "show").stdout
    main_sha = repo.git("rev-parse", "HEAD").strip()
    repo.git("checkout", "-q", "-b", "feature/one")

    assert project.ok(status).stdout.splitlines()[0] == "change files: on"
    first = project.do_slice(SLICES[0])
    assert project.run(check).returncode == 0, "the check follows slice one's commit"
    assert project.state() == start, "slice one wrote the ledger or lore"
    second = project.do_slice(SLICES[1], leave_out_last=True)
    left_out = project.run(check)
    assert left_out.returncode == 1
    assert left_out.stdout.splitlines() == [f"{second[-1]}: untracked"]
    repo.git("add", "--", second[-1])
    repo.git("commit", "-q", "-m", "the file that was left out")
    assert project.ok(check).stdout == "change files: check ok\n"
    assert project.state() == start, "the slices wrote the ledger or lore"

    # each slice registered a node, flagged the diff and wrote its review as change files
    for names in (first, second):
        tools = {Path(p).name.split("-", 1)[1] for p in names}
        assert {"ensure-node.json", "mark.json", "apply-review.json"} <= tools
    assert ("hyper_ledger", "apply-review") in project.ops()
    assert repo.git("status", "--porcelain", "--untracked-files=all").strip() == ""

    # the branch is deleted without landing: main prints what it printed before
    repo.git("checkout", "-q", "main")
    repo.git("branch", "-D", "feature/one")
    assert repo.git("rev-parse", "HEAD").strip() == main_sha
    assert project.change_files() == []
    assert project.script("hyper_ledger.py", "show").stdout == shown
    assert project.state() == start


def test_the_same_slices_without_change_files_write_the_ledger(tmp_git_repo: GitRepo) -> None:
    """T1: in a project that did not turn the mode on, the two slices write the ledger as today."""
    repo = tmp_git_repo
    project = Project(repo)
    start = project.state()
    repo.git("checkout", "-q", "-b", "feature/one")
    assert project.ok(command(EXECUTE, "change-files status")).stdout == "change files: off\n"
    for spec in SLICES:
        project.do_slice(spec, writes_files=False)
        assert project.ok(command(AUDIT, "change-files check")).stdout == "change files: off\n"
    assert project.change_files() == []
    after = project.state()
    assert after[LEDGER] != start[LEDGER]
    assert after[GRAPH] != start[GRAPH], "the updater marks the lore stale directly, as today"
    shown = project.script("hyper_ledger.py", "show").stdout
    for spec in SLICES:
        assert re.search(rf"^\s*{spec['node']}\s+Atomic\s+clean\b", shown, re.M), shown


@pytest.mark.parametrize("skill", [EXECUTE, AUDIT], ids=["execute", "audit"])
def test_the_commands_come_from_the_text(skill: Path) -> None:
    """The commands this test takes from the skills exist: a missing one fails here, not later."""
    needles = {
        EXECUTE: ("ensure-node --from-spec", "--from-diff <base> --apply", "change-files status"),
        AUDIT: (
            "review-template --json",
            "--from-diff <base> --json",
            "apply-review --patch",
            "hyper_gates.py lore-check",
            "--gate lore_decision_needed",
            "change-files check",
        ),
    }[skill]
    for needle in needles:
        assert command(skill, needle)
