"""`hyper_librarian.py plan/packet/check/report` (v0619 slice 02).

Every repository and lore store here is written by the test under `tmp_path`. Nothing reads this
repository's lore. The golden under fixtures/ was recorded before the slice.
"""

from __future__ import annotations

import ast
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml
from conftest import FIXTURES_DIR, REPO_ROOT, SCRIPTS_DIR, GitRepo

sys.path.append(str(REPO_ROOT / "dev" / "tests" / "lore"))
sys.path.append(str(REPO_ROOT / "dev"))

import test_lore_verdicts_page as page_tests  # noqa: E402
from test_lore_review_apply import Host  # noqa: E402

SCRIPT = SCRIPTS_DIR / "hyper_librarian.py"
LORE = SCRIPTS_DIR / "hyper_lore.py"
GOLDEN = Path(__file__).resolve().parent / "fixtures" / "start.json"
GRAPH = "lore_hypergraph.yml"
DRAFT = "It keeps the two readers apart."
ROW = "qitem-20261219-abc123"

MODULE = """LIMIT_VALUE = 1


def alpha_function():
    return LIMIT_VALUE


def untouched_function():
    return 2
"""
SHELL = """#!/bin/sh
do_thing() {
    echo one
}
"""
GUIDE = """# Guide

## Release ordering rules

Old words.
"""


# ---------------------------------------------------------------------------
# A project with a lore store of its own
# ---------------------------------------------------------------------------


class Project:
    """A git project with source files, a ledger and a hand-written lore store."""

    def __init__(self, tmp_path: Path) -> None:
        """Initialise the repository with the source files and an empty graph."""
        (tmp_path / "scratch").mkdir()
        path = tmp_path / "project"
        path.mkdir()
        self.tmp = tmp_path
        self.repo = GitRepo(path, tmp_path / "scratch")
        self.top = path
        self.nodes: dict[str, dict] = {}
        self.repo.git("init", "-q", "-b", "main")
        for key, value in (
            ("commit.gpgsign", "false"),
            ("tag.gpgsign", "false"),
            ("core.hooksPath", str(tmp_path / "scratch" / "none")),
            ("user.name", "Lore Tester"),
            ("user.email", "lore@example.invalid"),
        ):
            self.repo.git("config", key, value)
        self.repo.write("src/mod.py", MODULE)
        self.repo.write("src/run.sh", SHELL)
        self.repo.write("src/comp.py", "def beta_function():\n    return 1\n")
        self.repo.write("docs/guide.md", GUIDE)
        ledger = {"nodes": [{"id": "beta_engine", "files": ["src/comp.py"]}]}
        self.repo.write("spec/compiled/architecture.yml", yaml.safe_dump(ledger))

    def node(
        self,
        node_id: str,
        status: str = "PROPOSED",
        body: str = "Nothing named here.\n",
        files: tuple = (),
        **more: object,
    ) -> None:
        """Add or replace one node and its body, then write the graph."""
        folder = "lore/STORIES" if node_id.startswith("STORY") else "lore/ADRs"
        rel = f"{folder}/{node_id}.md"
        self.repo.write(rel, body)
        self.nodes[node_id] = {
            "id": node_id,
            "type": "decision",
            "title": f"Zq title {node_id}",
            "status": status,
            "origin": "agent",
            "context": None,
            "pointer": {"path": rel},
            "anchors": {"components": [], "files": list(files), "symbols": []},
            "relates_to": [],
            "supersedes": [],
            "stale": False,
        }
        self.nodes[node_id].update(more)
        self.save()

    def save(self) -> None:
        """Write the graph."""
        data = {"schema": "hacf.lore/v1", "id_counters": {}, "nodes": list(self.nodes.values())}
        self.repo.write(GRAPH, yaml.safe_dump(data, sort_keys=False))

    def release(self, tag: str) -> None:
        """Commit everything and tag it."""
        self.repo.commit(f"release {tag}", ".")
        self.repo.git("tag", tag)

    def run(self, *args: str, **env: str) -> subprocess.CompletedProcess:
        """Run the script in the project."""
        return self.repo.run([sys.executable, "-B", str(SCRIPT), *args], **env)

    def plan(self, tag: str, *args: str, code: int = 0) -> dict:
        """Run `plan` and return the plan it wrote."""
        done = self.run("plan", "--tag", tag, *args)
        assert done.returncode == code, done.stdout + done.stderr
        return json.loads((self.top / f".agents/state/librarian/{tag}/plan.json").read_text())

    def shas(self, *ids: str) -> dict[str, str]:
        """The shas `packet` gives for these nodes."""
        done = self.run("packet", *ids)
        assert done.returncode == 0, done.stderr
        return {n["id"]: n["sha"] for n in json.loads(done.stdout)["nodes"]}

    def verdicts(self, ids: list[str], **values: dict) -> dict:
        """A verdict for each id: wait or keep unless `values` says otherwise."""
        made = {}
        for node_id, sha in (self.shas(*ids) if ids else {}).items():
            status = self.nodes[node_id]["status"]
            default = {"value": "keep"} if status == "CANON" else wait()
            made[node_id] = {**values.get(node_id.replace("-", "_"), default), "sha": sha}
        return made

    def batch(self, name: str, verdicts: dict) -> str:
        """Write one batch file."""
        path = self.tmp / name
        path.write_text(json.dumps({"verdicts": verdicts}), encoding="utf-8")
        return str(path)

    def do_pass(self, tag: str, *args: str, **values: dict) -> dict:
        """Plan, judge every read node and report; return the report's JSON."""
        plan = self.plan(tag, *args)
        batch = self.batch(f"batch-{tag}.json", self.verdicts(list(plan["read"]), **values))
        done = self.run("report", "--tag", tag, batch)
        assert done.returncode == 0, done.stdout + done.stderr
        return self.report(tag)

    def report(self, name: str) -> dict:
        """A report's JSON."""
        return json.loads((self.top / f"lore/librarian/{name}.json").read_text(encoding="utf-8"))


def wait(missing: str = "a second field report") -> dict:
    """A wait verdict."""
    return {"value": "wait", "missing": missing}


def approve(draft: str = DRAFT) -> dict:
    """An approve verdict."""
    return {"value": "approve", "draft": draft}


def obsolete(**more: object) -> dict:
    """An obsolete verdict."""
    return {"value": "obsolete", "reason": "A newer rule covers it.", **more}


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Project:
    """Return an empty project, without outer git or engine variables."""
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "HACF_AUTONOMOUS"):
        monkeypatch.delenv(key, raising=False)
    return Project(tmp_path)


def one_node(project: Project, tag: str = "v1") -> Project:
    """A project with one PROPOSED node, released."""
    project.node("ADR-0001")
    project.release(tag)
    return project


# ---------------------------------------------------------------------------
# T1: nothing that exists changes
# ---------------------------------------------------------------------------


