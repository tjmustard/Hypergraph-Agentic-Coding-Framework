"""The one safe-licence source and its reader (v0.6.14, OPR.99.0.27.1).

`.agents/config/safe_licences.yml` is the rule's data; `.agents/scripts/hyper_licences.py` matches
an SPDX expression against it exactly, renders the kit's prose from it, and `diff`s a deployed copy.
Every fixture here is text the test writes; nothing third-party is read.
"""

from __future__ import annotations

import ast
import importlib.util
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[3]
SCRIPT = REPO_ROOT / ".agents" / "scripts" / "hyper_licences.py"
SOURCE = REPO_ROOT / ".agents" / "config" / "safe_licences.yml"
CULTURE = REPO_ROOT / "openrig" / "hacf" / "CULTURE.md"
COMPACT = REPO_ROOT / "openrig" / "hacf" / "compact"

CODE_AND_DATA = [
    ("MIT", ["MIT"]),
    ("BSD", ["BSD-2-Clause", "BSD-3-Clause"]),
    ("Apache-2.0", ["Apache-2.0"]),
    ("ISC", ["ISC"]),
    ("Zlib", ["Zlib"]),
    ("PSF-2.0", ["PSF-2.0"]),
    ("Unlicense", ["Unlicense"]),
    ("0BSD", ["0BSD"]),
    ("CC0", ["CC0-1.0"]),
    ("BSL-1.0 (Boost)", ["BSL-1.0"]),
]
SAFE_LINE = (
    "- **Safe:** MIT, BSD, Apache-2.0, ISC, Zlib, PSF-2.0, Unlicense, 0BSD, CC0 or BSL-1.0 "
    "(Boost), or a dual licence that lets you pick one of them."
)
DATA_LINE = (
    "- **For data, also safe:** CC BY 4.0, with attribution. CC BY covers data files only; code "
    "inside a dataset follows the code list. A share-alike, non-commercial or unlicensed dataset, "
    "and publisher supplementary information, are research-use: keep them out of git, and build "
    "only your own clean-room data from them (for a structure, its 2D graph and the DOI)."
)
COMPACT_SENTENCE = (
    "Safe: MIT, BSD, Apache-2.0, ISC, Zlib, PSF-2.0, Unlicense, 0BSD, CC0 or BSL-1.0 (Boost) "
    "(or a dual licence offering one); for data also CC BY 4.0 with attribution; any other "
    "licence, or none, is not safe until the person says so."
)


def lic():
    """Load hyper_licences.py by path, so a missing file fails the test and not the collection."""
    spec = importlib.util.spec_from_file_location("hyper_licences_under_test", SCRIPT)
    assert spec and spec.loader and SCRIPT.is_file(), f"missing {SCRIPT}"
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def run(*args: str) -> subprocess.CompletedProcess[str]:
    """Run the script's command line."""
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args], capture_output=True, text=True, check=False
    )


# ---- the source ---------------------------------------------------------------------------------


def test_the_source_parses_with_every_id() -> None:
    """The file is the one the SPEC fixes: schema, the safe rows, CC BY, the not-safe rows."""
    data = yaml.safe_load(SOURCE.read_text(encoding="utf-8"))
    assert data["schema"] == "hacf.licences/v1"
    assert [(r["display"], r["ids"]) for r in data["code_and_data"]] == CODE_AND_DATA
    assert data["data_only"] == [
        {"display": "CC BY 4.0", "ids": ["CC-BY-4.0"], "attribution": "required"}
    ]
    names = [r["display"] for r in data["not_safe"]]
    assert names == ["BUSL (Business Source)", "GPL", "LGPL", "AGPL", "MPL", "EUPL", "SSPL"] + [
        "Commons Clause"
    ]
    busl = data["not_safe"][0]
    assert busl["ids"] == ["BUSL-1.1"]
    assert busl["aliases"] == ["BSL-1.1", "Business Source License"]


def test_load_reads_the_default_and_a_given_path(tmp_path: Path) -> None:
    """load() reads the default source and a given path."""
    mod = lic()
    assert mod.load()["schema"] == "hacf.licences/v1"
    copy = tmp_path / "x.yml"
    shutil.copy(SOURCE, copy)
    assert mod.load(copy)["schema"] == "hacf.licences/v1"


def test_a_missing_or_invalid_source_raises(tmp_path: Path) -> None:
    """A missing, unparsable or wrong-schema source raises LicenceSourceError."""
    mod = lic()
    with pytest.raises(mod.LicenceSourceError):
        mod.load(tmp_path / "absent.yml")
    bad = tmp_path / "bad.yml"
    bad.write_text("schema: [unclosed\n", encoding="utf-8")
    with pytest.raises(mod.LicenceSourceError):
        mod.load(bad)
    wrong = tmp_path / "wrong.yml"
    wrong.write_text("schema: something-else\n", encoding="utf-8")
    with pytest.raises(mod.LicenceSourceError):
        mod.load(wrong)


# ---- the match ----------------------------------------------------------------------------------


