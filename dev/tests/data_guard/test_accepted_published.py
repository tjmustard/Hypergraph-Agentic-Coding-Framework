"""Accepted-published records in the data guard (OPR.99.0.31.1, B42).

Every repository is a temporary `git init` under `tmp_path` with two bare remotes, `origin` and
`backup`, the kit's real `pre-push` as its hook and the kit scripts under `.agents/scripts/`.
Every byte is generated, every object id comes from git at run time, and the row, quote and
project paths are stand-ins. Tests push only between these repositories.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import synth_repo
import yaml
from test_commit_check import HACF_YML, SOURCES, blob, out
from test_push_guard import ABSENT, HISTORY_LINE, _git_shim, world
from test_sources_schema import REPO_ROOT, covered, doc, own, store, third

ROW = "qitem-20261211000000-abc"
PATH = "data/a.xyz"
MAIN_REF = "refs/heads/main"

NO_VALUE = "no pushed ref's value on the destination is known here (a new branch, or not fetched)"
NOT_HELD = "the destination does not hold its anchor"
UNREACHED = "a listed blob is not reached by its anchor"
NO_ANCHOR = "its anchor is not in this clone"
SHALLOW = "this is a shallow clone"


def record(oids: list[str], anchor: str, urls: list[str], path: str = PATH, **over) -> dict:
    """A `published_path` entry with stand-in acceptance fields."""
    entry = {
        "published_path": path,
        "git_oid": oids,
        "verdict": "research-use",
        "url": "https://example.org/dataset",
        "checked": {"by": "build-execute", "on": "2026-12-11", "how": "stand-in"},
        "accepted_published": {
            "urls": urls,
            "anchor": anchor,
            "by": "person",
            "on": "2026-12-11",
            "row": ROW,
            "quote": "stand-in",
        },
    }
    entry.update(over)
    return entry


class World:
    """R pushed to origin at the anchor A, then main adopts a record for it and pushes."""

    def __init__(self, tmp_path: Path) -> None:
        """Build the fixture every push test starts from."""
        self.repo = repo = world(tmp_path)
        self.backup = repo.root / "backup.git"
        subprocess.run(
            ["git", "init", "-q", "--bare", "-b", "main", str(self.backup)],
            env=repo.env,
            check=True,
        )
        self.origin_url = f"file://{repo.remote}"
        self.backup_url = f"file://{self.backup}"
        repo.git("remote", "set-url", "origin", self.origin_url)
        repo.git("remote", "add", "backup", self.backup_url)
        self.initial = repo.sha()
        self.r = repo.put(PATH, blob(1))
        self.anchor = repo.save(PATH, message="data")
        self.ok(repo.push("origin", "main"))
        repo.config({"paths": ["data/**"]})
        repo.save(HACF_YML, message="config")

    def adopt(self, *entries: dict) -> str:
        """Commit SOURCES.yml; return the commit id."""
        self.repo.sources(*entries)
        return self.repo.save(SOURCES, message="sources")

    def record(self, urls: list[str] | None = None, **over) -> dict:
        """The record for R."""
        return record([self.r], self.anchor, urls or [self.origin_url], **over)

    def commit(self, rel: str = "notes.txt", text: str = "n\n") -> str:
        """A new commit writing one file."""
        self.repo.write(rel, text)
        return self.repo.save(rel, message=rel)

    def ok(self, done: subprocess.CompletedProcess) -> str:
        """The push went through; return its output."""
        assert done.returncode == 0, out(done)
        return out(done)

    def no(self, done: subprocess.CompletedProcess) -> str:
        """The push was refused; return its output."""
        assert done.returncode == 1, out(done)
        assert "❌ PUSH BLOCKED!" in out(done)
        return out(done)

    def denied(self, rel: str = PATH, oid: str | None = None, ref: str = MAIN_REF) -> str:
        """The deny walk's line."""
        return f"{rel}: research-use blob {(oid or self.r)[:10]} is reachable from {ref}"

    def introduced(self, rel: str, commit: str) -> str:
        """The introduction check's line."""
        return (
            f"{rel}: research-use blob {self.r[:10]} introduced by {commit[:7]} "
            f"(accepted only where the destination already holds it, row {ROW})"
        )


