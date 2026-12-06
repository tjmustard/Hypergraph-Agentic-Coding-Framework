"""The pre-ship scanner, and its parity with the release export's scan (OPR.99.0.24.2).

The repository, the profile and the digest file are synthetic and built under tmp_path; no real
digest file or profile is read. Every planted string is built from fragments.
"""

from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import stat
import subprocess
import sys
import tarfile
import types
from pathlib import Path

import pytest
import yaml
from conftest import REPO_ROOT

SCANNER = REPO_ROOT / "openrig" / "hacf" / "bin" / "hacf-payload-scan.py"
EXPORT = REPO_ROOT / "dev" / "release_export.py"

PRIVATE = "zz-synthetic" + "-private"
PLANTS = {
    "strict": "see /" + "home/" + "someone/notes\n",
    "window": f"the {PRIVATE} thing\n",
    "raw-key": '{"' + "request_" + 'id": 1}\n',
    "email": "mail nobody" + "@" + "corp-synthetic.io now\n",
}
EXPECTED = {"strict": "home-dir", "window": "syn-private", "raw-key": "raw-key", "email": "email"}
CASES = [tuple(PLANTS), *((name,) for name in PLANTS), ()]

PROFILE = """\
schema: hacf.release-export/v2
base: "0000000000000000000000000000000000000000"
required_digest_labels:
  - syn-private
identity:
  name: Synthetic
  email_from: base
releases:
  - version: 0.0.1
    source: "0000000000000000000000000000000000000000"
exclude: []
expected_skips: []
top_level: []
# The scan: the same shapes as the tracked profile.
scan:
  strict:
    - label: home-dir # the Linux home root
      literal: "\\x2Fhome/"
    - label: users-dir
      literal: "\\x2FUsers/"
  strict_keys:
    - request_id
  email_allowlist:
    - example.com
    - "*.invalid"
    - 'ok@corp-synthetic.test' # one address
  advisory:
    - label: initials
      regex: "\\\\bZZ\\\\b"
allowlist: []
"""


def window(literal: str, label: str, level: str = "strict") -> str:
    """Window."""
    data = literal.encode()
    return f"window {hashlib.sha256(data).hexdigest()} {len(data)} {label} {level}\n"


@pytest.fixture
def digests(tmp_path: Path) -> Path:
    """Digests."""
    path = tmp_path / "digests"
    path.write_text("# synthetic\n" + window(PRIVATE, "syn-private"))
    return path