def base_project(tmp_path: Path) -> GitRepo:
    """The shared lore fixture as a committed project."""
    (tmp_path / "scratch-base").mkdir()
    path = tmp_path / "base"
    shutil.copytree(FIXTURES_DIR / "lore" / "base", path)
    (path / "spec" / "compiled").mkdir(parents=True)
    shutil.copyfile(path / "ledger.yml", path / "spec/compiled/architecture.yml")
    shutil.copyfile(path / "graph.yml", path / GRAPH)
    repo = GitRepo(path, tmp_path / "scratch-base")
    repo.git("init", "-q", "-b", "main")
    for key, value in (
        ("commit.gpgsign", "false"),
        ("user.name", "Lore Tester"),
        ("user.email", "lore@example.invalid"),
    ):
        repo.git("config", key, value)
    repo.commit("fixture lore", ".")
    return repo


def lore_output(repo: GitRepo, *args: str) -> dict:
    """What one `hyper_lore.py` command shows, paths and shas masked."""
    done = repo.run([sys.executable, "-B", str(LORE), *args])

    def plain(text: str) -> str:
        """Plain."""
        return re.sub(r"[0-9a-f]{40,64}", "<SHA>", text.replace(str(repo.path), "<TOP>"))

    return {"exit": done.returncode, "stdout": plain(done.stdout), "stderr": plain(done.stderr)}


def test_t1_validate_and_list_are_as_at_start(tmp_path: Path) -> None:
    """T1: validate and list are as at start."""
    repo = base_project(tmp_path)
    got = {
        "validate": lore_output(repo, "validate"),
        "list": lore_output(repo, "list", "--json"),
    }
    assert got == json.loads(GOLDEN.read_text(encoding="utf-8"))


