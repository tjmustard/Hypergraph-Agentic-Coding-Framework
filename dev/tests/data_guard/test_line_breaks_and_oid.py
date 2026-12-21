"""Path and ref names holding a line break other than a newline, and `verdict --oid` (slice 07).

Every repository is a temporary one under `tmp_path` and every byte is generated. Captured text
turns a carriage return into a newline, and so do the needles for such a name.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from test_commit_check import HACF_YML, SOURCES, Repo, blob, out
from test_push_guard import P, refused, world
from test_sources_schema import CHECKED, URL, doc, hd

CSV_GLOB = ["data/**/*.csv"]
BREAKS = ["\x0c", "\u2028", "\r"]
IDS = ["ff", "u2028", "cr"]


def shown(name: str) -> str:
    """A name as captured output shows it."""
    return name.replace("\r", "\n")


def path_entry(path: str, oid: str, verdict: str = "own") -> dict:
    """A repo path entry."""
    entry = {"path": path, "git_oid": oid, "verdict": verdict, "checked": dict(CHECKED)}
    if verdict != "own":
        entry["doi"] = "10.0000/example"
    return entry


def old_entry(oid: str) -> dict:
    """A research-use store entry for an old blob; no store file exists."""
    return {
        "store": "set/old.csv",
        "git_oid": oid,
        "sha256": "0" * 8 + "1" * 56,
        "verdict": "research-use",
        "url": URL,
        "checked": dict(CHECKED),
    }


def published_entry(oid: str) -> dict:
    """An accepted-published record (shape only; `decide` reads nothing else of it)."""
    return {"published_path": "data/pub.csv", "git_oid": [oid], "verdict": "not-covered"}


def local_rows(repo: Repo) -> list[str]:
    """The `## Local only` section of inventory, as one text."""
    done = repo.cli("inventory")
    assert done.returncode == 0, out(done)
    return done.stdout.split("## Local only\n")[1].split("suggested data.paths:")[0]


# ---- B84: paths ----------------------------------------------------------------------------------


@pytest.mark.parametrize("brk", BREAKS, ids=IDS)
def test_t1_an_unlisted_guarded_blob_is_refused_under_its_whole_name(
    tmp_path: Path, brk: str
) -> None:
    """T1: the guarded-blob walk sees the whole path, so the glob matches it."""
    repo = world(tmp_path)
    repo.adopt(paths=CSV_GLOB)
    repo.put(f"data/a{brk}b.csv", blob(1))
    repo.save(f"data/a{brk}b.csv")
    refused(repo.push("origin", "main"), f"{shown(f'data/a{brk}b.csv')}: unlisted")


@pytest.mark.parametrize("brk", BREAKS, ids=IDS)
def test_t1_a_denied_blob_is_named_whole(tmp_path: Path, brk: str) -> None:
    """T1: the deny walk names the whole path."""
    repo = world(tmp_path)
    name = f"data/a{brk}b.csv"
    oid = repo.put(name, blob(2))
    repo.adopt(path_entry(name, oid, "research-use"), paths=CSV_GLOB)
    repo.save(name)
    refused(repo.push("origin", "main"), f"{shown(name)}: research-use blob")


@pytest.mark.parametrize("brk", BREAKS, ids=IDS)
def test_t1_inventory_history_lists_the_whole_path(tmp_path: Path, brk: str) -> None:
    """T1: inventory's history section holds the whole path."""
    repo = world(tmp_path)
    repo.put(f"data/a{brk}b.csv", blob(3))
    repo.save(f"data/a{brk}b.csv")
    assert f"{shown(f'data/a{brk}b.csv')}\t64\t" in local_rows(repo)