P4 = (
    "⚠️  1 accepted-published blob(s) already on the destination were not refused "
    f"(SOURCES.yml; rows {ROW})"
)


def inactive(reason: str, path: str = PATH) -> str:
    """The notice for a record that names this destination but does not apply."""
    return f"notice: accepted-published record for {path} is inactive for this push: {reason}"


def adopted_world(tmp_path: Path, urls: list[str] | None = None) -> World:
    """The fixture with the record committed and pushed."""
    w = World(tmp_path)
    w.adopt(w.record(urls))
    assert P4 in w.ok(w.repo.push("origin", "main"))
    return w


# ---- US1 and the URL match ----------------------------------------------------------------------


@pytest.mark.parametrize("form", ["as-is", "no-dot-git", "slash"])
def test_t1_an_inherited_blob_passes_with_the_p4_line(tmp_path: Path, form: str) -> None:
    """T1: a new unrelated commit is not refused, whichever way the recorded URL ends."""
    w = World(tmp_path)
    url = {
        "as-is": w.origin_url,
        "no-dot-git": w.origin_url.removesuffix(".git"),
        "slash": w.origin_url + "/",
    }[form]
    w.adopt(w.record([url]))
    w.ok(w.repo.push("origin", "main"))
    w.commit()
    text = w.ok(w.repo.push("origin", "main"))
    assert P4 in text
    assert "is reachable from" not in text and "notice:" not in text


# ---- US2, US3: a new occurrence -----------------------------------------------------------------


def test_t2_a_copy_at_a_new_path_is_refused(tmp_path: Path) -> None:
    """T2: the same bytes committed again are introduced, not inherited."""
    w = adopted_world(tmp_path)
    w.repo.write("data/copy.xyz", blob(1))
    c = w.repo.save("data/copy.xyz", message="copy")
    text = w.no(w.repo.push("origin", "main"))
    assert w.introduced("data/copy.xyz", c) in text
    assert HISTORY_LINE in text and P4 in text


@pytest.mark.parametrize("how", ["checkout", "revert"])
def test_t3_a_deleted_blob_cannot_be_restored(tmp_path: Path, how: str) -> None:
    """T3: once the deletion is on the destination, putting the file back is a new occurrence."""
    w = adopted_world(tmp_path)
    w.repo.git("rm", "-q", PATH)
    w.repo.git("commit", "-q", "-m", "drop")
    w.ok(w.repo.push("origin", "main"))
    if how == "checkout":
        w.repo.git("checkout", "-q", w.anchor, "--", PATH)
        w.repo.git("commit", "-q", "-m", "restore")
    else:
        w.repo.git("revert", "--no-edit", "HEAD")
    assert w.introduced(PATH, w.repo.sha()) in w.no(w.repo.push("origin", "main"))


def test_t4a_a_rename_is_refused(tmp_path: Path) -> None:
    """T4(a): a moved file is a new occurrence at its new path."""
    w = adopted_world(tmp_path)
    w.repo.git("mv", PATH, "data/b.xyz")
    w.repo.git("commit", "-q", "-m", "rename")
    assert w.introduced("data/b.xyz", w.repo.sha()) in w.no(w.repo.push("origin", "main"))


def _side(w: World, name: str) -> None:
    """A branch from before R with one commit of its own; return to main."""
    w.repo.git("switch", "-q", "-c", name, w.initial)
    w.commit(f"{name}.txt")
    w.repo.git("switch", "-q", "main")


@pytest.mark.parametrize("sides", [["side"], ["side", "other"]], ids=["merge", "octopus"])
def test_t4bd_a_merge_that_keeps_one_parents_file_passes(tmp_path: Path, sides) -> None:
    """T4(b) and (d): R unchanged from one parent of a merge or an octopus is inherited."""
    w = adopted_world(tmp_path)
    for name in sides:
        _side(w, name)
    w.commit()
    w.repo.git("merge", "-q", "--no-ff", "-m", "merge", *sides)
    assert len(w.repo.git("rev-list", "--parents", "-1", "HEAD").split()) == len(sides) + 2
    assert P4 in w.ok(w.repo.push("origin", "main"))


