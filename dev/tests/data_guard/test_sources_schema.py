"""The SOURCES core: schema, lattice, verdict, mode, deny set, attribution (OPR.99.0.27.2).

Every repository is a temporary `git init`; every object id and hash is computed at run time from
bytes the test generates. Nothing third-party is read, and no 64-hex literal appears here.
"""

from __future__ import annotations

import ast
import hashlib
import importlib.util
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / ".agents" / "scripts" / "hyper_data.py"
SCRIPTS = REPO_ROOT / ".agents" / "scripts"
SCHEMA = "hacf.sources/v1"
CHECKED = {"by": "build-execute", "on": "2026-12-10", "how": "dataset landing page licence field"}
URL = "https://example.org/dataset"


def hd():
    """Load hyper_data.py by path, so a missing file fails the test and not the collection."""
    assert SCRIPT.is_file(), f"missing {SCRIPT}"
    sys.path.insert(0, str(SCRIPTS))
    try:
        spec = importlib.util.spec_from_file_location("hyper_data_under_test", SCRIPT)
        assert spec and spec.loader
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
    finally:
        sys.path.remove(str(SCRIPTS))
    return module


def oid(n: int, fmt: str = "sha1") -> str:
    """A well-formed object id for the format, computed from a counter."""
    return getattr(hashlib, fmt)(f"object-{n}".encode()).hexdigest()


def digest(n: int) -> str:
    """A well-formed sha256 for a store entry."""
    return hashlib.sha256(f"store-{n}".encode()).hexdigest()


def covered(path: str = "data/a.xyz", n: int = 1, **kw: Any) -> dict[str, Any]:
    """A valid `covered` repo entry under CC0 (no attribution needed)."""
    entry = {
        "path": path,
        "git_oid": oid(n),
        "verdict": "covered",
        "licence": "CC0-1.0",
        "quote": "Released under CC0.",
        "url": URL,
        "checked": dict(CHECKED),
    }
    entry.update(kw)
    return entry


def cc_by(path: str = "data/b.xyz", n: int = 2, **kw: Any) -> dict[str, Any]:
    """A valid `covered` repo entry under CC BY 4.0, with its attribution."""
    attribution = {
        "creator": "Ann Author",
        "title": "Set B",
        "licence_url": "https://creativecommons.org/licenses/by/4.0/",
        "modified": False,
    }
    kw.setdefault("attribution", attribution)
    return covered(path, n, licence="CC-BY-4.0", **kw)


def third(verdict: str, path: str = "data/c.xyz", n: int = 3, **kw: Any) -> dict[str, Any]:
    """A research-use or not-covered repo entry."""
    entry = {
        "path": path,
        "git_oid": oid(n),
        "verdict": verdict,
        "doi": "10.0000/example",
        "checked": dict(CHECKED),
    }
    entry.update(kw)
    return entry


def own(glob: str = "outputs/**", **kw: Any) -> dict[str, Any]:
    """An `own` glob entry."""
    entry = {"glob": glob, "verdict": "own", "checked": dict(CHECKED)}
    entry.update(kw)
    return entry


def store(ref: str = "ts/x.xyz", n: int = 4, **kw: Any) -> dict[str, Any]:
    """A research-use store entry."""
    entry = {
        "store": ref,
        "sha256": digest(n),
        "verdict": "research-use",
        "url": URL,
        "checked": dict(CHECKED),
    }
    entry.update(kw)
    return entry


def doc(*entries: dict[str, Any]) -> dict[str, Any]:
    """A whole SOURCES document."""
    return {"schema": SCHEMA, "entries": list(entries)}


def errors(*entries: dict[str, Any], fmt: str = "sha1") -> list[str]:
    """The validation errors of a document made of these entries."""
    return hd().validate_sources(doc(*entries), fmt)


def has(errs: list[str], *needles: str) -> bool:
    """True if one error line holds every needle."""
    return any(all(n in e for n in needles) for e in errs)


def git(top: Path, *args: str, env: dict[str, str] | None = None) -> str:
    """Run git in `top`."""
    out = subprocess.run(
        ["git", *args], cwd=top, capture_output=True, text=True, check=True, env=env
    )
    return out.stdout


def make_repo(tmp_path: Path, fmt: str = "sha1") -> Path:
    """A fresh repository with a local identity."""
    top = tmp_path / "project-a"
    top.mkdir()
    git(top, "init", "-q", f"--object-format={fmt}")
    git(top, "config", "--local", "user.name", "Test")
    git(top, "config", "--local", "user.email", "test@example.invalid")
    return top


def write_sources(top: Path, document: dict[str, Any]) -> None:
    """Write SOURCES.yml."""
    (top / "SOURCES.yml").write_text(yaml.safe_dump(document, sort_keys=False), encoding="utf-8")