def environment(tmp_path: Path) -> dict[str, str]:
    """No digest file unless a case names one: a temp HOME and config, no variable."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.pop("HACF_EXPORT_DIGESTS", None)
    env.update(
        HOME=str(tmp_path / "no-home"),
        XDG_CONFIG_HOME=str(tmp_path / "no-config"),
        PYTHONDONTWRITEBYTECODE="1",
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
    )
    return env


def run(argv: list[str], tmp_path: Path, **env: str) -> subprocess.CompletedProcess:
    """Run."""
    return subprocess.run(
        [sys.executable, *argv],
        capture_output=True,
        text=True,
        env={**environment(tmp_path), **env},
        timeout=120,
        check=False,
    )


def scan(tmp_path: Path, *tars: Path, **options: object) -> tuple[int, dict]:
    """Scan."""
    argv = [str(SCANNER)]
    for tar in tars:
        argv += ["--tar", str(tar)]
    for name, value in options.items():
        argv += [f"--{name}", str(value)]
    done = run([*argv, "--json"], tmp_path)
    assert done.stderr == "", done.stderr
    return done.returncode, json.loads(done.stdout)


def build_repo(tmp_path: Path, files: dict[str, str]) -> Path:
    """A synthetic repository of `files`, committed, with the synthetic profile."""
    root = tmp_path / "synthetic"
    (root / "dev").mkdir(parents=True)
    (root / "dev" / "release_export.yml").write_text(PROFILE)
    for name, text in files.items():
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        (root / name).write_text(text)
    env = environment(tmp_path)
    identity = ["-c", "user.name=a", "-c", "user.email=a@example.com"]
    for args in (["init", "-q"], ["add", "-A"], [*identity, "commit", "-q", "-m", "c"]):
        subprocess.run(["git", "-C", str(root), *args], env=env, check=True)
    return root


def archive(root: Path, tmp_path: Path) -> Path:
    """Archive."""
    out = tmp_path / "head.tar"
    subprocess.run(
        ["git", "-C", str(root), "archive", "--format=tar", f"--output={out}", "HEAD"], check=True
    )
    return out


def export_verdict(done: subprocess.CompletedProcess) -> tuple[str, set[str]]:
    """The release export's verdict and failing labels, in the scanner's terms."""
    labels = set()
    for line in done.stdout.splitlines():
        match = re.match(r"FAIL (private address \(digest [^)]*\)|\S+)  ", line)
        if match:
            labels.add("email" if match[1].startswith("email:") else match[1])
    result = {0: "clean", 1: "hit", 3: "unknown"}[done.returncode]
    return result, labels


@pytest.mark.parametrize("plants", CASES, ids=["+".join(c) or "none" for c in CASES])
def test_parity_with_the_release_export(tmp_path: Path, digests: Path, plants: tuple) -> None:
    """Parity with the release export."""
    files = {"clean.txt": "nothing to see\n"}
    files.update({f"plant-{name}.txt": PLANTS[name] for name in plants})
    root = build_repo(tmp_path, files)
    profile = root / "dev" / "release_export.yml"

    export = run(
        [
            str(EXPORT),
            "--repo",
            str(root),
            "--profile",
            str(profile),
            "scan",
            "--tree",
            "head",
            "--digests",
            str(digests),
        ],
        tmp_path,
    )
    code, report = scan(tmp_path, archive(root, tmp_path), profile=profile, digests=digests)

    verdict, labels = export_verdict(export)
    assert (report["result"], set(report["labels"])) == (verdict, labels), export.stdout
    assert labels == {EXPECTED[name] for name in plants}
    assert code == export.returncode
    assert report["profile"] == "hacf"
    assert report["files"] == len(files) + 1  # and the profile
    assert PRIVATE not in json.dumps(report) and "corp-synthetic" not in json.dumps(report)
    print(f"PARITY {'+'.join(plants) or 'none'}: {report['result']} {sorted(report['labels'])}")


def test_parity_without_a_digest_file_is_unknown(tmp_path: Path) -> None:
    """Parity without a digest file is unknown."""
    root = build_repo(tmp_path, {"clean.txt": "x\n"})
    profile = root / "dev" / "release_export.yml"
    export = run(
        [str(EXPORT), "--repo", str(root), "--profile", str(profile), "scan", "--tree", "head"],
        tmp_path,
    )
    code, report = scan(tmp_path, archive(root, tmp_path), profile=profile)
    assert export.returncode == code == 3
    assert report == {"result": "unknown", "profile": "hacf", "files": 0, "labels": []}


def tar_of(path: Path, files: dict[str, bytes], links: dict[str, str] | None = None) -> Path:
    """Tar of."""
    import io

    with tarfile.open(path, "w") as tar:
        for name, data in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        for name, target in (links or {}).items():
            info = tarfile.TarInfo(name)
            info.type = tarfile.SYMTYPE
            info.linkname = target
            tar.addfile(info)
    return path


def test_the_base_rules_apply_without_a_profile(tmp_path: Path, digests: Path) -> None:
    """No profile: no raw keys and no email allowlist, so even an example address is a hit."""
    tar = tar_of(tmp_path / "a.tar", {"a": PLANTS["raw-key"].encode(), "b": b"x@example.com\n"})
    code, report = scan(tmp_path, tar, digests=digests)
    assert (code, report) == (
        1,
        {"result": "hit", "profile": "base", "files": 2, "labels": ["email"]},
    )


def with_rows(exclude: str = "", allow: str = "") -> str:
    """The synthetic profile with exclude and allowlist rows."""
    text = PROFILE
    if exclude:
        text = text.replace("exclude: []\n", "exclude:\n" + exclude)
    if allow:
        text = text.replace("allowlist: []\n", "allowlist:\n" + allow)
    return text


EXCLUDE = '  - path: missions/\n    reason: "private records"\n    versions: all\n'


def allow_row(path: str, count: int, pattern: str = "home-dir") -> str:
    """Allow row."""
    return (
        f"  - path: {path}\n    pattern: {pattern}\n    count: {count}\n"
        '    reason: "synthetic"\n    versions: all\n'
    )


GENERIC = "".join(PLANTS[name] for name in ("strict", "raw-key", "email"))


def test_generic_rules_spare_unpublished_paths_but_digests_do_not(
    tmp_path: Path, digests: Path
) -> None:
    """P194: under an exclude row only the digest literals and private addresses refuse."""
    profile = tmp_path / "profile.yml"
    profile.write_text(with_rows(exclude=EXCLUDE))
    spared = tar_of(tmp_path / "a.tar", {"missions/m/notes.md": GENERIC.encode()})
    code, report = scan(tmp_path, spared, profile=profile, digests=digests)
    assert (code, report["result"], report["labels"], report["files"]) == (0, "clean", [], 1)

    private = tar_of(
        tmp_path / "b.tar", {"missions/m/notes.md": (GENERIC + PLANTS["window"]).encode()}
    )
    code, report = scan(tmp_path, private, profile=profile, digests=digests)
    assert (code, report["labels"]) == (1, ["syn-private"])

    # The same content on a published path, or without a profile, fails every rule.
    published = tar_of(tmp_path / "c.tar", {"docs/notes.md": GENERIC.encode()})
    assert scan(tmp_path, published, profile=profile, digests=digests)[1]["labels"] == [
        "email",
        "home-dir",
        "raw-key",
    ]
    assert scan(tmp_path, spared, digests=digests)[1]["labels"] == ["email", "home-dir"]


def test_a_private_address_refuses_on_an_unpublished_path(tmp_path: Path) -> None:
    """A private address refuses on an unpublished path."""
    address = "someone" + "@" + "private-synthetic.io"
    path = tmp_path / "digests"
    path.write_text(
        f"{hashlib.sha256(address.encode()).hexdigest()} home-address\n"
        + window(PRIVATE, "syn-private")
    )
    profile = tmp_path / "profile.yml"
    profile.write_text(with_rows(exclude=EXCLUDE))
    tar = tar_of(tmp_path / "a.tar", {"missions/n": address.encode()})
    code, report = scan(tmp_path, tar, profile=profile, digests=path)
    assert (code, report["labels"]) == (1, ["private address (digest home-address)"])


def test_an_older_version_in_history_is_scoped_like_the_file(tmp_path: Path, digests: Path) -> None:
    """An older version in history is scoped like the file."""
    profile = tmp_path / "profile.yml"
    profile.write_text(with_rows(exclude=EXCLUDE, allow=allow_row("t.py", 1)))
    tree = tar_of(tmp_path / "a.tar", {"t.py": PLANTS["strict"].encode()})
    old = tar_of(tmp_path / "b.tar", {"missions/old": PLANTS["strict"].encode()})
    assert scan(tmp_path, tree, old, profile=profile, digests=digests)[0] == 0
    # A blob that exists only in history needs the row's exact count too.
    more = tar_of(tmp_path / "c.tar", {"t.py": (PLANTS["strict"] * 2).encode()})
    assert scan(tmp_path, tree, more, profile=profile, digests=digests)[1]["labels"] == ["home-dir"]


@pytest.mark.parametrize(
    ("allow", "expected"),
    [
        (allow_row("plant-strict.txt", 1), []),
        (allow_row("plant-strict.txt", 2), ["home-dir"]),
        (allow_row("clean.txt", 1), ["home-dir"]),
        (allow_row("plant-strict.txt", 1) + allow_row("absent.txt", 1), []),
    ],
    ids=["exact", "other-count", "stale", "absent-path"],
)
def test_parity_of_the_allowlist(tmp_path: Path, digests: Path, allow: str, expected: list) -> None:
    """Parity of the allowlist."""
    root = build_repo(tmp_path, {"clean.txt": "x\n", "plant-strict.txt": PLANTS["strict"]})
    profile = root / "dev" / "release_export.yml"
    profile.write_text(with_rows(allow=allow))
    export = run(
        [str(EXPORT), "--repo", str(root), "--profile", str(profile), "scan", "--tree", "head",
         "--digests", str(digests)],
        tmp_path,
    )  # fmt: skip
    tar = archive(root, tmp_path)
    code, report = scan(tmp_path, tar, profile=profile, digests=digests)
    verdict, labels = export_verdict(export)
    assert (report["result"], set(report["labels"]), code) == (verdict, labels, export.returncode)
    assert report["labels"] == expected


def test_names_links_both_tars_and_the_bundle_member(tmp_path: Path, digests: Path) -> None:
    """Names links both tars and the bundle member."""
    first = tar_of(
        tmp_path / "a.tar",
        {".hacf-runner/history.bundle": PLANTS["window"].encode(), f"{PRIVATE}.txt": b""},
        links={"link": "/" + "Users/" + "someone"},
    )
    second = tar_of(tmp_path / "b.tar", {"old": PLANTS["email"].encode()})
    code, report = scan(tmp_path, first, second, digests=digests)
    assert code == 1
    assert report["labels"] == ["email", "syn-private", "users-dir"]
    assert report["files"] == 3  # the bundle member is not counted; its blobs are in tar two
    assert PRIVATE not in json.dumps(report)
    only = tar_of(tmp_path / "c.tar", {".hacf-runner/history.bundle": PLANTS["window"].encode()})
    assert scan(tmp_path, only, digests=digests)[1]["result"] == "clean"


def test_a_literal_across_binary_content_and_a_private_address(tmp_path: Path) -> None:
    """A literal across binary content and a private address."""
    address = "someone" + "@" + "private-synthetic.io"
    path = tmp_path / "digests"
    path.write_text(
        f"{hashlib.sha256(address.encode()).hexdigest()} home-address\n"
        + window(PRIVATE, "syn-private", "advisory")
    )
    profile = tmp_path / "profile.yml"
    profile.write_text(
        PROFILE.replace("  - syn-private\n", "  - home-address\n").replace(
            "    - example.com\n", "    - private-synthetic.io\n"
        )
    )
    tar = tar_of(tmp_path / "a.tar", {"bin": b"\0" + address.encode() + b"\0" + PRIVATE.encode()})
    code, report = scan(tmp_path, tar, profile=profile, digests=path)
    # The allowlist never covers a private address; an advisory literal never fails.
    assert (code, report["labels"]) == (1, ["private address (digest home-address)"])
    assert address not in json.dumps(report)


def test_the_digest_file_is_found_in_the_export_order(tmp_path: Path, digests: Path) -> None:
    """The digest file is found in the export order."""
    tar = tar_of(tmp_path / "a.tar", {"a": PLANTS["window"].encode()})
    config = tmp_path / "config"
    (config / "hacf").mkdir(parents=True)
    (config / "hacf" / "export-digests").write_text(digests.read_text())
    home = tmp_path / "home"
    (home / ".config" / "hacf").mkdir(parents=True)
    (home / ".config" / "hacf" / "export-digests").write_text(digests.read_text())
    argv = [str(SCANNER), "--tar", str(tar), "--json"]
    for env in (
        {"HACF_EXPORT_DIGESTS": str(digests)},
        {"XDG_CONFIG_HOME": str(config)},
        {"XDG_CONFIG_HOME": "", "HOME": str(home)},
        {"HACF_EXPORT_DIGESTS": str(tmp_path / "absent"), "XDG_CONFIG_HOME": str(config)},
    ):
        done = run(argv, tmp_path, **env)
        assert (done.returncode, json.loads(done.stdout)["labels"]) == (1, ["syn-private"]), env


@pytest.mark.parametrize(
    ("digest_text", "profile_text"),
    [
        ("not a digest line\n", None),
        ("# only a comment\n", None),
        (None, "scan: {}\n"),
        (None, "scan:\n  strict: &anchor []\n"),
        (None, PROFILE.replace('"\\x2FUsers/"', '"elsewhere"')),
        (None, PROFILE.replace("  - syn-private\n", "  - a-label-the-file-lacks\n")),
        (None, PROFILE.replace("  strict_keys:\n    - request_id\n", "")),
        (None, PROFILE.replace("exclude: []\n", "exclude:\n  - path: x\n")),
        (None, PROFILE.replace("allowlist: []\n", "allowlist:\n" + "  - path: x\n")),
        (None, PROFILE.replace("releases:\n", "released:\n")),
    ],
    ids=["bad-line", "no-digest", "empty-scan", "unsupported-yaml", "other-literal",
         "missing-label", "missing-key", "bad-exclude",
         "bad-allow", "no-release"],
)  # fmt: skip
def test_what_cannot_be_judged_is_unknown(
    tmp_path: Path, digests: Path, digest_text: str | None, profile_text: str | None
) -> None:
    """What cannot be judged is unknown."""
    tar = tar_of(tmp_path / "a.tar", {"a": b"x\n"})
    options = {"digests": digests}
    if digest_text is not None:
        digests.write_text(digest_text)
    if profile_text is not None:
        profile = tmp_path / "profile.yml"
        profile.write_text(profile_text)
        options["profile"] = profile
    code, report = scan(tmp_path, tar, **options)
    assert (code, report["result"], report["labels"]) == (3, "unknown", [])


def test_an_unreadable_input_is_unknown(tmp_path: Path, digests: Path) -> None:
    """An unreadable input is unknown."""
    broken = tmp_path / "broken.tar"
    broken.write_bytes(b"this is no tar" * 100)
    assert scan(tmp_path, broken, digests=digests)[0] == 3
    assert scan(tmp_path, tmp_path / "absent.tar", digests=digests)[0] == 3
    tar = tar_of(tmp_path / "a.tar", {"a": b"x\n"})
    assert scan(tmp_path, tar, digests=digests, profile=tmp_path / "absent.yml")[0] == 3


def test_usage_is_exit_2(tmp_path: Path) -> None:
    """Usage is exit 2."""
    assert run([str(SCANNER), "--json"], tmp_path).returncode == 2


def test_the_scanner_is_executable_and_standard_library_only() -> None:
    """The scanner is executable and standard library only."""
    assert stat.S_IMODE(SCANNER.stat().st_mode) & 0o111 == 0o111
    source = SCANNER.read_text(encoding="utf-8")
    assert source.startswith("#!/usr/bin/env python3\n")
    tree = ast.parse(source, feature_version=(3, 9))
    imported = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            imported.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom):
            imported.add(node.module.split(".")[0])
    assert imported <= {
        "__future__", "argparse", "hashlib", "json", "os", "re", "sys", "tarfile", "pathlib",
    }  # fmt: skip


def test_the_tracked_profile_reads_as_yaml_does() -> None:
    """The stdlib reader gives the release export's profile the values PyYAML gives."""
    path = REPO_ROOT / "dev" / "release_export.yml"
    module = types.ModuleType("hacf_payload_scan")
    exec(compile(SCANNER.read_text(encoding="utf-8"), str(SCANNER), "exec"), module.__dict__)
    rules = module.Rules(str(path))
    document = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert rules.keys == document["scan"]["strict_keys"]
    assert rules.emails == document["scan"]["email_allowlist"]
    assert rules.required == document["required_digest_labels"]
    assert rules.keys and rules.emails and rules.required
    # Every exclude and allowlist row of the latest release, as the export applies them.
    export = {"all", document["releases"][-1]["version"]}
    assert rules.excluded == [r["path"] for r in document["exclude"] if r["versions"] in export]
    assert [(r["path"], r["pattern"], int(r["count"])) for r in rules.allow] == [
        (r["path"], r["pattern"], r["count"]) for r in document["allowlist"]
    ]
    assert rules.excluded and rules.allow
    assert not rules.published("missions/m/SPEC.md") and rules.published("dev/x.py")