def test_t1_the_remote_page_is_as_at_start(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """T1: the remote page is as at start."""
    for key in ("GIT_DIR", "GIT_WORK_TREE", "HACF_OUTBOX", "HACF_AUTONOMOUS"):
        monkeypatch.delenv(key, raising=False)
    made = Host(tmp_path)
    made.env["HOME"] = str(tmp_path / "home")
    want = json.loads((page_tests.GOLDENS / "start-plain.json").read_text(encoding="utf-8"))
    assert page_tests.capture(made, "plain") == want


# ---------------------------------------------------------------------------
# T2: selection
# ---------------------------------------------------------------------------


def selection_store(project: Project) -> Project:
    """v1 reported in full, then changes of every kind released as v2."""
    project.node("ADR-0001", body="Calls `alpha_function` once.\n", files=("src/mod.py",))
    project.node("ADR-0002", body="Names nothing that moved.\n", files=("src/mod.py",))
    project.node("ADR-0003", body="Never over `LIMIT_VALUE`.\n", files=("src/*.py",))
    project.node("ADR-0004", body="The do_thing step.\n", files=("src/run.sh",))
    project.node("ADR-0005", body="See Release ordering rules.\n", files=("docs/guide.md",))
    project.node(
        "ADR-0006",
        body="Through beta_function.\n",
        anchors={"components": ["beta_engine"], "files": [], "symbols": []},
    )
    project.node("ADR-0008")
    project.node("ADR-0009")
    project.node("ADR-0010")
    project.node("ADR-0011")
    project.node("ADR-0012", "REJECTED")
    project.node("ADR-0013", "SUPERSEDED")
    project.node("ADR-0014", "CANON")
    project.node("ADR-0015")
    for number in range(30, 55):
        project.node(f"ADR-00{number}")
    project.release("v1")
    project.do_pass("v1")
    return project


def change_everything(project: Project) -> None:
    """Release v2 with a change of every kind."""
    project.repo.write("src/mod.py", MODULE.replace("return LIMIT_VALUE", "return LIMIT_VALUE + 1"))
    project.repo.write("src/run.sh", SHELL.replace("echo one", "echo two"))
    project.repo.write("src/comp.py", "def beta_function():\n    return 2\n")
    project.repo.write("docs/guide.md", GUIDE.replace("Old words.", "New words."))
    project.repo.write("lore/ADRs/ADR-0008.md", "Rewritten.\n")
    project.nodes["ADR-0009"]["status"] = "CANON"
    project.nodes["ADR-0010"]["stale"] = True
    project.node("ADR-0016", relates_to=["ADR-0015"], supersedes=["ADR-0011"])
    project.release("v2")


def test_t2_the_first_pass_reads_everything_live(project: Project) -> None:
    """T2: the first pass reads everything live."""
    project.node("ADR-0001")
    project.node("ADR-0002", "CANON")
    project.node("ADR-0003", "REJECTED")
    project.node("ADR-0004", "SUPERSEDED")
    project.release("v1")
    plan = project.plan("v1")
    assert (plan["mode"], plan["base"]) == ("full", None)
    assert plan["read"] == {"ADR-0001": ["full"], "ADR-0002": ["full"]}


def test_t2_symbols_selects_what_the_release_changed(project: Project) -> None:
    """T2: symbols selects what the release changed."""
    selection_store(project)
    change_everything(project)
    plan = project.plan("v2")
    read = plan["read"]
    assert (plan["mode"], plan["base"], plan["selector"]) == ("incremental", "v1", "symbols")
    assert plan["selector_source"] == "default"
    assert "symbol src/mod.py:alpha_function" in read["ADR-0001"]
    assert read["ADR-0003"] == ["ident src/mod.py:LIMIT_VALUE"]
    assert read["ADR-0004"] == ["symbol src/run.sh:do_thing"]
    assert read["ADR-0005"] == ["symbol docs/guide.md:Release ordering rules"]
    assert read["ADR-0006"] == ["symbol src/comp.py:beta_function"]
    assert read["ADR-0008"] == ["sha changed"]
    assert read["ADR-0009"] == ["status changed"]
    assert read["ADR-0010"] == ["stale changed"]
    assert read["ADR-0011"] == ["named in supersedes/relates_to of ADR-0016"]
    assert read["ADR-0015"] == ["named in supersedes/relates_to of ADR-0016"]
    assert read["ADR-0016"] == ["new"]
    assert not {"ADR-0012", "ADR-0013"} & (set(read) | set(plan["carried"]))
    rotation = [i for i, why in read.items() if why == ["rotation"]]
    assert len(rotation) == 20
    assert rotation[:2] == ["ADR-0002", "ADR-0014"]
    assert plan["carried"] and all(e["carried_from"] == "v1" for e in plan["carried"].values())


def test_t2_a_file_without_a_named_change_is_carried_under_symbols_and_read_under_files(
    project: Project,
) -> None:
    """T2: a file without a named change is carried under symbols and read under files."""
    project.node("ADR-0001", body="Names nothing that moved.\n", files=("src/mod.py",))
    for number in range(10, 31):
        project.node(f"ADR-00{number}")
    project.release("v1")
    report = project.do_pass("v1")
    report["report"]["state"]["ADR-0001"]["read_seq"] = 99  # the rotation takes the others first
    (project.top / "lore/librarian/v1.json").write_text(json.dumps(report))
    project.repo.write("src/mod.py", MODULE.replace("return 2", "return 3"))
    project.release("v2")
    assert "ADR-0001" in project.plan("v2")["carried"]
    by_flag = project.plan("v2", "--selector", "files")
    assert by_flag["read"]["ADR-0001"] == ["file src/mod.py"]
    assert (by_flag["selector"], by_flag["selector_source"]) == ("files", "--selector")
    project.repo.write(".agents/local/hacf.yml", "librarian:\n  selector: files\n")
    by_setting = project.plan("v2")
    assert by_setting["read"]["ADR-0001"] == ["file src/mod.py"]
    assert by_setting["selector_source"] == ".agents/local/hacf.yml"


def test_t2_rotation_takes_the_longest_unread_first_and_full_overrides(project: Project) -> None:
    """T2: rotation takes the longest unread first and full overrides."""
    for number in range(10, 35):
        project.node(f"ADR-00{number}")
    project.release("v1")
    report = project.do_pass("v1")
    for number in range(10, 35):
        state = report["report"]["state"][f"ADR-00{number}"]
        state["read_seq"] = 0 if number >= 30 else 1
    (project.top / "lore/librarian/v1.json").write_text(json.dumps(report))
    project.release("v2")
    read = list(project.plan("v2")["read"])
    assert read == [f"ADR-00{n}" for n in [*range(10, 25), *range(30, 35)]]
    full = project.plan("v2", "--full")
    assert full["mode"] == "full" and len(full["read"]) == 25


def test_t2_the_next_rotation_takes_what_the_last_one_left(project: Project) -> None:
    """T2: two incremental reports in a row; the second reads the unread nodes first."""
    for number in range(10, 35):
        project.node(f"ADR-00{number}")
    project.release("v1")
    project.do_pass("v1")
    project.release("v2")
    left = set(project.do_pass("v2")["verdicts"]) - set(project.report("v2")["report"]["read"])
    assert len(left) == 5
    project.release("v3")
    assert left <= set(project.plan("v3")["read"])


def test_t2_the_newest_report_wins_and_place_reports_are_ignored(project: Project) -> None:
    """T2: the newest report wins and place reports are ignored."""
    one_node(project)
    first = project.do_pass("v1")
    project.release("v2")
    project.do_pass("v2")
    place = {**first, "mode": "place", "tag": "v1", "report": {**first["report"], "seq": 9}}
    project.repo.write("lore/librarian/v2-place-1.json", json.dumps(place))
    project.release("v3")
    plan = project.plan("v3")
    assert (plan["base"], plan["seq"]) == ("v2", 3)


def test_t2_vanished_and_dead_ids_are_listed_and_a_misfit_verdict_is_read(
    project: Project,
) -> None:
    """T2: vanished and dead ids are listed and a misfit verdict is read."""
    for number in range(1, 5):
        project.node(f"ADR-000{number}")
    for number in range(10, 31):
        project.node(f"ADR-00{number}")
    project.release("v1")
    report = project.do_pass("v1", ADR_0003=obsolete(successor="ADR-0001"))
    report["report"]["state"]["ADR-0003"]["read_seq"] = 99
    report["report"]["state"]["ADR-0004"]["read_seq"] = 99
    report["verdicts"]["ADR-0004"] = {"value": "keep", "sha": "x"}
    (project.top / "lore/librarian/v1.json").write_text(json.dumps(report))
    del project.nodes["ADR-0001"]
    project.nodes["ADR-0002"]["status"] = "SUPERSEDED"
    project.save()
    project.release("v2")
    plan = project.plan("v2")
    assert plan["dropped"] == [
        {"id": "ADR-0001", "reason": "not in the graph (removed or renumbered)"},
        {"id": "ADR-0002", "reason": "status SUPERSEDED"},
    ]
    assert plan["read"]["ADR-0003"] == ["no verdict to carry"]  # its successor is gone
    assert plan["read"]["ADR-0004"] == ["no verdict to carry"]  # keep on a PROPOSED node


# ---------------------------------------------------------------------------
# T3, T4: budget and --again
# ---------------------------------------------------------------------------


def test_t3_over_budget_stops_and_drops_nothing(project: Project) -> None:
    """T3: over budget stops and drops nothing."""
    project.node("ADR-0001", body="x" * 2_000_000)
    project.node("ADR-0002")
    project.release("v1")
    done = project.run("plan", "--tag", "v1")
    assert done.returncode == 1
    plan = json.loads((project.top / ".agents/state/librarian/v1/plan.json").read_text())
    cost = 2 * 2480 + 500_000 + 5  # 20 characters of default body
    assert (plan["estimate"], plan["budget"], plan["over_budget"]) == (cost, 450_000, True)
    line = f"over budget: {cost} > 450000; the lead asks the person (no node is dropped)"
    assert line in done.stdout
    assert list(plan["read"]) == ["ADR-0001", "ADR-0002"]
    batch = project.batch("b.json", project.verdicts(list(plan["read"])))
    refused = project.run("report", "--tag", "v1", batch)
    assert refused.returncode == 1 and "over budget" in refused.stderr
    assert not (project.top / "lore/librarian").exists()


def test_t3_the_estimate_rounds_a_body_up(project: Project) -> None:
    """T3: a body of five characters counts as two tokens."""
    project.node("ADR-0001", body="abcd\n")
    project.release("v1")
    assert project.plan("v1")["estimate"] == 2480 + 2


def test_t3_an_incremental_pass_has_the_smaller_budget(project: Project) -> None:
    """T3: an incremental pass has the smaller budget."""
    one_node(project)
    project.do_pass("v1")
    project.release("v2")
    assert project.plan("v2")["budget"] == 150_000


@pytest.mark.parametrize(
    "args",
    [
        ("--budget", "600000"),
        ("--row", ROW),
        ("--budget", "0", "--row", ROW),
        ("--budget", "600000", "--row", "not-a-row"),
    ],
)
def test_t3_a_budget_needs_the_persons_row(project: Project, args: tuple) -> None:
    """T3: a budget needs the persons row."""
    done = one_node(project).run("plan", "--tag", "v1", *args)
    assert done.returncode == 2, done.stderr


def test_t3_an_approved_budget_is_recorded(project: Project) -> None:
    """T3: an approved budget is recorded."""
    plan = one_node(project).plan("v1", "--budget", "600000", "--row", ROW)
    assert (plan["budget"], plan["budget_row"]) == (600_000, ROW)
    assert project.do_pass("v1", "--budget", "600000", "--row", ROW)["report"]["budget_row"] == ROW


def test_t4_a_second_pass_needs_the_persons_row(project: Project) -> None:
    """T4: a second pass needs the persons row."""
    one_node(project).do_pass("v1")
    before = (project.top / "lore/librarian/v1.json").read_bytes()
    refused = project.run("plan", "--tag", "v1")
    assert refused.returncode == 1 and "--again" in refused.stderr
    assert project.run("plan", "--tag", "v1", "--again", "not-a-row").returncode == 2
    plan = project.plan("v1", "--again", ROW)
    assert plan["again_row"] == ROW
    batch = project.batch("again.json", project.verdicts(list(plan["read"])))
    done = project.run("report", "--tag", "v1", batch)
    assert done.returncode == 0, done.stdout + done.stderr
    assert project.report("v1-again-1")["report"]["again_row"] == ROW
    assert (project.top / "lore/librarian/v1.json").read_bytes() == before
    plan = project.plan("v1", "--again", ROW)
    batch = project.batch("again2.json", project.verdicts(list(plan["read"])))
    assert project.run("report", "--tag", "v1", batch).returncode == 0
    assert (project.top / "lore/librarian/v1-again-2.md").is_file()


# ---------------------------------------------------------------------------
# T5: check
# ---------------------------------------------------------------------------


def check_store(project: Project) -> dict:
    """Check store."""
    project.node("ADR-0001")
    project.node("ADR-0002", "CANON")
    project.release("v1")
    return project.verdicts(["ADR-0001", "ADR-0002"])


def check_doc(project: Project, verdicts: dict, *args: str) -> subprocess.CompletedProcess:
    """Check doc."""
    path = project.tmp / "verdicts.json"
    doc = {
        "schema": "hacf.lore-verdicts/v1",
        "tag": "v1",
        "mode": "full",
        "selector": "symbols",
        "graph_sha256": "ab" * 32,
        "verdicts": verdicts,
    }
    path.write_text(json.dumps(doc), encoding="utf-8")
    return project.run("check", str(path), *args)


def test_t5_a_whole_file_passes(project: Project) -> None:
    """T5: a whole file passes."""
    done = check_doc(project, check_store(project))
    assert (done.returncode, done.stdout) == (0, "check: ok\n"), done.stderr


@pytest.mark.parametrize(
    ("change", "says"),
    [
        (lambda v: v.pop("ADR-0001"), "ADR-0001: a PROPOSED node has no verdict"),
        (lambda v: v.pop("ADR-0002"), "ADR-0002: a CANON node has no verdict"),
        (
            lambda v: v["ADR-0001"].update(value="replace"),
            "ADR-0001: that value is not valid for a PROPOSED node",
        ),
        (
            lambda v: v["ADR-0002"].update(value="approve", draft=DRAFT),
            "ADR-0002: that value is not valid for a CANON node",
        ),
        (
            lambda v: v.update(
                {"ADR-0001": {**approve("Zq title ADR-0001"), "sha": v["ADR-0001"]["sha"]}}
            ),
            "the draft equals the node's title",
        ),
        (
            lambda v: v["ADR-0001"].update(sha="stale"),
            "ADR-0001: the verdict's sha is not the node's current one",
        ),
        (
            lambda v: v["ADR-0002"].update(sha="stale"),
            "ADR-0002: the verdict's sha is not the node's current one",
        ),
        (
            lambda v: v["ADR-0001"].update(value="keep", carried_from="v0"),
            "ADR-0001: that value is not valid for a PROPOSED node",
        ),
    ],
)
def test_t5_a_broken_file_is_refused(project: Project, change, says: str) -> None:
    """T5: a broken file is refused."""
    verdicts = check_store(project)
    change(verdicts)
    done = check_doc(project, verdicts)
    assert done.returncode == 1 and says in done.stdout, done.stdout + done.stderr


def test_t5_a_duplicate_id_is_refused(project: Project) -> None:
    """T5: a duplicate id is refused."""
    check_store(project)
    path = project.tmp / "twice.json"
    path.write_text('{"verdicts": {"ADR-0001": {}, "ADR-0001": {}}}', encoding="utf-8")
    done = project.run("check", str(path))
    assert done.returncode == 1 and "names 'ADR-0001' twice" in done.stderr


def test_t5_the_sets_must_be_the_plans(project: Project) -> None:
    """T5: the sets must be the plans."""
    verdicts = check_store(project)
    project.plan("v1")
    plan = str(project.top / ".agents/state/librarian/v1/plan.json")
    assert check_doc(project, verdicts, "--plan", plan).returncode == 0
    verdicts["ADR-0001"]["carried_from"] = "v0"
    done = check_doc(project, verdicts, "--plan", plan)
    assert done.returncode == 1
    assert "the read set differs from the plan's: ADR-0001" in done.stdout
    assert "the carried set differs from the plan's: ADR-0001" in done.stdout
    other = project.tmp / "other.json"
    other.write_text("{}", encoding="utf-8")
    assert check_doc(project, verdicts, "--plan", str(other)).returncode == 2


# ---------------------------------------------------------------------------
# T6, T7: it only reads lore, and it sees a change
# ---------------------------------------------------------------------------


def test_t6_every_subcommand_runs_on_a_read_only_store(project: Project) -> None:
    """T6: every subcommand runs on a read only store."""
    project.node("ADR-0001")
    project.node("ADR-0002", "CANON")
    project.release("v1")
    (project.top / "lore/librarian").mkdir()
    locked = [project.top / GRAPH, *(project.top / "lore").rglob("*"), project.top / "lore"]
    locked = [p for p in locked if p.name != "librarian"]
    before = {p: p.read_bytes() for p in locked if p.is_file()}
    modes = {p: p.stat().st_mode for p in locked}
    try:
        for path in locked:
            path.chmod(0o555 if path.is_dir() else 0o444)
        report = project.do_pass("v1")
        done = project.run("check", str(project.top / "lore/librarian/v1.json"))
        assert done.returncode == 0, done.stdout
    finally:
        for path, mode in modes.items():
            path.chmod(mode)
    assert report["verdicts"]
    assert {p: p.read_bytes() for p in before} == before


def test_t6_every_subcommand_writes_no_lore_on_a_writable_store(project: Project) -> None:
    """T6: every subcommand writes no lore on a writable store.

    The read-only run cannot see a write whose error the script ignores, and this one can: the
    store is left writable, and the graph and every file under `lore/` (but `lore/librarian/`),
    new ones included, are compared with what they were before.
    """
    project.node("ADR-0001")
    project.node("ADR-0002", "CANON")
    project.release("v1")
    (project.top / "lore/librarian").mkdir()
    own = project.top / "lore/librarian"

    def lore_bytes() -> dict[Path, bytes]:
        paths = [project.top / GRAPH, *(project.top / "lore").rglob("*")]
        return {p: p.read_bytes() for p in paths if p.is_file() and own not in p.parents}

    before = lore_bytes()
    report = project.do_pass("v1")
    done = project.run("check", str(project.top / "lore/librarian/v1.json"))
    assert done.returncode == 0, done.stdout
    assert report["verdicts"]
    assert lore_bytes() == before


def test_t6_the_script_imports_only_readers_and_runs_only_git() -> None:
    """T6: the script imports only readers and runs only git."""
    tree = ast.parse(SCRIPT.read_text(encoding="utf-8"))
    froms = (n for n in ast.walk(tree) if isinstance(n, ast.ImportFrom))
    taken = [n for n in froms if n.module == "hyper_lore"]
    names = {alias.name for node in taken for alias in node.names}
    allowed = {"load_verdicts", "page_shas", "node_map", "read_graph"}
    assert {n for n in names if not n.isupper()} == allowed
    plain = [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
    assert "hyper_lore" not in plain
    calls = [
        n
        for n in ast.walk(tree)
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Attribute)
        and isinstance(n.func.value, ast.Name)
        and n.func.value.id in ("subprocess", "os")
        and n.func.attr in ("run", "Popen", "system", "call", "check_call", "check_output", "popen")
    ]
    assert len(calls) == 1
    assert calls[0].args[0].elts[0].value == "git"


@pytest.mark.parametrize(
    "rel",
    ["lore/proposed/new.md", "lore/ADRs/ADR-0001.md", GRAPH, "lore/CANON.md"],
)
def test_t7_a_lore_change_after_plan_refuses_the_report(project: Project, rel: str) -> None:
    """T7: a lore change after plan refuses the report."""
    one_node(project)
    plan = project.plan("v1")
    batch = project.batch("b.json", project.verdicts(list(plan["read"])))
    path = project.top / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write("# more\n")
    done = project.run("report", "--tag", "v1", batch)
    assert done.returncode == 1 and f"  {rel}" in done.stderr, done.stderr
    assert not (project.top / "lore/librarian").exists()


def test_t7_a_removed_file_and_a_retargeted_link_are_changes(project: Project) -> None:
    """T7: a removed file and a retargeted link are changes."""
    project.repo.write("lore/notes.md", "n\n")
    one_node(project)
    (project.top / "lore/link.md").symlink_to("notes.md")
    plan = project.plan("v1")
    batch = project.batch("b.json", project.verdicts(list(plan["read"])))
    (project.top / "lore/link.md").unlink()
    (project.top / "lore/link.md").symlink_to("ADRs/ADR-0001.md")
    (project.top / "lore/notes.md").unlink()
    done = project.run("report", "--tag", "v1", batch)
    assert done.returncode == 1
    assert "  lore/link.md" in done.stderr and "  lore/notes.md" in done.stderr


# ---------------------------------------------------------------------------
# T8: merge, override, never overwrite
# ---------------------------------------------------------------------------


def merge_store(project: Project) -> Project:
    """Merge store."""
    project.node("ADR-0001")
    project.node("ADR-0002", supersedes=["ADR-0003"])
    project.node("ADR-0003")
    project.node("ADR-0004", "CANON")
    project.release("v1")
    project.plan("v1")
    return project


def two_batches(project: Project, **values: dict) -> list[str]:
    """Two batches."""
    values.setdefault("ADR_0001", approve())
    first = project.batch("batch-01.json", project.verdicts(["ADR-0001", "ADR-0002"], **values))
    second = project.batch("batch-02.json", project.verdicts(["ADR-0003", "ADR-0004"], **values))
    return [first, second]


def test_t8_batches_merge_into_one_report(project: Project) -> None:
    """T8: batches merge into one report."""
    merge_store(project)
    batches = two_batches(project)
    done = project.run("report", "--tag", "v1", *batches)
    assert done.returncode == 0, done.stdout + done.stderr
    doc = project.report("v1")
    assert list(doc["verdicts"]) == ["ADR-0001", "ADR-0002", "ADR-0003", "ADR-0004"]
    report = doc["report"]
    assert [b["name"] for b in report["batches"]] == ["batch-01.json", "batch-02.json"]
    for row, path in zip(report["batches"], batches, strict=True):
        digest = subprocess.run(["sha256sum", path], capture_output=True, text=True, check=True)
        assert row["sha256"] == digest.stdout.split()[0]
    assert report["counts"] == {"approve": 1, "keep": 1, "wait": 2}
    assert report["subagents_told_not_to_read"] == "lore/librarian/"
    text = (project.top / "lore/librarian/v1.md").read_text(encoding="utf-8")
    assert "- approve: 1" in text
    assert "1. ADR-0002 (Zq title ADR-0002): missing: a second field report" in text
    assert "2. ADR-0003" in text
    command = "hyper_lore.py review-page --remote --verdicts lore/librarian/v1.json"
    assert command in text and command in done.stdout
    assert "touches only `lore/librarian/`" in text


def test_t8_batches_and_carried_verdicts_merge_into_one_report(project: Project) -> None:
    """T8: two batch files and the carried verdicts make one report."""
    for number in range(10, 35):
        project.node(f"ADR-00{number}")
    project.release("v1")
    project.do_pass("v1")
    project.release("v2")
    plan = project.plan("v2")
    read, carried = list(plan["read"]), sorted(plan["carried"])
    assert read and carried
    batches = [
        project.batch("batch-01.json", project.verdicts(read[:10])),
        project.batch("batch-02.json", project.verdicts(read[10:])),
    ]
    done = project.run("report", "--tag", "v2", *batches)
    assert done.returncode == 0, done.stdout + done.stderr
    doc = project.report("v2")
    assert sorted(doc["verdicts"]) == sorted(read + carried)
    assert {i: doc["verdicts"][i]["carried_from"] for i in carried} == dict.fromkeys(carried, "v1")
    assert not any("carried_from" in doc["verdicts"][i] for i in read)
    assert [b["name"] for b in doc["report"]["batches"]] == ["batch-01.json", "batch-02.json"]


def test_t8_a_stored_draft_not_recommended_is_listed(project: Project) -> None:
    """T8: a stored draft not recommended is listed."""
    merge_store(project)
    remote = {"drafts": {"ADR-0002": {"text": DRAFT}, "ADR-0001": {"text": DRAFT}}}
    project.repo.write(".agents/state/lore/remote/b1.manifest.json", json.dumps(remote))
    project.repo.write(".agents/state/lore/remote/b1.json", "not json")
    pending = {"node_id": "ADR-0003", "draft": DRAFT}
    project.repo.write(".agents/state/lore/pending/ADR-0003.json", json.dumps(pending))
    assert project.run("report", "--tag", "v1", *two_batches(project)).returncode == 0
    text = (project.top / "lore/librarian/v1.md").read_text(encoding="utf-8")
    listed = text.split("## A stored draft")[1].split("## Issues")[0]
    assert "- ADR-0002: wait (draft in .agents/state/lore/remote/b1.manifest.json)" in listed
    assert "- ADR-0003: wait (draft in .agents/state/lore/pending/ADR-0003.json)" in listed
    assert "ADR-0001" not in listed


def test_t8_an_override_is_recorded(project: Project) -> None:
    """T8: each override is recorded with its own reason."""
    merge_store(project)
    batches = two_batches(project, ADR_0002=approve(), ADR_0003=obsolete(successor="ADR-0002"))
    first, second = "The person asked to wait.", "A field report is still open."
    done = project.run(
        "report", "--tag", "v1", *batches,
        "--override", "ADR-0002=wait", "--override-reason", first,
        "--override", "ADR-0003=wait", "--override-reason", second,
    )  # fmt: skip
    assert done.returncode == 0, done.stdout + done.stderr
    doc = project.report("v1")
    assert doc["verdicts"]["ADR-0002"]["value"] == "wait"
    assert doc["verdicts"]["ADR-0002"]["missing"] == first
    assert doc["verdicts"]["ADR-0003"]["missing"] == second
    assert "draft" not in doc["verdicts"]["ADR-0002"]
    assert "reason" not in doc["verdicts"]["ADR-0003"]
    assert doc["report"]["overrides"] == [
        {"id": "ADR-0002", "from": "approve", "to": "wait", "reason": first},
        {"id": "ADR-0003", "from": "obsolete", "to": "wait", "reason": second},
    ]


def test_t8_an_override_to_obsolete_names_the_approved_successor(project: Project) -> None:
    """T8: an override to obsolete names the approved successor."""
    merge_store(project)
    batches = two_batches(project, ADR_0002=approve())
    done = project.run(
        "report", "--tag", "v1", *batches,
        "--override", "ADR-0003=obsolete", "--override-reason", "Replaced by the newer one.",
    )  # fmt: skip
    assert done.returncode == 0, done.stdout + done.stderr
    entry = project.report("v1")["verdicts"]["ADR-0003"]
    assert (entry["successor"], entry["reason"]) == ("ADR-0002", "Replaced by the newer one.")


def test_t8_a_pair_the_page_cannot_offer_is_refused(project: Project) -> None:
    """T8: a pair the page cannot offer is refused."""
    merge_store(project)
    done = project.run("report", "--tag", "v1", *two_batches(project, ADR_0002=approve()))
    assert done.returncode == 1 and "ADR-0002 supersedes ADR-0003" in done.stdout
    assert not (project.top / "lore/librarian").exists()


@pytest.mark.parametrize(
    ("args", "code", "says"),
    [
        (("--override", "ADR-0002=approve", "--override-reason", "r"), 1, "has no draft"),
        (("--override", "ADR-0099=wait", "--override-reason", "r"), 1, "no verdict for ADR-0099"),
        (("--override", "ADR-0002=wait"), 2, "go together"),
        (("--override-reason", "r"), 2, "go together"),
        (
            (
                "--override",
                "ADR-0002=wait",
                "--override",
                "ADR-0003=wait",
                "--override-reason",
                "r",
            ),
            2,
            "one reason for each",
        ),
        (
            ("--override", "ADR-0002=wait", "--override-reason", "r", "--override-reason", "s"),
            2,
            "one reason for each",
        ),
        (("--override", "ADR-0002=wait", "--override-reason", ""), 2, "one line"),
        (("--override", "ADR-0002=wait", "--override-reason", "a\nb"), 2, "one line"),
        (("--override", "ADR-0002=wait", "--override-reason", "a" * 201), 2, "one line"),
    ],
)
def test_t8_a_bad_override_is_refused(project: Project, args, code: int, says: str) -> None:
    """T8: a bad override is refused."""
    merge_store(project)
    done = project.run("report", "--tag", "v1", *two_batches(project), *args)
    assert done.returncode == code and says in done.stdout + done.stderr, done.stderr
    assert not (project.top / "lore/librarian").exists()


@pytest.mark.parametrize(
    ("text", "says"),
    [
        ('{"verdicts": {"ADR-0009": {}}}', "not in the plan's read set"),
        ('{"verdicts": {"ADR-0001": {"carried_from": "v0"}}}', "only the plan carries"),
        ('{"verdicts": []}', "is not {"),
        ('{"verdicts": {}, "note": 1}', "is not {"),
        ('{"verdicts": {"ADR-0001": {}, "ADR-0001": {}}}', "twice"),
        ("not json", "not a readable"),
    ],
)
def test_t8_a_bad_batch_is_refused(project: Project, text: str, says: str) -> None:
    """T8: a bad batch is refused."""
    merge_store(project)
    path = project.tmp / "bad.json"
    path.write_text(text, encoding="utf-8")
    done = project.run("report", "--tag", "v1", str(path))
    assert done.returncode == 1 and says in done.stderr, done.stderr


def test_t8_an_id_in_two_batches_is_refused(project: Project) -> None:
    """T8: an id in two batches is refused."""
    merge_store(project)
    first, second = two_batches(project)
    done = project.run("report", "--tag", "v1", first, second, first)
    assert done.returncode == 1 and "is in two batch files" in done.stderr


def test_t8_a_missing_judgment_is_refused(project: Project) -> None:
    """T8: a missing judgment is refused."""
    merge_store(project)
    done = project.run("report", "--tag", "v1", two_batches(project)[0])
    assert done.returncode == 1 and "ADR-0003: a PROPOSED node has no verdict" in done.stdout


@pytest.mark.parametrize("name", ["v1.json", "v1.md"])
def test_t8_a_report_file_is_never_replaced(project: Project, name: str) -> None:
    """T8: a report file is never replaced."""
    merge_store(project)
    project.repo.write(f"lore/librarian/{name}", "mine\n")
    done = project.run("report", "--tag", "v1", *two_batches(project))
    assert done.returncode == 1 and "never replaced" in done.stderr
    assert (project.top / f"lore/librarian/{name}").read_text() == "mine\n"
    assert len(list((project.top / "lore/librarian").iterdir())) == 1


def test_t8_a_linked_report_folder_is_refused(project: Project) -> None:
    """T8: a linked report folder is refused."""
    merge_store(project)
    (project.tmp / "elsewhere").mkdir()
    batches = two_batches(project)
    (project.top / "lore/librarian").symlink_to(project.tmp / "elsewhere")
    done = project.run("report", "--tag", "v1", *batches)
    assert done.returncode == 1 and "symlink" in done.stderr, done.stderr
    assert not list((project.tmp / "elsewhere").iterdir())


def test_t8_a_report_needs_its_own_plan(project: Project) -> None:
    """T8: a report needs its own plan."""
    one_node(project)
    batch = project.batch("b.json", {})
    done = project.run("report", "--tag", "v1", batch)
    assert done.returncode == 2 and "run plan first" in done.stderr
    project.plan("v1")
    state = project.top / ".agents/state/librarian"
    shutil.copytree(state / "v1", state / "v2")
    done = project.run("report", "--tag", "v2", batch)
    assert done.returncode == 2 and "the plan is for v1" in done.stderr


# ---------------------------------------------------------------------------
# cannot tell
# ---------------------------------------------------------------------------


def test_a_tag_git_does_not_have_cannot_be_told(project: Project) -> None:
    """A tag git does not have cannot be told."""
    one_node(project).do_pass("v1")
    done = project.run("plan", "--tag", "v9")
    assert done.returncode == 3 and "no tag v9" in done.stderr
    assert project.run("plan", "--tag", "../v1").returncode == 2


def test_no_graph_no_git_and_a_bad_report_cannot_be_told(project: Project) -> None:
    """No graph no git and a bad report cannot be told."""
    project.release("v1")
    assert project.run("plan", "--tag", "v1").returncode == 3
    project.node("ADR-0001")
    project.repo.write("lore/librarian/v0.json", '{"tag": "v0"}')
    done = project.run("plan", "--tag", "v1")
    assert done.returncode == 3 and "not a librarian report" in done.stderr
    outside = subprocess.run(
        [sys.executable, "-B", str(SCRIPT), "plan", "--tag", "v1"],
        cwd=project.tmp,
        env=project.repo.env | {"GIT_CEILING_DIRECTORIES": str(project.tmp.parent)},
        capture_output=True,
        text=True,
        check=False,
    )
    assert outside.returncode == 3 and "not inside a git work tree" in outside.stderr


def test_an_unreadable_body_or_ledger_cannot_be_told(project: Project) -> None:
    """An unreadable body or ledger cannot be told."""
    project.node("ADR-0001", anchors={"components": ["beta_engine"], "files": [], "symbols": []})
    project.release("v1")
    project.do_pass("v1")
    project.release("v2")
    ledger = project.top / "spec/compiled/architecture.yml"
    ledger.unlink()
    done = project.run("plan", "--tag", "v2")
    assert done.returncode == 3 and "ledger" in done.stderr
    (project.top / "lore/ADRs/ADR-0001.md").unlink()
    done = project.run("plan", "--tag", "v2")
    assert done.returncode == 3 and "body of ADR-0001" in done.stderr


@pytest.mark.parametrize(
    ("text", "code"), [("librarian:\n  selector: all\n", 2), ("librarian: [\n", 3)]
)
def test_a_bad_selector_setting_stops(project: Project, text: str, code: int) -> None:
    """A bad selector setting stops."""
    one_node(project)
    project.repo.write(".agents/local/hacf.yml", text)
    assert project.run("plan", "--tag", "v1").returncode == code


# ---------------------------------------------------------------------------
# T9: what other tools do with lore/librarian/
# ---------------------------------------------------------------------------


def test_t9_validate_and_renumber_with_a_report(tmp_path: Path, project: Project) -> None:
    """T9: validate and renumber with a report."""
    repo = base_project(tmp_path)
    before = lore_output(repo, "validate")
    repo.write("lore/librarian/v1.json", '{"ids": ["STORY-0001"]}\n')
    repo.write("lore/librarian/v1.md", "STORY-0001 waits.\n")
    assert lore_output(repo, "validate") == before
    done = lore_output(repo, "renumber", "STORY-0001", "STORY-0009")
    assert done["exit"] == 0, done
    listed = "reported, not rewritten: lore/librarian/v1.md names STORY-0001"
    assert listed in done["stdout"]
    assert (repo.path / "lore/librarian/v1.md").read_text() == "STORY-0001 waits.\n"


def test_t9_a_renumbered_id_is_dropped_and_read_as_new(project: Project) -> None:
    """T9: a renumbered id is dropped and read as new."""
    one_node(project).do_pass("v1")
    project.nodes["ADR-0002"] = {**project.nodes.pop("ADR-0001"), "id": "ADR-0002"}
    project.save()
    project.release("v2")
    plan = project.plan("v2")
    assert [row["id"] for row in plan["dropped"]] == ["ADR-0001"]
    assert plan["read"]["ADR-0002"] == ["new"]


def test_t9_a_branch_adding_only_a_report_is_a_lore_stop(project: Project) -> None:
    """T9: a branch adding only a report is a lore stop."""
    one_node(project)
    # a change-files project: a v2 ledger git does not track, set on by a person
    project.repo.git("rm", "-q", "--cached", "spec/compiled/architecture.yml")
    ledger = project.top / "spec/compiled/architecture.yml"
    shutil.copyfile(FIXTURES_DIR / "lore" / "base" / "ledger.yml", ledger)
    exclude = project.top / ".git" / "info" / "exclude"
    exclude.parent.mkdir(exist_ok=True)
    exclude.write_text("spec/compiled/architecture.yml\n.agents/\n", encoding="utf-8")
    project.repo.git("commit", "-q", "-m", "the ledger is local")
    project.repo.env.pop("OPENRIG_SESSION_NAME", None)
    bare = project.tmp / "remote.git"
    project.repo.git("init", "-q", "--bare", "-b", "main", str(bare))
    project.repo.git("remote", "add", "origin", str(bare))
    project.repo.git("push", "-q", "origin", "main")
    ledger_script = str(SCRIPTS_DIR / "hyper_ledger.py")
    done = project.repo.run([sys.executable, "-B", ledger_script, "change-files", "on"])
    assert done.returncode == 0, done.stdout + done.stderr
    project.repo.git("checkout", "-q", "-b", "report", "main")
    project.repo.write("lore/librarian/v1.json", "{}\n")
    project.repo.commit("a report", "lore/librarian/v1.json")
    project.repo.git("checkout", "-q", "main")
    done = project.repo.run(
        [sys.executable, "-B", str(SCRIPTS_DIR / "hyper_pr.py"), "check", "report"]
    )
    out = done.stdout + done.stderr
    assert "stop: lore changed on this branch: lore/librarian/v1.json" in out, out


def test_t9_the_export_leaves_a_report_out() -> None:
    """T9: the export leaves a report out."""
    import release_export as rx

    profile = rx.load_profile(REPO_ROOT / "dev" / "release_export.yml")
    rows = [r for r in profile.exclude if r.versions == "all"]
    assert any(rx.excluded("lore/librarian/v1.json", r) for r in rows)


# ---------------------------------------------------------------------------
# T10, T11
# ---------------------------------------------------------------------------


def test_t10_the_packet_holds_the_node_and_every_canon_summary(project: Project) -> None:
    """T10: the packet holds the node and every canon summary."""
    project.node("ADR-0001", body="The whole body.\n", supersedes=["ADR-0002"])
    project.node(
        "ADR-0002",
        "CANON",
        body="# T\n\nContext here.\n\n## Decision\n\nUse one\nwriter. Never two.\n",
    )
    project.node("ADR-0003", "CANON", body="---\nx: 1\n---\n# T\n\nFirst words. Second.\n")
    project.node("ADR-0004", "CANON", body="w" * 300 + "\n")
    project.release("v1")
    project.do_pass("v1")
    done = project.run("packet", "ADR-0001")
    assert done.returncode == 0, done.stderr
    packet = json.loads(done.stdout)
    (node,) = packet["nodes"]
    assert set(node) == {
        "id", "type", "status", "title", "origin", "stale", "body", "anchors",
        "relates_to", "supersedes", "sha",
    }  # fmt: skip
    assert (node["body"], node["supersedes"]) == ("The whole body.\n", ["ADR-0002"])
    summaries = {row["id"]: row["summary"] for row in packet["canon"]}
    assert summaries == {
        "ADR-0002": "Use one writer.",
        "ADR-0003": "First words.",
        "ADR-0004": "w" * 200,
    }
    assert "lore/librarian" not in done.stdout and "second field report" not in done.stdout
    refused = project.run("packet", "ADR-0099")
    assert refused.returncode == 1
    assert "refused: not in the graph: ADR-0099" in refused.stderr


@pytest.mark.parametrize(
    "args",
    [
        ("plan", "--tag", "v1"),
        ("packet", "ADR-0001"),
        ("check", "x.json"),
        ("report", "--tag", "v1", "x.json"),
    ],
)
def test_t11_autonomous_runs_are_refused(project: Project, args: tuple) -> None:
    """T11: autonomous runs are refused."""
    done = one_node(project).run(*args, HACF_AUTONOMOUS="1")
    assert done.returncode == 2
    assert done.stderr.strip() == (
        "refused: the librarian runs only for a person (HACF_AUTONOMOUS=1)"
    )
    assert not (project.top / ".agents").exists()


# ---------------------------------------------------------------------------
# the edges of signal b
# ---------------------------------------------------------------------------


def released_twice(project: Project, bodies: dict[str, tuple], change: dict) -> dict:
    """Report v1 with these {id: (body, files)}, apply `change` as v2, plan it.

    Twenty more nodes, read longer ago, fill the rotation, so a node is read only for a reason.
    """
    for number in range(100, 120):
        project.node(f"ADR-0{number}")
    for node_id, (body, files) in bodies.items():
        project.node(node_id, body=body, files=files)
    project.release("v1")
    report = project.do_pass("v1")
    for node_id in bodies:
        report["report"]["state"][node_id]["read_seq"] = 99
    (project.top / "lore/librarian/v1.json").write_text(json.dumps(report))
    for rel, text in change.items():
        if text is None:
            (project.top / rel).unlink()
        else:
            project.repo.write(rel, text)
    project.release("v2")
    return project.plan("v2")


def test_a_short_heading_a_short_quote_and_a_lore_reference_select_nothing(
    project: Project,
) -> None:
    """A short heading a short quote and a lore reference select nothing."""
    project.repo.write("docs/short.md", "# Why now\n\nOld.\n")
    project.repo.write("src/words.py", "x = 'old'\n")
    plan = released_twice(
        project,
        {
            "ADR-0001": ("About why now, briefly.\n", ("docs/short.md",)),
            "ADR-0002": ("Says `tiny` and `ADR_ROW`.\n", ("src/words.py",)),
            "ADR-0003": ("Says `lore/KEPT_VALUE` and `ADR-KEPT_VALUE`.\n", ("src/words.py",)),
            "ADR-0004": ("Calls `other_name()` often.\n", ("src/words.py",)),
        },
        {
            "docs/short.md": "# Why now\n\nNew.\n",
            "src/words.py": "tiny = other_name = KEPT_VALUE = 1\n",
        },
    )
    assert set(plan["carried"]) >= {"ADR-0001", "ADR-0002", "ADR-0003"}
    assert plan["read"]["ADR-0004"] == ["ident src/words.py:other_name"]


def test_a_symbol_is_matched_as_a_whole_word(project: Project) -> None:
    """A body naming a longer identifier does not name the shorter one inside it."""
    plan = released_twice(
        project,
        {
            "ADR-0001": ("Calls alpha_function_two only.\n", ("src/mod.py",)),
            "ADR-0002": ("Calls alpha_function once.\n", ("src/mod.py",)),
        },
        {"src/mod.py": MODULE.replace("return LIMIT_VALUE", "return LIMIT_VALUE + 1")},
    )
    assert "ADR-0001" in plan["carried"]
    assert plan["read"]["ADR-0002"] == ["symbol src/mod.py:alpha_function"]


def test_added_deleted_and_unparsable_files(project: Project) -> None:
    """Added deleted and unparsable files."""
    project.repo.write("src/gone.py", "def departed_function():\n    return 1\n")
    project.repo.write("src/broken.py", "def broken(:\n")
    project.repo.write("src/note.txt", "old_value_here\n")
    plan = released_twice(
        project,
        {
            "ADR-0001": ("Used departed_function.\n", ("src/gone.py",)),
            "ADR-0002": ("Uses arrived_function.\n", ("src/new.py",)),
            "ADR-0003": ("Names broken only.\n", ("src/broken.py",)),
            "ADR-0004": ("Holds `old_value_here` today.\n", ("src/note.txt",)),
            "ADR-0005": ("Anything.\n", ("src/*/**", "/abs", "src/none.py")),
        },
        {
            "src/gone.py": None,
            "src/new.py": "def arrived_function():\n    return 1\n",
            "src/broken.py": "def broken(:\n    pass\n",
            "src/note.txt": "something else\n",
        },
    )
    assert plan["read"]["ADR-0001"] == ["symbol src/gone.py:departed_function"]
    assert plan["read"]["ADR-0002"] == ["symbol src/new.py:arrived_function"]
    assert plan["read"]["ADR-0004"] == ["ident src/note.txt:old_value_here"]
    assert {"ADR-0003", "ADR-0005"} <= set(plan["carried"])


def test_the_flag_beats_the_setting_and_no_component_needs_no_ledger(project: Project) -> None:
    """The flag beats the setting and no component needs no ledger."""
    one_node(project)
    (project.top / "spec/compiled/architecture.yml").unlink()
    project.repo.write(".agents/local/hacf.yml", "other: 1\n")
    assert project.plan("v1")["selector_source"] == "default"
    project.repo.write(".agents/local/hacf.yml", "librarian:\n  selector: files\n")
    plan = project.plan("v1", "--selector", "symbols")
    assert (plan["selector"], plan["selector_source"]) == ("symbols", "--selector")


@pytest.mark.parametrize(
    ("rel", "text", "says"),
    [
        (GRAPH, "nodes: [\n", "YAML parse error"),
        (GRAPH, "nodes:\n- id: nonsense\n  status: PROPOSED\n", "not a lore id"),
        ("lore/librarian/v0.json", "not json", "not a readable"),
    ],
)
def test_a_bad_graph_or_report_cannot_be_told(
    project: Project, rel: str, text: str, says: str
) -> None:
    """A bad graph or report cannot be told."""
    one_node(project)
    project.repo.write(rel, text)
    done = project.run("plan", "--tag", "v1")
    assert done.returncode == 3 and says in done.stderr, done.stderr


@pytest.mark.parametrize(
    "rel", [None, "src/mod.py", "lore/../src/mod.py", "lore/link.md", "lore/binary.md"]
)
def test_a_body_outside_lore_or_behind_a_link_cannot_be_told(
    project: Project, rel: str | None
) -> None:
    """A body outside lore or behind a link cannot be told."""
    one_node(project)
    (project.top / "lore/link.md").symlink_to("ADRs/ADR-0001.md")
    (project.top / "lore/binary.md").write_bytes(b"\xff\xfe")
    project.nodes["ADR-0001"]["pointer"] = {"path": rel}
    project.save()
    done = project.run("plan", "--tag", "v1")
    assert done.returncode == 3 and "body of ADR-0001" in done.stderr, done.stderr


def test_a_linked_lore_folder_is_hashed_as_a_link(project: Project) -> None:
    """A linked lore folder is hashed as a link."""
    one_node(project)
    (project.top / "lore/more").symlink_to("ADRs")
    plan = project.plan("v1")
    assert plan["lore_hashes"]["lore/more"] == "link:ADRs"
    assert GRAPH in plan["lore_hashes"]


def test_a_linked_state_file_is_replaced_and_a_linked_state_folder_refused(
    project: Project,
) -> None:
    """A linked state file is replaced and a linked state folder refused."""
    one_node(project)
    target = project.tmp / "target.json"
    target.write_text("mine", encoding="utf-8")
    state = project.top / ".agents/state/librarian/v1"
    state.mkdir(parents=True)
    (state / "plan.json").symlink_to(target)
    project.plan("v1")
    assert target.read_text() == "mine" and not (state / "plan.json").is_symlink()
    shutil.rmtree(state)
    state.symlink_to(project.tmp)
    done = project.run("plan", "--tag", "v1")
    assert done.returncode == 1 and "symlink" in done.stderr, done.stderr
    assert not (project.tmp / "plan.json").exists()


def test_the_packet_sha_is_the_pages(project: Project) -> None:
    """The packet sha is the pages."""
    one_node(project)
    sys.path.insert(0, str(SCRIPTS_DIR))
    import hyper_lore

    _, data = hyper_lore.read_graph(project.top)
    assert project.shas("ADR-0001") == hyper_lore.page_shas(project.top, data)