@pytest.mark.parametrize("sides", [["side"], ["side", "other"]], ids=["merge", "octopus"])
def test_t4c_an_evil_merge_is_refused(tmp_path: Path, sides) -> None:
    """T4(c): a merge that adds R where no parent has it introduces it."""
    w = adopted_world(tmp_path)
    for name in sides:
        _side(w, name)
    w.commit()
    w.repo.git("merge", "-q", "--no-ff", "--no-commit", *sides)
    w.repo.write("data/evil.xyz", blob(1))
    w.repo.stage("data/evil.xyz")
    w.repo.git("commit", "-q", "-m", "evil")
    assert w.introduced("data/evil.xyz", w.repo.sha()) in w.no(w.repo.push("origin", "main"))


def test_a_replace_ref_does_not_hide_an_introduction(tmp_path: Path) -> None:
    """A push sends the real objects, so the introduction check ignores replace refs."""
    w = adopted_world(tmp_path)
    parent = w.repo.sha()
    w.repo.write("data/copy.xyz", blob(1))
    added = w.repo.save("data/copy.xyz", message="copy")
    w.repo.git("rm", "-q", "data/copy.xyz")
    w.repo.git("commit", "-q", "-m", "drop the copy")
    w.repo.git("replace", "--graft", "HEAD", parent)
    assert added not in w.repo.git("rev-list", "HEAD").split()
    assert w.introduced("data/copy.xyz", added) in w.no(w.repo.push("origin", "main"))


@pytest.mark.parametrize("mode_change", [False, True], ids=["as-is", "mode change"])
def test_an_accepted_blob_from_a_merges_second_parent_is_inherited(
    tmp_path: Path, mode_change: bool
) -> None:
    """An accepted blob that a merge takes from its second parent is inherited, mode or not."""
    w = adopted_world(tmp_path)
    w.repo.git("switch", "-q", "-c", "side", w.initial)
    w.repo.config({"paths": ["data/**"]})
    w.repo.sources(w.record())
    w.repo.save(HACF_YML, SOURCES, message="side")
    w.repo.git("merge", "-q", "--no-ff", "--no-commit", "main")
    if mode_change:
        (w.repo.top / PATH).chmod(0o755)
        w.repo.stage(PATH)
    w.repo.git("commit", "-q", "-m", "merge main")
    assert len(w.repo.git("rev-list", "--parents", "-1", "HEAD").split()) == 3
    w.repo.git("switch", "-q", "main")
    w.commit()
    text = w.ok(w.repo.push("origin", "main", "side"))
    assert P4 in text and "introduced by" not in text


# ---- US4: another destination -------------------------------------------------------------------


def test_t5_only_a_recorded_url_is_accepted(tmp_path: Path) -> None:
    """T5: backup is refused by the deny walk with no notice; the recorded URL by name passes."""
    w = adopted_world(tmp_path)
    text = w.no(w.repo.push("backup", "main"))
    assert w.denied() in text and "notice:" not in text and "accepted-published" not in text
    w.commit()
    assert P4 in w.ok(w.repo.push(w.origin_url, "main"))


@pytest.mark.parametrize("key", ["url", "pushurl"])
def test_t13_the_url_binds_not_the_remote_name(tmp_path: Path, key: str) -> None:
    """T13: origin pointed somewhere else keeps its name and loses the acceptance."""
    w = adopted_world(tmp_path)
    w.repo.git("config", f"remote.origin.{key}", w.backup_url)
    text = w.no(w.repo.push("origin", "main"))
    assert w.denied() in text and "notice:" not in text


# ---- US5: what the record cannot claim ----------------------------------------------------------


def test_t6_a_blob_the_anchor_does_not_reach(tmp_path: Path) -> None:
    """T6: a second listed blob that only a local branch holds makes the record inactive."""
    w = adopted_world(tmp_path)
    w.repo.git("switch", "-q", "-c", "local-wip")
    s = w.repo.put("data/s.xyz", blob(2))
    w.repo.save("data/s.xyz", message="wip")
    w.repo.git("switch", "-q", "main")
    w.adopt(record([w.r, s], w.anchor, [w.origin_url]))
    text = w.no(w.repo.push("origin", "main"))
    assert inactive(UNREACHED) in text and w.denied() in text and P4 not in text