def write_hacf(top: Path, data: dict[str, Any] | None) -> None:
    """Write the tracked project config."""
    path = top / ".agents" / "local" / "hacf.yml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump({} if data is None else {"data": data}), encoding="utf-8")


def cli(top: Path, *args: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess:
    """Run hyper_data.py from the repository top."""
    return subprocess.run(
        [sys.executable, "-B", str(SCRIPT), *args],
        cwd=top,
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )


# ---- the schema ---------------------------------------------------------------------------------


def test_a_full_valid_file_has_no_errors() -> None:
    """One of each kind of entry, every key in use, validates clean."""
    entries = [
        covered(),
        cc_by(),
        third("research-use", n=3),
        third("not-covered", "data/d.xyz", 5),
        own(),
        store(),
        {"path": "data/u.xyz", "git_oid": oid(6), "verdict": "unknown"},
    ]
    entries[0].update(cases=["case-1"], provenance="clean-room", sha256=digest(9))
    assert errors(*entries) == []


@pytest.mark.parametrize("extra", ["flavour", "version"])
def test_top_level_keys_are_exactly_schema_and_entries(extra: str) -> None:
    """An unknown or missing top key is named."""
    data = doc(covered())
    data[extra] = 1
    assert has(hd().validate_sources(data, "sha1"), "SOURCES.yml", extra)
    assert has(hd().validate_sources({"schema": SCHEMA}, "sha1"), "entries")


def test_an_unknown_entry_key_is_named() -> None:
    """The error names the key and the entry."""
    errs = errors(covered(colour="red"))
    assert has(errs, "SOURCES.yml: entry 1 (data/a.xyz)", "colour")


@pytest.mark.parametrize(
    "mutate",
    [lambda e: e.pop("path"), lambda e: e.update(store="x/y")],
    ids=["none", "two"],
)
def test_exactly_one_of_path_store_glob(mutate: Any) -> None:
    """None, or two, of path/store/glob is an error."""
    entry = covered()
    mutate(entry)
    assert has(errors(entry), "exactly one of path, store, glob")


def test_glob_only_with_own() -> None:
    """A glob entry with any other verdict is refused."""
    assert has(errors(own(verdict="covered")), "glob", "own")
    assert errors(own()) == []


@pytest.mark.parametrize("bad", ["../x", "/abs/x", "a//b", "a/./b", "", "a/../b", "a\\b"])
@pytest.mark.parametrize("kind", ["path", "store", "glob"])
def test_paths_are_repo_relative_posix(kind: str, bad: str) -> None:
    """No `..`, no absolute path, no empty segment, in a path, a store ref or a glob."""
    if kind == "path":
        entry = covered(bad)
    elif kind == "store":
        entry = store(bad)
    else:
        entry = own(bad)
    assert errors(entry) != []


def test_a_path_entry_needs_a_git_oid_of_the_right_length() -> None:
    """sha1 repos take 40 lowercase hex; sha256 repos take 64."""
    missing = covered()
    del missing["git_oid"]
    assert has(errors(missing), "git_oid")
    assert has(errors(covered(git_oid=oid(1, "sha256"))), "git_oid", "40")
    assert has(errors(covered(git_oid=oid(1).upper())), "git_oid")
    assert has(errors(covered(git_oid="abc")), "git_oid")
    assert errors(covered(git_oid=oid(1, "sha256")), fmt="sha256") == []
    assert has(errors(covered(), fmt="sha256"), "git_oid", "64")


def test_path_sha256_is_optional_but_checked() -> None:
    """A repo entry may carry a sha256; a malformed one is an error."""
    assert errors(covered(sha256=digest(1))) == []
    assert has(errors(covered(sha256="beef")), "sha256")


def test_store_entries_need_a_sha256() -> None:
    """A store entry without a 64-hex sha256 is refused."""
    entry = store()
    del entry["sha256"]
    assert has(errors(entry), "sha256")
    assert has(errors(store(sha256=digest(1).upper())), "sha256")
    assert has(errors(store(sha256="beef")), "sha256")


def test_store_git_oid_is_one_oid_or_a_non_empty_list() -> None:
    """A store entry's git_oid may be a string or a list of oids; empty or malformed is refused."""
    assert errors(store(git_oid=oid(1))) == []
    assert errors(store(git_oid=[oid(1), oid(2)])) == []
    assert has(errors(store(git_oid=[])), "git_oid")
    assert has(errors(store(git_oid=[oid(1), "zz"])), "git_oid")
    assert has(errors(store(git_oid=7)), "git_oid")


def test_unknown_is_valid_and_a_bad_verdict_is_not() -> None:
    """R403: `unknown` needs nothing more; any other word is refused."""
    assert errors({"path": "data/u.xyz", "git_oid": oid(1), "verdict": "unknown"}) == []
    assert has(errors(covered(verdict="maybe")), "verdict")
    bare = covered()
    del bare["verdict"]
    assert has(errors(bare), "verdict")


@pytest.mark.parametrize("field", ["licence", "quote", "url"])
def test_covered_needs_licence_quote_and_url(field: str) -> None:
    """Each of the three, absent, is its own error."""
    entry = covered()
    del entry[field]
    assert has(errors(entry), field) or has(errors(entry), "doi or url")


@pytest.mark.parametrize(
    "licence", ["GPL-3.0-only", "CC-BY-SA-4.0", "CC-BY-3.0", "BSL-1.1", "bsl-1.0", "MIT AND ISC"]
)
def test_covered_licence_must_be_safe_for_data(licence: str) -> None:
    """The exact-match rule of hyper_licences, not a second list."""
    assert has(errors(covered(licence=licence)), "licence", "not safe")


@pytest.mark.parametrize("licence", ["CC0-1.0", "MIT", "BSL-1.0", "MIT OR GPL-3.0-only"])
def test_covered_accepts_safe_licences(licence: str) -> None:
    """Code-and-data ids, and an OR with a safe part, pass."""
    assert errors(covered(licence=licence)) == []


@pytest.mark.parametrize("field", ["creator", "title", "licence_url", "modified"])
def test_cc_by_needs_each_attribution_field(field: str) -> None:
    """A CC BY entry names creator, title, licence_url and modified."""
    entry = cc_by()
    del entry["attribution"][field]
    assert has(errors(entry), "attribution", field)
    gone = cc_by()
    del gone["attribution"]
    assert has(errors(gone), "attribution")


def test_attribution_modified_is_a_bool_and_true_when_derived() -> None:
    """R413: `modified` must be true when `derived_from` is set."""
    assert has(errors(cc_by(attribution=_attr(modified="no"))), "modified")
    base = covered("data/raw.xyz", 7)
    derived = cc_by(derived_from=["data/raw.xyz"])
    assert has(errors(base, derived), "modified", "true")
    ok = cc_by(derived_from=["data/raw.xyz"], attribution=_attr(modified=True))
    assert errors(base, ok) == []


def _attr(**kw: Any) -> dict[str, Any]:
    attr = {
        "creator": "Ann",
        "title": "Set",
        "licence_url": "https://example.org/l",
        "modified": False,
    }
    attr.update(kw)
    return attr


@pytest.mark.parametrize("verdict", ["covered", "research-use", "not-covered"])
def test_third_party_verdicts_need_a_doi_or_url(verdict: str) -> None:
    """Neither doi nor url is an error; either one alone passes."""
    entry = covered() if verdict == "covered" else third(verdict)
    entry.pop("url", None)
    entry.pop("doi", None)
    assert has(errors(entry), "doi or url")
    entry["doi"] = "10.0000/example"
    assert not has(errors(entry), "doi or url")


@pytest.mark.parametrize("which", ["covered", "own", "research-use", "not-covered"])
def test_checked_is_required_on_every_verdict_but_unknown(which: str) -> None:
    """The record of who checked, when and how."""
    entry = {
        "covered": covered(),
        "own": own(),
        "research-use": third("research-use"),
        "not-covered": third("not-covered"),
    }[which]
    del entry["checked"]
    assert has(errors(entry), "checked")


def test_checked_fields_and_date() -> None:
    """by, on and how are all needed; `on` is an ISO date (text or YAML date)."""
    assert has(errors(covered(checked={"by": "x", "on": "2026-12-10"})), "checked", "how")
    assert has(errors(covered(checked={**CHECKED, "on": "tomorrow"})), "checked", "on")
    assert has(errors(covered(checked={**CHECKED, "on": "2026-13-40"})), "checked", "on")
    assert errors(covered(checked={**CHECKED, "on": "2026-12-10"})) == []
    import datetime

    assert errors(covered(checked={**CHECKED, "on": datetime.date(2026, 12, 10)})) == []


def test_derived_from_names_other_entries_and_never_cycles() -> None:
    """A path or a store ref resolves; a missing name, a cycle and a self-reference are errors."""
    a = covered("data/a.xyz", 1)
    assert has(errors(covered(derived_from=["data/none.xyz"])), "derived_from", "data/none.xyz")
    ok = third("research-use", "data/d.xyz", 5, derived_from=["data/a.xyz", "ts/x.xyz"])
    assert errors(a, store(), ok) == []
    left = covered("data/l.xyz", 8, derived_from=["data/r.xyz"])
    right = covered("data/r.xyz", 9, derived_from=["data/l.xyz"])
    assert has(errors(left, right), "cycle")
    assert has(errors(covered(derived_from=["data/a.xyz"])), "cycle")


def test_duplicates_are_errors() -> None:
    """A repeated path, store ref or glob."""
    assert has(errors(covered(), covered(n=2)), "duplicate", "data/a.xyz")
    assert has(errors(store(), store(n=5)), "duplicate", "ts/x.xyz")
    assert has(errors(own(), own()), "duplicate", "outputs/**")


def test_a_shared_git_oid_is_allowed_only_when_both_deny() -> None:
    """R406: a path entry and a store entry with one oid must both deny."""
    shared = oid(11)
    assert has(errors(covered(git_oid=shared), store(git_oid=shared)), "git_oid", "shared")
    both = third("research-use", "data/d.xyz", 11)
    assert errors(both, store(git_oid=shared)) == []
    nc = third("not-covered", "data/d.xyz", 11)
    assert errors(nc, store(git_oid=[shared])) == []


def test_allow_overlap_only_on_globs() -> None:
    """R414: `allow_overlap` belongs to glob entries and is a bool."""
    assert has(errors(covered(allow_overlap=True)), "allow_overlap")
    assert errors(own(allow_overlap=True)) == []
    assert has(errors(own(allow_overlap="yes")), "allow_overlap")


# ---- the effective verdict ----------------------------------------------------------------------


def effective(*entries: dict[str, Any]) -> dict[str, str]:
    """Effective verdicts by entry key."""
    return hd().effective_verdicts(doc(*entries))


def test_effective_is_the_worst_of_own_and_sources() -> None:
    """C3: unknown < not-covered < research-use < covered = own."""
    src = third("research-use", "data/raw.xyz", 20)
    derived = cc_by("data/d.xyz", 21, derived_from=["data/raw.xyz"])
    derived["attribution"]["modified"] = True
    assert effective(src, derived)["data/d.xyz"] == "research-use"
    assert effective(covered("data/s.xyz", 22), own("outputs/**"))["data/s.xyz"] == "covered"
    mine = {
        "path": "data/m.xyz",
        "git_oid": oid(23),
        "verdict": "own",
        "checked": dict(CHECKED),
        "derived_from": ["data/s.xyz"],
    }
    assert effective(covered("data/s.xyz", 22), mine)["data/m.xyz"] == "covered"


@pytest.mark.parametrize(
    ("low", "high"),
    [
        ("unknown", "not-covered"),
        ("not-covered", "research-use"),
        ("research-use", "covered"),
    ],
)
def test_the_order_of_the_lattice(low: str, high: str) -> None:
    """A source of the lower rank pulls a higher entry down, never the reverse."""

    def make(verdict: str, path: str, n: int, **kw: Any) -> dict[str, Any]:
        if verdict == "covered":
            return covered(path, n, **kw)
        if verdict == "unknown":
            return {"path": path, "git_oid": oid(n), "verdict": "unknown", **kw}
        return third(verdict, path, n, **kw)

    pulled = effective(
        make(low, "data/l.xyz", 30), make(high, "data/h.xyz", 31, derived_from=["data/l.xyz"])
    )
    assert pulled["data/h.xyz"] == low
    kept = effective(
        make(high, "data/h.xyz", 31), make(low, "data/l.xyz", 30, derived_from=["data/h.xyz"])
    )
    assert kept["data/l.xyz"] == low


def test_a_three_level_chain_takes_the_worst_at_the_bottom() -> None:
    """A <- B <- C: the worst of all three reaches A."""
    c = third("not-covered", "data/c.xyz", 40)
    b = covered("data/b.xyz", 41, derived_from=["data/c.xyz"])
    a = covered("data/a.xyz", 42, derived_from=["data/b.xyz"])
    assert effective(a, b, c) == {
        "data/a.xyz": "not-covered",
        "data/b.xyz": "not-covered",
        "data/c.xyz": "not-covered",
    }


def test_a_cycle_does_not_hang_the_lattice() -> None:
    """Validate reports it; effective_verdicts still returns."""
    left = covered("data/l.xyz", 50, derived_from=["data/r.xyz"])
    right = third("research-use", "data/r.xyz", 51, derived_from=["data/l.xyz"])
    got = effective(left, right)
    assert got["data/l.xyz"] == "research-use"


def test_a_missing_source_counts_as_unknown() -> None:
    """A derived_from that names nothing is the worst verdict."""
    assert effective(covered(derived_from=["data/none.xyz"]))["data/a.xyz"] == "unknown"


# ---- verdict ------------------------------------------------------------------------------------


def decide(document: dict[str, Any], path: str, **kw: Any) -> tuple[str, str]:
    """The (verdict, how) of a path."""
    return hd().decide(document, path, **kw)


def test_a_path_entry_decides_and_beats_a_glob() -> None:
    """R414: the per-file entry wins over an `own` glob that also matches."""
    document = doc(own(), third("research-use", "outputs/raw.xyz", 60))
    assert decide(document, "outputs/raw.xyz")[0] == "research-use"
    assert decide(document, "outputs/other.txt")[0] == "own"


def test_an_oid_finds_an_entry_when_the_path_is_not_listed() -> None:
    """`--oid` looks up git_oid on path entries, and in store lists."""
    document = doc(covered(), store(git_oid=[oid(70), oid(71)]))
    assert decide(document, "moved/elsewhere.xyz", oid=oid(1))[0] == "covered"
    assert decide(document, "moved/elsewhere.xyz", oid=oid(71))[0] == "research-use"
    assert decide(document, "moved/elsewhere.xyz", oid=oid(99))[0] == "unlisted"
    assert decide(document, "moved/elsewhere.xyz")[0] == "unlisted"


def test_a_glob_over_data_paths_needs_allow_overlap() -> None:
    """R414: the glob does not cover a data.paths path unless the entry opts in."""
    paths = ("data/**",)
    assert decide(doc(own("data/**")), "data/a.xyz", data_paths=paths)[0] == "unlisted"
    assert (
        decide(doc(own("data/**", allow_overlap=True)), "data/a.xyz", data_paths=paths)[0] == "own"
    )
    assert decide(doc(own("outputs/**")), "outputs/a.xyz", data_paths=paths)[0] == "own"


def test_verdict_cli_prints_the_line_and_the_exit_code(tmp_path: Path) -> None:
    """Exit 0 for covered and own, 1 otherwise; the line names the path and how."""
    top = make_repo(tmp_path)
    write_sources(
        top,
        doc(
            covered(),
            third("research-use", "data/c.xyz", 3),
            own(),
            {"path": "data/u.xyz", "git_oid": oid(6), "verdict": "unknown"},
        ),
    )
    good = cli(top, "verdict", "data/a.xyz")
    assert good.returncode == 0 and good.stdout.startswith("data/a.xyz: covered (")
    assert cli(top, "verdict", "outputs/z.txt").returncode == 0
    assert cli(top, "verdict", "data/c.xyz").returncode == 1
    assert cli(top, "verdict", "data/u.xyz").stdout.startswith("data/u.xyz: unknown (")
    bad = cli(top, "verdict", "data/none.xyz")
    assert bad.returncode == 1 and bad.stdout.startswith("data/none.xyz: unlisted (")
    by_oid = cli(top, "verdict", "renamed/a.xyz", "--oid", oid(1))
    assert by_oid.returncode == 0 and "covered" in by_oid.stdout


def test_verdict_cli_applies_the_data_paths_rule(tmp_path: Path) -> None:
    """The tracked hacf.yml's data.paths decides the overlap."""
    top = make_repo(tmp_path)
    write_hacf(top, {"paths": ["data/**"]})
    write_sources(top, doc(own("data/**")))
    assert cli(top, "verdict", "data/a.xyz").returncode == 1
    write_sources(top, doc(own("data/**", allow_overlap=True)))
    assert cli(top, "verdict", "data/a.xyz").returncode == 0


# ---- the guarded set ----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("glob", "path", "want"),
    [
        ("data/**", "data/a.xyz", True),
        ("data/**", "data/x/y/a.xyz", True),
        ("data/**", "other/a.xyz", False),
        ("data/**/*.xyz", "data/x/a.xyz", True),
        ("data/**/*.xyz", "data/x/a.txt", False),
        ("data/*.xyz", "data/a.xyz", True),
        ("*.xyz", "a.xyz", True),
    ],
)
def test_data_paths_globs(glob: str, path: str, want: bool) -> None:
    """`**` matches across `/`; the rest is fnmatch-like."""
    assert hd().guarded(path, doc(), (glob,)) is want