def test_an_adopt_from_table_history_is_not_split_inside_a_path(tmp_path: Path) -> None:
    """`history_oids` reads `git log --raw`: a break in the path makes no second record."""
    repo = Repo(tmp_path)
    repo.git("config", "--local", "core.quotePath", "false")
    name = "a\u2028: x x x fake.csv"
    repo.write(name, blob(4))
    oid = repo.oid(name)
    repo.stage(name)
    repo.git("commit", "-q", "-m", "c")
    assert hd().history_oids(repo.top, name) == [oid]


# ---- F17: ref names ------------------------------------------------------------------------------


def test_t2_a_branch_named_with_u2028_is_pushed_and_read_whole(tmp_path: Path) -> None:
    """T2: the hook's ref lines are split at newlines and spaces only."""
    repo = world(tmp_path)
    repo.adopt()
    repo.git("checkout", "-q", "-b", "topic\u2028x")
    done = repo.push("origin", "topic\u2028x")
    assert done.returncode == 0, out(done)
    assert "\trefs/heads/topic\u2028x\n" in repo.git("ls-remote", "origin")


def test_t2_the_ref_walk_names_the_branch_whole(tmp_path: Path) -> None:
    """T2: a broken SOURCES.yml on such a branch is reported under its whole name."""
    repo = world(tmp_path)
    repo.adopt()
    repo.git("checkout", "-q", "-b", "topic\u2028x")
    repo.sources({"path": "data/x.xyz"})
    repo.save(SOURCES, message="broken")
    repo.git("checkout", "-q", "main")
    refused(repo.push("origin", "main"), "refs/heads/topic\u2028x: SOURCES.yml:")


# ---- B93: verdict --oid --------------------------------------------------------------------------


def two_versions(tmp_path: Path, store_first: bool) -> tuple[P, str, str]:
    """data/own.csv: an old research-use version, then an own one, both committed."""
    repo = world(tmp_path)
    old = repo.put("data/own.csv", blob(5))
    repo.save("data/own.csv")
    new = repo.put("data/own.csv", blob(6))
    repo.save("data/own.csv")
    entries = [path_entry("data/own.csv", new), old_entry(old)]
    if store_first:
        entries.reverse()
    repo.config({"paths": CSV_GLOB})
    repo.sources(*entries)
    repo.save(HACF_YML, SOURCES, message="adopt")
    return repo, old, new


ORDERS = pytest.mark.parametrize("store_first", [False, True], ids=["path-first", "store-first"])


@ORDERS
def test_t4_validate_accepts_a_store_entry_with_no_store_file(
    tmp_path: Path, store_first: bool
) -> None:
    """T4: MR 3's premise."""
    repo, _old, _new = two_versions(tmp_path, store_first)
    done = repo.cli("validate")
    assert done.returncode == 0, out(done)


@ORDERS
def test_t3_the_old_blob_gets_the_deny_verdict(tmp_path: Path, store_first: bool) -> None:
    """T3: `--oid <old>` answers the deny entry; new and no oid answer the path entry."""
    repo, old, new = two_versions(tmp_path, store_first)
    denied = repo.cli("verdict", "data/own.csv", "--oid", old)
    assert denied.stdout == "data/own.csv: research-use (deny entry set/old.csv)\n"
    assert denied.returncode == 1
    for args in (["--oid", new], []):
        done = repo.cli("verdict", "data/own.csv", *args)
        assert done.stdout == "data/own.csv: own (path entry)\n", out(done)
        assert done.returncode == 0


def test_t3_inventory_history_shows_the_deny_verdict(tmp_path: Path) -> None:
    """T3: the old row is research-use and the new row is own."""
    repo, old, new = two_versions(tmp_path, False)
    rows = local_rows(repo)
    assert f"data/own.csv\t64\t{old}\tresearch-use\n" in rows
    assert f"data/own.csv\t64\t{new}\town\n" in rows


def test_a_published_record_answers_first_and_keeps_its_label() -> None:
    """P442: before a path entry and before another denying entry with the same oid."""
    old, new = "a" * 40, "b" * 40
    document = doc(path_entry("data/own.csv", new), old_entry(old), published_entry(old))
    got = hd().decide(document, "data/own.csv", old, deny_first=True)
    assert got == ("not-covered", "published_path entry data/pub.csv")