@pytest.mark.parametrize("case", ["local-only", "absent", "shallow"])
def test_t6_an_anchor_that_is_not_evidence(tmp_path: Path, case: str) -> None:
    """T6: a local-only anchor, a missing one and a shallow clone each say why and refuse."""
    w = adopted_world(tmp_path)
    anchor, reason = w.anchor, SHALLOW
    if case == "local-only":
        w.repo.git("switch", "-q", "-c", "local-wip")
        anchor, reason = w.commit("wip.txt"), NOT_HELD
        w.repo.git("switch", "-q", "main")
    elif case == "absent":
        anchor, reason = hashlib.sha1(b"no such commit").hexdigest(), NO_ANCHOR
    if case == "shallow":
        w.commit()
        (w.repo.top / ".git" / "shallow").write_text(f"{w.anchor}\n", encoding="utf-8")
    else:
        w.adopt(record([w.r], anchor, [w.origin_url]))
    text = w.no(w.repo.push("origin", "main"))
    assert inactive(reason) in text and w.denied() in text and P4 not in text


def test_t12_a_forged_tracking_ref_activates_nothing(tmp_path: Path) -> None:
    """T12: refs/remotes is never evidence, so a never-pushed blob stays refused."""
    w = adopted_world(tmp_path)
    w.repo.git("switch", "-q", "-c", "wip")
    n = w.repo.put("data/n.xyz", blob(2))
    wip = w.repo.save("data/n.xyz", message="wip")
    w.repo.git("switch", "-q", "main")
    w.adopt(w.record(), record([n], wip, [w.origin_url], path="data/n.xyz"))
    w.repo.git("update-ref", "refs/remotes/origin/x", wip)
    w.repo.git("merge", "-q", "--no-ff", "-m", "merge", "wip")
    text = w.no(w.repo.push("origin", "main"))
    assert inactive(NOT_HELD, "data/n.xyz") in text
    assert w.denied("data/n.xyz", n) in text and P4 in text


def test_t14_a_record_on_an_unpushed_branch_does_not_count(tmp_path: Path) -> None:
    """T14: only the pushed tip's own SOURCES.yml holds records for it."""
    w = World(tmp_path)
    w.adopt()
    w.repo.git("switch", "-q", "-c", "scratch")
    w.adopt(w.record())
    w.repo.git("switch", "-q", "main")
    text = w.no(w.repo.push("origin", "main"))
    assert w.denied() in text and "notice:" not in text and "accepted-published" not in text


def test_t15_a_mode_change_is_not_an_introduction(tmp_path: Path) -> None:
    """T15: the object id is unchanged, so chmod +x passes."""
    w = adopted_world(tmp_path)
    (w.repo.top / PATH).chmod(0o755)
    w.repo.save(PATH, message="mode")
    assert w.repo.git("ls-files", "-s", PATH).startswith("100755")
    assert P4 in w.ok(w.repo.push("origin", "main"))


def test_t16_a_new_branch_needs_an_updated_one(tmp_path: Path) -> None:
    """T16: pushed alone it has no live value; pushed with main it inherits and passes."""
    w = adopted_world(tmp_path)
    w.repo.git("switch", "-q", "-c", "newbranch")
    w.commit("branch.txt")
    w.repo.git("switch", "-q", "main")
    text = w.no(w.repo.push("origin", "newbranch"))
    assert inactive(NO_VALUE) in text and w.denied(ref="refs/heads/newbranch") in text
    w.commit()
    assert P4 in w.ok(w.repo.push("origin", "main", "newbranch"))


def test_t17_acceptance_ends_when_the_destination_drops_it(tmp_path: Path) -> None:
    """T17: after the destination is reset to before the anchor, a force push is refused."""
    w = adopted_world(tmp_path)
    subprocess.run(
        ["git", "--git-dir", str(w.repo.remote), "update-ref", MAIN_REF, w.initial],
        env=w.repo.env,
        check=True,
    )
    text = w.no(w.repo.push("--force", "origin", "main"))
    assert inactive(NOT_HELD) in text and w.denied() in text