def test_a_listed_path_is_guarded_and_a_missing_config_guards_only_those(tmp_path: Path) -> None:
    """Listed paths are always guarded; a repo with no hacf.yml has no data.paths."""
    mod = hd()
    assert mod.guarded("data/a.xyz", doc(covered()), ()) is True
    assert mod.guarded("data/z.xyz", doc(covered()), ()) is False
    top = make_repo(tmp_path)
    assert mod.data_paths(top) == ()
    write_hacf(top, None)
    assert mod.data_paths(top) == ()
    write_hacf(top, {"paths": ["data/**", "raw/*.xyz"]})
    assert mod.data_paths(top) == ("data/**", "raw/*.xyz")


# ---- the mode table -----------------------------------------------------------------------------


def clean_env(tmp_path: Path, global_value: str | None = None) -> dict[str, str]:
    """An environment whose global and system git config are known files."""
    import os

    gl = tmp_path / "global.gitconfig"
    gl.write_text(
        "" if global_value is None else f"[hacf]\n\tdataGuard = {global_value}\n", encoding="utf-8"
    )
    env = dict(os.environ)
    env.update(GIT_CONFIG_GLOBAL=str(gl), GIT_CONFIG_NOSYSTEM="1", HOME=str(tmp_path))
    return env


@pytest.mark.parametrize("tracked", [None, "warn", "on"])
@pytest.mark.parametrize(
    ("local", "want_local"),
    [(None, None), ("on", ("on", "on")), ("off", ("off", "off")), ("banana", None)],
)
def test_the_mode_table(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    tracked: str | None,
    local: str | None,
    want_local: tuple[str, str] | None,
) -> None:
    """R402: tracked warn|on (absent = on), local on/off, anything else ignored."""
    for key, value in clean_env(tmp_path).items():
        monkeypatch.setenv(key, value)
    top = make_repo(tmp_path)
    write_hacf(top, None if tracked is None else {"guard": tracked})
    if local is not None:
        git(top, "config", "--local", "hacf.dataGuard", local)
    commit, push, where = hd().mode(top)
    if want_local is not None:
        assert (commit, push) == want_local
    else:
        assert (commit, push) == (tracked or "on", "on")
    if local == "banana":
        assert "banana" in where and "ignored" in where
    if local in ("on", "off"):
        assert "--local" in where
    if local is None:
        assert "tracked" in where or "default" in where