@pytest.mark.parametrize("expr", [i for _d, ids in CODE_AND_DATA for i in ids])
@pytest.mark.parametrize("scope", ["code", "data"])
def test_every_code_and_data_id_is_safe_for_both(expr: str, scope: str) -> None:
    """Each code-and-data id is safe for both scopes."""
    assert lic().is_safe(expr, scope) is True


def test_cc_by_is_safe_for_data_only() -> None:
    """CC-BY-4.0 is safe for data and not for code."""
    mod = lic()
    assert mod.is_safe("CC-BY-4.0", "data") is True
    assert mod.is_safe("CC-BY-4.0", "code") is False


@pytest.mark.parametrize(
    "expr",
    [
        "BSL-1.1",
        "bsl-1.0",
        "BSL",
        "BSL 1.0",
        "BUSL-1.1",
        "CC-BY-3.0",
        "CC-BY-SA-4.0",
        "BSD-4-Clause",
        "mit",
        "MIT ",
        "MI",
        "",
        "GPL-3.0-only",
        "MIT AND Apache-2.0",
        "MIT WITH Classpath-exception-2.0",
        "(MIT OR ISC)",
        "MIT OR (GPL-3.0-only)",
        "Boost Software License",
    ],
)
@pytest.mark.parametrize("scope", ["code", "data"])
def test_these_are_not_safe(expr: str, scope: str) -> None:
    """Near misses, other versions, other cases and compound expressions are not safe."""
    assert lic().is_safe(expr, scope) is False


@pytest.mark.parametrize(
    ("expr", "scope", "want"),
    [
        ("MIT OR GPL-3.0-only", "code", True),
        ("GPL-3.0-only OR MIT", "code", True),
        ("GPL-2.0-only OR GPL-3.0-only OR Apache-2.0", "code", True),
        ("GPL-2.0-only OR GPL-3.0-only", "code", False),
        ("CC-BY-4.0 OR GPL-3.0-only", "data", True),
        ("CC-BY-4.0 OR GPL-3.0-only", "code", False),
        ("MIT  OR ISC", "code", False),
    ],
)
def test_or_expressions(expr: str, scope: str, want: bool) -> None:
    """A plain OR of ids is safe if any part is; anything else is not."""
    assert lic().is_safe(expr, scope) is want


def test_needs_attribution() -> None:
    """Only CC-BY-4.0 needs attribution."""
    mod = lic()
    assert mod.needs_attribution("CC-BY-4.0") is True
    assert mod.needs_attribution("MIT") is False
    assert mod.needs_attribution("BSL-1.0") is False
    assert mod.needs_attribution("nonsense") is False


# ---- the rendered text --------------------------------------------------------------------------


def test_the_renders_are_the_fixed_text() -> None:
    """The three renders equal the SPEC's text."""
    mod = lic()
    assert mod.culture_safe_line() == SAFE_LINE
    assert mod.culture_data_line() == DATA_LINE
    assert mod.compact_safe_sentence() == COMPACT_SENTENCE


def test_the_render_follows_the_source(tmp_path: Path) -> None:
    """Change the data and the text follows: the prose is rendered, not typed."""
    mod = lic()
    data = yaml.safe_load(SOURCE.read_text(encoding="utf-8"))
    data["code_and_data"] = [r for r in data["code_and_data"] if r["display"] != "Zlib"]
    changed = tmp_path / "changed.yml"
    changed.write_text(yaml.safe_dump(data), encoding="utf-8")
    assert "Zlib" not in mod.culture_safe_line(mod.load(changed))
    assert "Zlib" in mod.culture_safe_line()


# ---- the command line ---------------------------------------------------------------------------


def test_cli_check_exit_codes() -> None:
    """Check exits 0 for safe and 1 for not safe, printing the verdict."""
    assert run("check", "MIT").returncode == 0
    assert run("check", "MIT").stdout.strip() == "safe"
    refused = run("check", "BSL-1.1")
    assert refused.returncode == 1 and refused.stdout.startswith("not safe: ")
    assert run("check", "CC-BY-4.0").returncode == 1
    assert run("check", "CC-BY-4.0", "--data").returncode == 0
    assert run("check", "MIT OR GPL-3.0-only").returncode == 0


def test_cli_list_names_every_row() -> None:
    """List prints one line per row with scope, display and ids."""
    out = run("list")
    assert out.returncode == 0
    lines = out.stdout.splitlines()
    assert any("BSL-1.0 (Boost)" in line and "BSL-1.0" in line and "code" in line for line in lines)
    assert any("CC BY 4.0" in line and "CC-BY-4.0" in line and "data" in line for line in lines)
    assert len(lines) >= len(CODE_AND_DATA) + 1


def test_cli_diff_same_changed_and_missing(tmp_path: Path) -> None:
    """Diff exits 0 on the kit's copy, 1 when a line differs, 2 when unreadable."""
    same = tmp_path / "CULTURE.md"
    shutil.copy(CULTURE, same)
    ok = run("diff", str(same))
    assert ok.returncode == 0, ok.stdout + ok.stderr

    text = same.read_text(encoding="utf-8")
    assert SAFE_LINE in text
    same.write_text(text.replace(SAFE_LINE, SAFE_LINE.replace(", Zlib", "")), encoding="utf-8")
    off = run("diff", str(same))
    assert off.returncode == 1
    assert "Zlib" in off.stdout and off.stdout.lstrip().startswith(("---", "-", "@@", "+"))

    assert run("diff", str(tmp_path / "absent.md")).returncode == 2
    empty = tmp_path / "empty.md"
    empty.write_text("nothing about licences here\n", encoding="utf-8")
    assert run("diff", str(empty)).returncode == 2