def test_t18_an_inactive_record_never_refuses(tmp_path: Path) -> None:
    """T18: a push of a branch without R passes and only prints the notice."""
    w = World(tmp_path)
    urls = [w.origin_url, w.backup_url]
    w.adopt(w.record(urls))
    w.ok(w.repo.push("origin", "main"))
    w.repo.git("switch", "-q", "-c", "side", w.initial)
    w.repo.config({"paths": ["data/**"]})
    w.repo.sources(w.record(urls))
    w.repo.save(HACF_YML, SOURCES, message="side")
    w.ok(w.repo.push("backup", "side"))
    w.commit("side.txt")
    text = w.ok(w.repo.push("backup", "side"))
    assert inactive(NOT_HELD) in text and P4 not in text


def test_a_walk_that_fails_is_never_read_as_reached(tmp_path: Path) -> None:
    """MR 5 as ruled in P346: a failed anchor walk blocks the push; only ids read count."""
    w = adopted_world(tmp_path)
    w.commit()
    shim = _git_shim(tmp_path / "shim", '[[ " $* " == *" --in-commit-order "* ]]')
    line = w.repo.line(remote_sha=w.repo.sha("refs/remotes/origin/main"))
    assert P4 in w.ok(w.repo.direct(line, remote=w.origin_url))
    done = w.repo.direct(line, remote=w.origin_url, path_prefix=shim)
    assert done.returncode != 0, out(done)
    assert "cannot tell: git rev-list failed (exit 128)" in out(done), out(done)
    assert "accepted-published" not in out(done)


# ---- what else stays refused --------------------------------------------------------------------


def test_t8_an_unguarded_copy_commits_and_cannot_be_pushed(tmp_path: Path) -> None:
    """T8: the commit check is unchanged; the push refuses the new occurrence."""
    w = adopted_world(tmp_path)
    w.repo.install()
    w.repo.write("notes/copy.bin", blob(1))
    c = w.repo.save("notes/copy.bin", message="copy")
    assert w.introduced("notes/copy.bin", c) in w.no(w.repo.push("origin", "main"))


def test_t9_another_denied_blob_is_still_refused(tmp_path: Path) -> None:
    """T9: the record relaxes its own blob only."""
    w = adopted_world(tmp_path)
    q = w.repo.put("data/q.xyz", blob(3))
    w.repo.save("data/q.xyz", message="q")
    w.adopt(w.record(), third("research-use", "data/q.xyz", git_oid=q))
    text = w.no(w.repo.push("origin", "main"))
    assert w.denied("data/q.xyz", q) in text and P4 in text
    assert w.denied() not in text


# ---- validation at commit -----------------------------------------------------------------------


def _set(entry: dict, key: str, value) -> dict:
    """The entry with one acceptance field changed."""
    entry["accepted_published"][key] = value
    return entry


BAD = {
    "covered": (lambda e: [{**e, "verdict": "covered"}], "keeps its true verdict"),
    "own": (lambda e: [{**e, "verdict": "own"}], "keeps its true verdict"),
    "unknown": (lambda e: [{**e, "verdict": "unknown"}], "keeps its true verdict"),
    "no-urls": (lambda e: [_set(e, "urls", [])], "urls must be a non-empty list"),
    "space": (lambda e: [_set(e, "urls", ["file:///a b"])], "urls must be a non-empty list"),
    "password": (
        lambda e: [_set(e, "urls", ["https://u:s3cr3t@example.org/r.git"])],
        "a URL must not hold a password",
    ),
    "anchor": (lambda e: [_set(e, "anchor", "abc1234")], "anchor must be a full commit id"),
    "by": (lambda e: [_set(e, "by", "seat")], "by must be person"),
    "on": (lambda e: [_set(e, "on", "today")], "on must be an ISO date"),
    "row": (lambda e: [_set(e, "row", "row-1")], "row must be a queue row id"),
    "quote": (lambda e: [_set(e, "quote", "")], "quote must be a non-empty string"),
    "extra": (lambda e: [_set(e, "note", "x")], "has unknown key 'note'"),
    "no-block": (
        lambda e: [{k: v for k, v in e.items() if k != "accepted_published"}],
        "needs accepted_published",
    ),
    "on-a-path-entry": (
        lambda e: [
            third(
                "research-use",
                git_oid=e["git_oid"][0],
                accepted_published=e["accepted_published"],
            )
        ],
        "belongs to published_path entries only",
    ),
    "string-oid": (
        lambda e: [{**e, "git_oid": e["git_oid"][0]}],
        "git_oid must be a list on a published_path entry",
    ),
    "oid-twice": (lambda e: [{**e, "git_oid": e["git_oid"] * 2}], "must not list an id twice"),
    "cases": (lambda e: [{**e, "cases": ["c1"]}], "published_path entries do not take 'cases'"),
    "duplicate": (
        lambda e: [e, {**e, "git_oid": [hashlib.sha1(b"other").hexdigest()]}],
        "duplicate published_path",
    ),
    "two-records": (
        lambda e: [e, {**e, "published_path": "data/z.xyz"}],
        "git_oid also on a published_path entry",
    ),
    "shared-covered": (
        lambda e: [e, covered("data/c.xyz", git_oid=e["git_oid"][0])],
        "shared with a published_path entry and not both deny",
    ),
    "derived-from": (
        lambda e: [e, third("research-use", derived_from=[PATH])],
        f"derived_from '{PATH}' names no entry",
    ),
}