def test_a_global_off_is_ignored(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """R402: `git config --global hacf.dataGuard off` relaxes nothing."""
    for key, value in clean_env(tmp_path, global_value="off").items():
        monkeypatch.setenv(key, value)
    top = make_repo(tmp_path)
    assert git(top, "config", "--global", "--get", "hacf.dataGuard").strip() == "off"
    assert hd().mode(top)[:2] == ("on", "on")
    write_hacf(top, {"guard": "warn"})
    assert hd().mode(top)[:2] == ("warn", "on")


def test_a_bad_tracked_guard_value_is_a_config_error(tmp_path: Path) -> None:
    """Any tracked value but warn or on exits 2."""
    top = make_repo(tmp_path)
    write_hacf(top, {"guard": "banana"})
    mod = hd()
    with pytest.raises(mod.ConfigError):
        mod.mode(top)
    out = cli(top, "mode", env=clean_env(tmp_path))
    assert out.returncode == 2


def test_mode_cli_prints_both_modes(tmp_path: Path) -> None:
    """`mode` prints commit, push and where, for the hooks of later slices."""
    top = make_repo(tmp_path)
    write_hacf(top, {"guard": "warn"})
    out = cli(top, "mode", env=clean_env(tmp_path))
    assert out.returncode == 0
    assert "commit=warn" in out.stdout and "push=on" in out.stdout


def test_hyper_data_reads_the_local_scope_only() -> None:
    """R402, MR-11: the only git config read for hacf.dataGuard is `--local`."""
    source = SCRIPT.read_text(encoding="utf-8")
    assert "--local" in source
    for banned in ("--global", "--system", "--worktree", "--file"):
        assert banned not in source


# ---- the deny set -------------------------------------------------------------------------------


def test_the_deny_set() -> None:
    """Every oid of research-use, not-covered and store entries; never covered or own."""
    document = doc(
        covered(),
        third("research-use", "data/c.xyz", 3),
        third("not-covered", "data/d.xyz", 5),
        own(),
        store(git_oid=[oid(7), oid(8)]),
        store("ts/y.xyz", 9, git_oid=oid(10)),
        store("ts/z.xyz", 12),
    )
    assert hd().deny_set(document) == {oid(3), oid(5), oid(7), oid(8), oid(10)}


# ---- attribution --------------------------------------------------------------------------------


def rendered(*entries: dict[str, Any]) -> str:
    """The attribution file for these entries."""
    return hd().render_attribution(doc(*entries))


def test_attribution_render_is_fixed_and_sorted() -> None:
    """R413: heading, one sorted line per CC BY entry, the closing sentence."""
    later = cc_by("data/z.xyz", 2)
    later["attribution"]["modified"] = True
    later["attribution"]["title"] = "Set Z"
    earlier = cc_by("data/a.xyz", 3)
    earlier["attribution"]["title"] = "Set A"
    del earlier["url"]
    earlier["doi"] = "10.0000/set-a"
    text = rendered(later, covered("data/m.xyz", 4), earlier)
    assert text == (
        "# Data attribution\n\n"
        "- Set A by Ann Author, CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/), "
        "10.0000/set-a\n"
        "- Set Z by Ann Author, CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/), "
        f"{URL}, modified\n\n"
        "Generated by hyper_data.py attribution from SOURCES.yml; do not edit.\n"
    )


def test_attribution_is_empty_without_a_cc_by_entry() -> None:
    """No covered data_only entry means nothing to render."""
    assert rendered(covered(), third("research-use")) == ""


def test_attribution_cli_and_check(tmp_path: Path) -> None:
    """`attribution` prints; `--check` is 0 when equal, 1 (with a diff) when not."""
    top = make_repo(tmp_path)
    write_sources(top, doc(cc_by()))
    out = cli(top, "attribution")
    assert out.returncode == 0 and out.stdout.startswith("# Data attribution")
    assert cli(top, "attribution", "--check").returncode == 1  # file absent but needed
    (top / "DATA_ATTRIBUTION.md").write_text(out.stdout, encoding="utf-8")
    assert cli(top, "attribution", "--check").returncode == 0
    (top / "DATA_ATTRIBUTION.md").write_text(out.stdout + "extra line\n", encoding="utf-8")
    differs = cli(top, "attribution", "--check")
    assert differs.returncode == 1 and "extra line" in differs.stdout


def test_attribution_check_with_nothing_to_attribute(tmp_path: Path) -> None:
    """No CC BY entry and no file is fine; a stray file is a difference."""
    top = make_repo(tmp_path)
    write_sources(top, doc(covered()))
    assert cli(top, "attribution", "--check").returncode == 0
    (top / "DATA_ATTRIBUTION.md").write_text("stale\n", encoding="utf-8")
    assert cli(top, "attribution", "--check").returncode == 1


# ---- the hacf.yml data block --------------------------------------------------------------------


@pytest.mark.parametrize(
    "block",
    [{"guard": "warn", "paths": ["data/**"], "project_id": "project-a"}, {"guard": "on"}, {}],
)
def test_a_good_data_block_validates(tmp_path: Path, block: dict[str, Any]) -> None:
    """guard, paths and project_id are the only keys."""
    top = make_repo(tmp_path)
    write_sources(top, doc(covered()))
    write_hacf(top, block)
    assert cli(top, "validate").returncode == 0


@pytest.mark.parametrize(
    ("block", "needle"),
    [
        ({"colour": 1}, "colour"),
        ({"guard": "banana"}, "guard"),
        ({"paths": "data/**"}, "paths"),
        ({"paths": [1]}, "paths"),
        ({"project_id": "a/b"}, "project_id"),
        ({"project_id": ".."}, "project_id"),
        ({"project_id": ""}, "project_id"),
    ],
)
def test_a_bad_data_block_is_reported(tmp_path: Path, block: dict[str, Any], needle: str) -> None:
    """Validate names the file, the key and the problem."""
    top = make_repo(tmp_path)
    write_sources(top, doc(covered()))
    write_hacf(top, block)
    out = cli(top, "validate")
    assert out.returncode == 1
    assert ".agents/local/hacf.yml" in out.stdout and needle in out.stdout


# ---- the command line, exit codes and sources ---------------------------------------------------


def test_validate_exit_codes_and_lines(tmp_path: Path) -> None:
    """0 clean; 1 with one `SOURCES.yml: entry <n> (<key>): ...` line per error."""
    top = make_repo(tmp_path)
    write_sources(top, doc(covered()))
    assert cli(top, "validate").returncode == 0
    write_sources(top, doc(covered(), covered("data/b.xyz", 2, licence="GPL-3.0-only")))
    bad = cli(top, "validate")
    assert bad.returncode == 1
    assert re.search(r"^SOURCES\.yml: entry 2 \(data/b\.xyz\): ", bad.stdout, re.MULTILINE)


def test_validate_on_a_sha256_repository(tmp_path: Path) -> None:
    """The oid length follows the repository's object format."""
    try:
        top = make_repo(tmp_path, "sha256")
    except subprocess.CalledProcessError:
        pytest.skip("this git cannot make an --object-format=sha256 repository")
    write_sources(top, doc(covered(git_oid=oid(1, "sha256"))))
    assert cli(top, "validate").returncode == 0
    write_sources(top, doc(covered()))
    assert cli(top, "validate").returncode == 1


def test_a_missing_sources_file_is_a_config_error(tmp_path: Path) -> None:
    """No SOURCES.yml exits 2, naming the path."""
    top = make_repo(tmp_path)
    out = cli(top, "validate")
    assert out.returncode == 2 and "SOURCES.yml" in out.stdout + out.stderr


def test_usage_errors_exit_2(tmp_path: Path) -> None:
    """No subcommand, or an unknown one."""
    top = make_repo(tmp_path)
    for args in ((), ("frobnicate",)):
        out = cli(top, *args)
        assert out.returncode == 2 and "usage" in out.stderr.lower()


def test_a_newer_schema_exits_3_with_the_upgrade_message(tmp_path: Path) -> None:
    """A schema above v1 means the script is older than the file."""
    top = make_repo(tmp_path)
    write_sources(top, {"schema": "hacf.sources/v2", "entries": []})
    out = cli(top, "validate")
    assert out.returncode == 3
    assert "SOURCES.yml schema hacf.sources/v2 is newer than this script; upgrade the HACF kit" in (
        out.stdout + out.stderr
    )


def test_a_git_error_exits_3(tmp_path: Path) -> None:
    """A revision git cannot show, and a directory that is no repository."""
    top = make_repo(tmp_path)
    write_sources(top, doc(covered()))
    assert cli(top, "validate", "--rev", "no-such-rev").returncode == 3
    outside = tmp_path / "plain"
    outside.mkdir()
    assert cli(outside, "validate").returncode == 3


def test_rev_and_index_read_other_copies(tmp_path: Path) -> None:
    """`--rev` reads a commit's SOURCES.yml, `--index` the staged one; the work tree is not read."""
    top = make_repo(tmp_path)
    write_sources(top, doc(covered()))
    git(top, "add", "SOURCES.yml")
    git(top, "commit", "-q", "-m", "add sources")
    write_sources(top, doc(covered(licence="GPL-3.0-only")))
    assert cli(top, "validate").returncode == 1
    assert cli(top, "validate", "--rev", "HEAD").returncode == 0
    git(top, "add", "SOURCES.yml")
    assert cli(top, "validate", "--index").returncode == 1
    assert cli(top, "verdict", "data/a.xyz", "--rev", "HEAD").returncode == 0


def test_a_missing_pyyaml_exits_3(tmp_path: Path) -> None:
    """With `yaml` blocked, one line and exit 3."""
    top = make_repo(tmp_path)
    shim = tmp_path / "shim"
    shim.mkdir()
    (shim / "sitecustomize.py").write_text(
        "import sys\nsys.modules['yaml'] = None\n", encoding="utf-8"
    )
    import os

    env = dict(os.environ, PYTHONPATH=str(shim))
    out = cli(top, "validate", env=env)
    assert out.returncode == 3
    assert "hyper_data: PyYAML is missing (exit 3)" in out.stdout + out.stderr


def test_no_error_message_carries_file_content(tmp_path: Path) -> None:
    """A broken SOURCES.yml is reported by path and line only, never by its text."""
    top = make_repo(tmp_path)
    sentinel = "SENTINEL-" + hashlib.sha1(b"seed").hexdigest()[:12]
    (top / "SOURCES.yml").write_text(
        f"schema: {SCHEMA}\nentries:\n  - path: [{sentinel}\n    verdict: covered\n",
        encoding="utf-8",
    )
    out = cli(top, "validate")
    assert out.returncode == 1
    assert sentinel not in out.stdout + out.stderr
    assert "SOURCES.yml" in out.stdout and "line" in out.stdout
    write_sources(top, doc(covered()))
    odd = doc(covered(**{sentinel: 1}))
    write_sources(top, odd)
    assert cli(top, "validate").returncode == 1


# ---- the static checks --------------------------------------------------------------------------


def test_no_network_no_history_rewrite() -> None:
    """MR 3: no network module or fetcher, no history-rewriting string, no shell.

    P302: `hashlib` left this ban in slice 03; test_adopt.py pins it to sha256 only.
    """
    source = SCRIPT.read_text(encoding="utf-8")
    banned = {"urllib", "http", "socket", "requests", "ftplib", "smtplib"}
    imported: set[str] = set()
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            imported.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported.add(node.module.split(".")[0])
    assert imported & banned == set()
    assert not re.search(r"\b(curl|wget)\b", source)
    for text in ("filter-branch", "filter-repo", "push --force", "update-ref -d", "shell=True"):
        assert text not in source, text
    for word in ('"push"', "'push'", '"update-ref"', "'update-ref'", '"fetch"', "'fetch'"):
        assert word not in source, word


def test_no_64_hex_literal_in_this_test() -> None:
    """ADR-0043's export scan: every hash here is computed."""
    assert not re.search(r"\b[0-9a-f]{64}\b", Path(__file__).read_text(encoding="utf-8"))