def test_cli_diff_of_a_compact_core(tmp_path: Path) -> None:
    """Diff also reads a compact core's Safe sentence."""
    core = tmp_path / "execute.md"
    shutil.copy(COMPACT / "execute.md", core)
    assert run("diff", str(core)).returncode == 0
    core.write_text(
        core.read_text(encoding="utf-8").replace("Unlicense,", "Unlicense, WTFPL,"),
        encoding="utf-8",
    )
    assert run("diff", str(core)).returncode == 1


def test_cli_without_yaml_exits_3(tmp_path: Path) -> None:
    """A PyYAML that cannot be imported prints one line and exits 3."""
    shim = tmp_path / "shim"
    shim.mkdir()
    (shim / "yaml.py").write_text("raise ImportError('no yaml here')\n", encoding="utf-8")
    env = {"PYTHONPATH": str(shim), "PATH": ""}
    out = subprocess.run(
        [sys.executable, "-B", str(SCRIPT), "list"],
        capture_output=True,
        text=True,
        env=env,
        check=False,
    )
    assert out.returncode == 3
    assert "hyper_licences: PyYAML is missing" in out.stderr + out.stdout


def test_no_network_and_no_fetcher() -> None:
    """The script imports no network module and runs no curl or wget."""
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


# ---- the kit's own copies -----------------------------------------------------------------------


def test_the_culture_section_is_rendered_from_the_source() -> None:
    """CULTURE.md carries the renamed section and the rendered lines."""
    text = CULTURE.read_text(encoding="utf-8")
    assert "\n## Licence first for third-party code and data\n" in text
    assert "\n" + SAFE_LINE + "\n" in text
    assert "\n" + DATA_LINE + "\n" in text
    assert (
        "\nIt covers data too: a dataset, an SI file, or any file another party published.\n"
        in text
    )
    assert "(Commons Clause, BUSL (Business Source), SSPL)" in text
    assert "never the file itself" in text


def test_the_compact_cores_carry_the_render_and_the_data_line() -> None:
    """Each core has the data line, then the third-party line with the render."""
    new = (
        "- It covers data too: never open a third-party data file to judge it; read its licence "
        "statement or landing page, and keep research-use data out of git."
    )
    for path in sorted(COMPACT.glob("*.md")):
        if path.name == "README.md":
            continue
        text = path.read_text(encoding="utf-8")
        if "Licence first:" not in text:
            continue
        lines = text.splitlines()
        i = next(n for n, line in enumerate(lines) if line.startswith("- Licence first:"))
        assert lines[i + 1] == new, path.name
        assert lines[i + 2].startswith("- Third-party code includes vendored"), path.name
        assert lines[i + 2].endswith(COMPACT_SENTENCE), path.name


# ---- MR-3: the word "BSL" ------------------------------------------------------------------------


def test_bsl_is_always_written_with_its_name() -> None:
    """Every BSL in the kit's text reads "BSL-1.0 (Boost)"; every BUSL, "BUSL (Business Source)".

    In the source file `BSL-1.0` is the id beside its display and `BSL-1.1` is only BUSL's alias.
    """
    offenders: list[str] = []
    roots = [REPO_ROOT / "openrig" / "hacf", REPO_ROOT / ".agents" / "config"]
    for root in roots:
        for path in sorted(p for p in root.rglob("*") if p.is_file()):
            try:
                text = path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            rel = path.relative_to(REPO_ROOT).as_posix()
            for m in re.finditer(r"BU?SL", text):
                tail = text[m.start() : m.start() + 24]
                line_no = text.count("\n", 0, m.start()) + 1
                if rel == ".agents/config/safe_licences.yml":
                    if (
                        tail.startswith("BSL-1.0")
                        or tail.startswith("BSL-1.1")
                        or tail.startswith("BUSL-1.1")
                        or tail.startswith("BUSL (Business Source)")
                    ):
                        continue
                elif tail.startswith(("BSL-1.0 (Boost)", "BUSL (Business Source)")):
                    continue
                offenders.append(f"{rel}:{line_no}: {tail!r}")
    assert offenders == []


def test_the_yaml_uses_bsl_1_1_only_as_an_alias() -> None:
    """BSL-1.1 is only ever BUSL's alias, never a safe id."""
    data = yaml.safe_load(SOURCE.read_text(encoding="utf-8"))
    for section in ("code_and_data", "data_only"):
        for row in data[section]:
            assert "BSL-1.1" not in row["ids"] + row.get("aliases", [])
    assert [r["display"] for r in data["not_safe"] if "BSL-1.1" in r.get("aliases", [])] == [
        "BUSL (Business Source)"
    ]