@pytest.mark.parametrize("case", list(BAD))
def test_t7_a_malformed_record_is_refused_at_commit(tmp_path: Path, case: str) -> None:
    """T7: each malformed field refuses the commit with its message; no URL secret is printed."""
    w = World(tmp_path)
    w.repo.install()
    mutate, message = BAD[case]
    w.repo.sources(*mutate(w.record()))
    w.repo.stage(SOURCES)
    done = w.repo.commit()
    assert done.returncode != 0, out(done)
    assert message in out(done), out(done)
    assert "s3cr3t" not in out(done)


def test_t7_the_well_formed_record_commits(tmp_path: Path) -> None:
    """T7's control: the unchanged record passes the commit check."""
    w = World(tmp_path)
    w.repo.install()
    w.repo.sources(w.record())
    w.repo.stage(SOURCES)
    done = w.repo.commit()
    assert done.returncode == 0, out(done)


# ---- the other readers --------------------------------------------------------------------------


def test_t19_every_reader_sees_a_denying_verdict(tmp_path: Path) -> None:
    """T19: decide, verdict and validate show the record; the release readers ignore it."""
    w = World(tmp_path)
    kept = [
        covered("data/c.xyz", cases=["case-1"]),
        own("data/**", allow_overlap=True),
    ]
    w.adopt(*kept)
    before = [w.repo.cli(verb).stdout for verb in ("release-lines", "attribution")]
    assert "case-1" in before[0]
    w.adopt(*kept, w.record())
    after = [w.repo.cli(verb).stdout for verb in ("release-lines", "attribution")]
    assert after == before

    done = w.repo.cli("verdict", "data/z.xyz", "--oid", w.r)
    assert done.returncode == 1, out(done)
    assert done.stdout == (
        f"data/z.xyz: research-use (published_path entry {PATH}) "
        f"(accepted-published record, row {ROW})\n"
    )
    listed = w.repo.cli("validate")
    assert f"published: {PATH} (1 blob(s), row {ROW})" in listed.stdout, out(listed)
    assert listed.stdout.index("published:") < listed.stdout.index(f"{SOURCES}: ok")


# ---- the docs ----------------------------------------------------------------------------------


def test_the_ops_page_states_the_record_and_its_bounds() -> None:
    """MR 9 as ruled in P345: item 10, item 2's clause and item 4's exception."""
    page = (REPO_ROOT / "openrig" / "hacf" / "OPS.md").read_text(encoding="utf-8")
    text = " ".join(page.split("## The data guard (v0.6.14)")[1].split("\n## ")[0].split())
    for wanted in (
        "10. **A restricted blob already published (an accepted-published record).**",
        "; an accepted-published record (item 10) relaxes only what the push destination "
        "already holds",
        ", unless an accepted-published record covers it on that destination (item 10)",
        "**What binds `by: person`: nothing in the repository.**",
        "A push of only new refs gets no exemption",
    ):
        assert wanted in text, wanted


# ---- the time budget ----------------------------------------------------------------------------