def test_without_deny_first_the_path_entry_still_answers() -> None:
    """The default keeps R414's order, for the commit check and any other caller."""
    old, new = "a" * 40, "b" * 40
    for other in (old_entry(old), published_entry(old)):
        document = doc(path_entry("data/own.csv", new), other)
        assert hd().decide(document, "data/own.csv", old) == ("own", "path entry")


def test_the_commit_check_passes_an_own_file_sharing_a_research_use_oid(tmp_path: Path) -> None:
    """P442: the commit check keeps today's order (green before and after)."""
    repo = Repo(tmp_path)
    repo.kit()
    repo.config({"paths": CSV_GLOB})
    repo.sources()
    repo.stage(HACF_YML, SOURCES)
    repo.git("commit", "-q", "-m", "adopt")
    repo.install()
    repo.write("data/s.csv", blob(7))
    oid = repo.oid("data/s.csv")
    repo.sources(path_entry("data/s.csv", oid), path_entry("data/other.csv", oid, "research-use"))
    repo.stage("data/s.csv", SOURCES)
    done = repo.commit()
    assert done.returncode == 0, out(done)


# ---- T5: a project with plain paths only is answered as before -----------------------------------


def test_t5_plain_paths_read_as_before(tmp_path: Path) -> None:
    """T5: the whole text of verdict, inventory and the push check, taken at Start."""
    repo = world(tmp_path)
    oid = repo.put("data/r.csv", blob(8))
    repo.adopt(path_entry("data/r.csv", oid, "research-use"), paths=CSV_GLOB)
    new = repo.put("data/u.csv", blob(9))
    repo.save("data/r.csv", "data/u.csv")

    plain = repo.cli("verdict", "data/r.csv")
    assert (plain.returncode, plain.stdout) == (1, "data/r.csv: research-use (path entry)\n")
    with_oid = repo.cli("verdict", "data/u.csv", "--oid", new)
    assert (with_oid.returncode, with_oid.stdout) == (1, "data/u.csv: unlisted (no entry)\n")

    listed = repo.cli("inventory").stdout
    assert listed.split("## Local only\n")[1] == (
        f"data/r.csv\t64\t{oid}\tresearch-use\ndata/u.csv\t64\t{new}\tunlisted\n"
        "suggested data.paths:\n  data/**/*.csv\n"
    )

    tip = repo.sha()
    done = repo.direct(repo.line())
    assert done.returncode != 0
    assert (
        f"data/r.csv: research-use blob {oid[:10]} is reachable from refs/heads/main\n"
        f"data/u.csv: unlisted (blob {new[:10]}, pushed as refs/heads/main)\n"
    ) in done.stdout, out(done)
    assert tip == repo.sha()


# ---- the branches the fix adds -------------------------------------------------------------------


def test_a_path_that_is_not_utf8_still_blocks_the_push(tmp_path: Path) -> None:
    """The untranslated read fails closed, as the text read did."""
    repo = world(tmp_path)
    repo.adopt(paths=CSV_GLOB)
    with open(bytes(repo.top) + b"/a\xff.csv", "wb") as handle:
        handle.write(blob(10))
    repo.git("add", "-A")
    repo.git("commit", "-q", "-m", "c")
    refused(repo.direct(repo.line()), "git rev-list: UnicodeDecodeError")


def test_ref_lines_split_at_newlines_and_spaces_only() -> None:
    """A ref name holding U+2028 or a form feed is one field; runs of spaces are one break."""
    line = "refs/heads/a\u2028\x0cb  1 refs/heads/c\x85d 2\n\n"
    assert hd()._parse_push_lines(line) == [
        ("refs/heads/a\u2028\x0cb", "1", "refs/heads/c\x85d", "2")
    ]