def _scan(top: Path, bare: Path, tip: str, held: str) -> tuple[float, str]:
    """One scan-push: its own total, in seconds, and its output."""
    done = subprocess.run(
        [sys.executable, "-B", str(top / ".agents/scripts/hyper_data.py")]
        + ["scan-push", "origin", str(bare)],
        cwd=top,
        input=f"{MAIN_REF} {tip} {MAIN_REF} {held}\n",
        capture_output=True,
        text=True,
        check=False,
        env={**os.environ, "HACF_DATA_DEBUG": "1", "GIT_CONFIG_GLOBAL": "/dev/null"},
    )
    assert done.returncode == 0, out(done)
    text = out(done)
    return float(text.split("debug: scan-push total ")[1].split("s")[0]), text


def test_t10_three_records_stay_inside_the_time_budget(tmp_path: Path) -> None:
    """T10: 5,000 commits and three anchors cost at most twice the same push without records.

    The baseline keeps one denied entry, an absent store blob, in both variants (P346): a project
    that needs a record already has denied ids, so its push already walks the whole history.
    The two variants alternate and each counts its best of five.
    """
    synth = tmp_path / "synth"
    paths = [f"data/{name}.xyz" for name in ("r0", "r1", "r2")]
    payloads = [blob(n) for n in (11, 12, 13)]
    synth_repo.build(synth, 5000, dict(zip(paths, payloads, strict=True)))
    env = {
        **os.environ,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_AUTHOR_NAME": "HACF Test",
        "GIT_AUTHOR_EMAIL": "test@example.invalid",
        "GIT_COMMITTER_NAME": "HACF Test",
        "GIT_COMMITTER_EMAIL": "test@example.invalid",
    }

    def git(top: Path, *args: str) -> str:
        return subprocess.run(
            ["git", *args], cwd=top, env=env, capture_output=True, text=True, check=True
        ).stdout

    git(synth, "reset", "-q", "--hard", "main")
    history = git(synth, "rev-list", "--reverse", "main").split()
    oids = [git(synth, "rev-parse", f"main:{p}").strip() for p in paths]
    kit = synth / ".agents" / "scripts"
    kit.mkdir(parents=True)
    for source in (REPO_ROOT / ".agents" / "scripts").glob("*.py"):
        shutil.copyfile(source, kit / source.name)
    (synth / ".agents" / "config").mkdir()
    shutil.copyfile(
        REPO_ROOT / ".agents" / "config" / "safe_licences.yml",
        synth / ".agents" / "config" / "safe_licences.yml",
    )

    def variant(name: str, records: bool) -> tuple[Path, Path, str, str]:
        """A copy of the history with its own remote: (repo, remote, new tip, held value)."""
        top, bare = tmp_path / name, tmp_path / f"{name}.git"
        shutil.copytree(synth, top)
        git(top, "init", "-q", "--bare", str(bare))
        git(top, "remote", "add", "origin", str(bare))
        entries = [
            own("data/**", allow_overlap=True),
            store("ts/absent.xyz", 8, git_oid=[ABSENT]),
        ]
        if records:
            entries += [
                record([oid], history[at], [str(bare)], path=path)
                for oid, path, at in zip(oids, paths, (999, 2499, 3999), strict=True)
            ]
        (top / SOURCES).write_text(yaml.safe_dump(doc(*entries), sort_keys=False), encoding="utf-8")
        git(top, "add", SOURCES)
        git(top, "commit", "-q", "-m", "sources")
        held = git(top, "rev-parse", "HEAD").strip()
        git(top, "push", "-q", "origin", f"HEAD:{MAIN_REF}")
        (top / "notes.txt").write_text("new\n", encoding="utf-8")
        git(top, "add", "notes.txt")
        git(top, "commit", "-q", "-m", "new")
        return top, bare, git(top, "rev-parse", "HEAD").strip(), held

    with_records, without = variant("with", True), variant("without", False)
    times: dict[str, list[float]] = {"with": [], "without": []}
    for _ in range(5):
        seconds, text = _scan(*with_records)
        times["with"].append(seconds)
        seconds, bare_text = _scan(*without)
        times["without"].append(seconds)
    best, base = min(times["with"]), min(times["without"])
    print(f"T10 with {best:.2f}s, without {base:.2f}s; all {times}\n{text}\n{bare_text}")
    assert "3 accepted-published blob(s)" in text
    assert "debug: deny walk" in bare_text and "skipped" not in bare_text
    assert best <= 2 * base, f"{best:.2f}s vs {base:.2f}s\n{text}"
