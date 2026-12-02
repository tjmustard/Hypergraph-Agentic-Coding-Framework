"""Deterministic tests for hyper_media.py, the icon and banner size sets (OPR.99.0.18.5).

No image library and no ImageMagick is needed or used: a fake `PIL` package goes into
`sys.modules` and records the calls, and a fake `magick` on `PATH` records its argv. Both are
forced present or absent, so a host that has the real ones gives the same results. Every file
lives under tmp_path and nothing is fetched.
"""

from __future__ import annotations

import importlib
import json
import os
import subprocess
import sys
import types
from pathlib import Path

import pytest
from conftest import REPO_ROOT, SCRIPTS_DIR

SCRIPT = SCRIPTS_DIR / "hyper_media.py"
TEMPLATE = REPO_ROOT / ".agents" / "schemas" / "project-templates" / "README.md"
HINT = "unavailable: install Pillow (pip install pillow) or ImageMagick"
ICON_SIZES = [16, 32, 48, 64, 128, 256, 512]
BANNER_SIZES = [(640, 160), (1280, 320), (2560, 640)]
ICON_NAMES = [f"icon-{px}.webp" for px in ICON_SIZES]
BANNER_NAMES = [f"banner-{w}x{h}.webp" for w, h in BANNER_SIZES]

FAKE_MAGICK = """#!{python}
import json, os, sys
with open(os.environ["MAGICK_LOG"], "a", encoding="utf-8") as log:
    log.write(json.dumps(sys.argv[1:]) + "\\n")
mode = os.environ.get("MAGICK_MODE", "ok")
if mode != "silent":
    with open(sys.argv[-1], "w", encoding="utf-8") as out:
        out.write("partial" if mode == "fail" else "magick")
if mode == "fail":
    sys.stderr.write("magick: synthetic failure\\n")
    sys.exit(1)
"""


class FakePillow:
    """The recorded calls of a fake `PIL.Image` whose master has the given size and mode."""

    def __init__(self, size: tuple[int, int] = (2000, 1000), mode: str = "RGBA") -> None:
        """Start with no calls recorded."""
        self.size, self.mode = size, mode
        self.opened: list[str] = []
        self.crops: list[tuple[int, int, int, int]] = []
        self.resizes: list[tuple[tuple[int, int], object]] = []
        self.saves: list[tuple[str, str, tuple[int, int]]] = []
        self.converts: list[str] = []
        self.fail_save = False

    def module(self) -> types.ModuleType:
        """Return a fake `PIL.Image` module bound to this recorder."""
        record = self

        class Image:
            def __init__(self, size: tuple[int, int], mode: str) -> None:
                self.size, self.mode = size, mode

            def __enter__(self) -> Image:
                return self

            def __exit__(self, *_: object) -> None:
                return None

            def convert(self, mode: str) -> Image:
                record.converts.append(mode)
                return Image(self.size, mode)

            def crop(self, box: tuple[int, int, int, int]) -> Image:
                record.crops.append(box)
                return Image((box[2] - box[0], box[3] - box[1]), self.mode)

            def resize(self, size: tuple[int, int], resample: object = None) -> Image:
                record.resizes.append((size, resample))
                return Image(size, self.mode)

            def save(self, path: object, format: str | None = None) -> None:
                record.saves.append((Path(path).name, format, self.size))
                Path(path).write_text("partial" if record.fail_save else "pillow", "utf-8")
                if record.fail_save:
                    raise OSError("synthetic save failure")

        def open_(path: object) -> Image:
            record.opened.append(str(path))
            return Image(record.size, record.mode)

        module = types.ModuleType("PIL.Image")
        module.open = open_
        module.Resampling = types.SimpleNamespace(LANCZOS="lanczos")
        return module


@pytest.fixture
def media() -> types.ModuleType:
    """Import the script under test."""
    return importlib.import_module("hyper_media")


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A project directory with a master image, as the working directory, and no backend."""
    root = tmp_path / "p"
    root.mkdir()
    (root / "master.png").write_text("not really an image", encoding="utf-8")
    monkeypatch.chdir(root)
    empty = tmp_path / "bin"
    empty.mkdir()
    monkeypatch.setenv("PATH", str(empty))
    monkeypatch.setenv("MAGICK_LOG", str(tmp_path / "magick.log"))
    monkeypatch.delenv("MAGICK_MODE", raising=False)
    # None in sys.modules makes the import raise ImportError.
    monkeypatch.setitem(sys.modules, "PIL", None)
    monkeypatch.delitem(sys.modules, "PIL.Image", raising=False)
    return root


def install_pillow(monkeypatch: pytest.MonkeyPatch, fake: FakePillow) -> FakePillow:
    """Put the fake `PIL` package in sys.modules."""
    package = types.ModuleType("PIL")
    package.__path__ = []
    package.Image = fake.module()
    monkeypatch.setitem(sys.modules, "PIL", package)
    monkeypatch.setitem(sys.modules, "PIL.Image", package.Image)
    return fake


def install_magick(tmp_path: Path) -> None:
    """Put the fake `magick` on PATH."""
    path = tmp_path / "bin" / "magick"
    path.write_text(FAKE_MAGICK.format(python=sys.executable), encoding="utf-8")
    path.chmod(0o755)


def magick_calls(tmp_path: Path) -> list[list[str]]:
    """Return the argv of each fake `magick` run."""
    log = tmp_path / "magick.log"
    if not log.exists():
        return []
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]


def config(root: Path, text: str) -> None:
    """Write the project's .agents/local/hacf.yml."""
    path = root / ".agents" / "local" / "hacf.yml"
    path.parent.mkdir(parents=True)
    path.write_text(text, encoding="utf-8")


def names(directory: Path) -> list[str]:
    """Return every entry name in `directory`, sorted, so a leftover temp file shows."""
    return sorted(path.name for path in directory.iterdir()) if directory.is_dir() else []


# --- Pillow -----------------------------------------------------------------------------------


def test_pillow_default_icon_set(
    media: types.ModuleType,
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """The default icon names and sizes, saved as WebP into assets/brand/."""
    fake = install_pillow(monkeypatch, FakePillow(size=(1024, 1024)))
    assert media.main(["icon", "master.png"]) == 0
    assert names(project / "assets" / "brand") == sorted(ICON_NAMES)
    assert [size for size, _ in fake.resizes] == [(px, px) for px in ICON_SIZES]
    assert {resample for _, resample in fake.resizes} == {"lanczos"}
    assert fake.saves == [
        (name, "WEBP", (px, px)) for name, px in zip(ICON_NAMES, ICON_SIZES, strict=True)
    ]
    assert set(fake.crops) == {(0, 0, 1024, 1024)}
    assert capsys.readouterr().out.splitlines() == [f"wrote assets/brand/{n}" for n in ICON_NAMES]


def test_pillow_default_banner_set(
    media: types.ModuleType, project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The default banner names and sizes."""
    fake = install_pillow(monkeypatch, FakePillow(size=(3000, 1000)))
    assert media.main(["banner", "master.png"]) == 0
    assert names(project / "assets" / "brand") == sorted(BANNER_NAMES)
    assert [size for size, _ in fake.resizes] == BANNER_SIZES
    assert fake.saves == [
        (name, "WEBP", size) for name, size in zip(BANNER_NAMES, BANNER_SIZES, strict=True)
    ]


@pytest.mark.parametrize(
    ("master", "box"),
    [
        ((2000, 1000), (0, 250, 2000, 750)),  # taller than 4:1: rows cut from top and bottom
        ((5000, 1000), (500, 0, 4500, 1000)),  # wider than 4:1: columns cut from both sides
        ((1200, 300), (0, 0, 1200, 300)),  # already 4:1
        ((1001, 1000), (0, 375, 1001, 625)),  # rounding stays inside the master
    ],
    ids=["tall", "wide", "exact", "rounded"],
)
def test_pillow_banner_crop_box_is_centred(
    media: types.ModuleType,
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    master: tuple[int, int],
    box: tuple[int, int, int, int],
) -> None:
    """A banner is center-cropped to the target aspect, then resized."""
    fake = install_pillow(monkeypatch, FakePillow(size=master))
    assert media.main(["banner", "master.png", "--sizes", "640x160"]) == 0
    assert fake.crops == [box]
    assert fake.resizes[0][0] == (640, 160)


def test_pillow_icon_from_a_wide_master_is_cropped_square(
    media: types.ModuleType, project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An icon is never stretched: the centred square is taken."""
    fake = install_pillow(monkeypatch, FakePillow(size=(2000, 1000)))
    assert media.main(["icon", "master.png", "--sizes", "64"]) == 0
    assert fake.crops == [(500, 0, 1500, 1000)]


@pytest.mark.parametrize(("mode", "converted"), [("P", ["RGBA"]), ("RGB", []), ("RGBA", [])])
def test_pillow_converts_only_modes_webp_cannot_resize(
    media: types.ModuleType,
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    converted: list[str],
) -> None:
    """A palette (or other) master becomes RGBA before it is resized."""
    fake = install_pillow(monkeypatch, FakePillow(mode=mode))
    assert media.main(["icon", "master.png", "--sizes", "16"]) == 0
    assert fake.converts == converted


def test_pillow_is_preferred_over_magick(
    media: types.ModuleType, project: Path, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """With both present, Pillow does the work; --backend magick forces the other."""
    fake = install_pillow(monkeypatch, FakePillow())
    install_magick(tmp_path)
    assert media.main(["icon", "master.png", "--sizes", "16"]) == 0
    assert len(fake.saves) == 1 and magick_calls(tmp_path) == []
    assert media.main(["icon", "master.png", "--sizes", "32", "--backend", "magick"]) == 0
    assert len(fake.saves) == 1 and len(magick_calls(tmp_path)) == 1


def test_pillow_error_exits_1_and_leaves_no_file(
    media: types.ModuleType,
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """A failed save is a backend error, and no partial file is left to be kept later."""
    fake = install_pillow(monkeypatch, FakePillow())
    fake.fail_save = True
    assert media.main(["icon", "master.png", "--sizes", "16,32"]) == 1
    assert names(project / "assets" / "brand") == []
    assert len(fake.saves) == 1, "stops at the first failure"
    assert "synthetic save failure" in capsys.readouterr().err


# --- magick -----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "sizes", "geometry"),
    [
        ("icon", ICON_NAMES, [f"{px}x{px}" for px in ICON_SIZES]),
        ("banner", BANNER_NAMES, [f"{w}x{h}" for w, h in BANNER_SIZES]),
    ],
)
def test_magick_default_sets_and_argv(
    media: types.ModuleType,
    project: Path,
    tmp_path: Path,
    kind: str,
    sizes: list[str],
    geometry: list[str],
) -> None:
    """Without Pillow, magick fills the size and cuts the centre."""
    install_magick(tmp_path)
    assert media.main([kind, "master.png"]) == 0
    assert names(project / "assets" / "brand") == sorted(sizes)
    calls = magick_calls(tmp_path)
    master = str(project / "master.png")
    assert [call[:-1] for call in calls] == [
        [master, "-resize", f"{size}^", "-gravity", "center", "-extent", size] for size in geometry
    ]
    assert [Path(call[-1]).name for call in calls] == sizes
    assert all(Path(call[-1]).is_absolute() for call in calls)


def test_magick_paths_are_never_options(
    media: types.ModuleType, project: Path, tmp_path: Path
) -> None:
    """A master or --out starting with `-` or `@` reaches magick as an absolute path."""
    install_magick(tmp_path)
    (project / "@list.png").write_text("x", encoding="utf-8")
    assert media.main(["icon", "@list.png", "--out=-out", "--sizes", "16"]) == 0
    call = magick_calls(tmp_path)[0]
    assert call[0] == str(project / "@list.png")
    assert Path(call[-1]).is_absolute()
    assert names(project / "-out") == ["icon-16.webp"]


@pytest.mark.parametrize("mode", ["fail", "silent"])
def test_magick_error_exits_1_and_leaves_no_file(
    media: types.ModuleType,
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    tmp_path: Path,
    mode: str,
) -> None:
    """A non-zero exit, or no output file, is a backend error."""
    install_magick(tmp_path)
    monkeypatch.setenv("MAGICK_MODE", mode)
    assert media.main(["icon", "master.png", "--sizes", "16,32"]) == 1
    assert names(project / "assets" / "brand") == []
    assert len(magick_calls(tmp_path)) == 1
    assert "icon-16.webp" in capsys.readouterr().err


# --- no backend -------------------------------------------------------------------------------


@pytest.mark.parametrize("forced", [[], ["--backend", "pillow"], ["--backend", "magick"]])
def test_neither_backend_exits_3_with_the_hint(
    media: types.ModuleType,
    project: Path,
    capsys: pytest.CaptureFixture[str],
    forced: list[str],
) -> None:
    """Neither backend: unavailable, exit 3, nothing created."""
    assert media.main(["icon", "master.png", *forced]) == 3
    assert capsys.readouterr().out.strip() == HINT
    assert not (project / "assets").exists()


@pytest.mark.parametrize("forced", ["pillow", "magick"])
def test_a_forced_backend_never_falls_back(
    media: types.ModuleType,
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    forced: str,
) -> None:
    """A forced backend that is missing is unavailable, even when the other one is there."""
    if forced == "pillow":
        install_magick(tmp_path)
    else:
        install_pillow(monkeypatch, FakePillow())
    assert media.main(["icon", "master.png", "--backend", forced]) == 3
    assert not (project / "assets").exists()


def test_the_command_line_exits_3_without_a_backend(tmp_path: Path) -> None:
    """The real entry point, with Pillow blocked and an empty PATH."""
    block = tmp_path / "block" / "PIL"
    block.mkdir(parents=True)
    (block / "__init__.py").write_text("raise ImportError('blocked')\n", encoding="utf-8")
    (tmp_path / "bin").mkdir()
    (tmp_path / "m.png").write_text("x", encoding="utf-8")
    env = {
        "PATH": str(tmp_path / "bin"),
        "PYTHONPATH": str(block.parent),
        "PYTHONDONTWRITEBYTECODE": "1",
        "HOME": str(tmp_path),
    }
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "banner", "m.png"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert (result.returncode, result.stdout.strip()) == (3, HINT), result.stderr


# --- usage ------------------------------------------------------------------------------------


@pytest.mark.parametrize("master", ["absent.png", "."])
def test_a_missing_master_exits_2(
    media: types.ModuleType,
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    master: str,
) -> None:
    """A master that is not a file is a usage error."""
    install_pillow(monkeypatch, FakePillow())
    assert media.main(["icon", master]) == 2
    assert f"no master image at {master}" in capsys.readouterr().err
    assert not (project / "assets").exists()


def test_a_missing_master_is_usage_even_without_a_backend(
    media: types.ModuleType, project: Path
) -> None:
    """Usage is checked before the backend."""
    assert media.main(["icon", "absent.png"]) == 2


@pytest.mark.parametrize(
    ("kind", "sizes"),
    [
        ("icon", ""),
        ("icon", "16,"),
        ("icon", "0"),
        ("icon", "-16"),
        ("icon", "64x64"),
        ("icon", "big"),
        ("icon", "16384"),
        ("banner", "640"),
        ("banner", "640x0"),
        ("banner", "640x160x2"),
        ("banner", "x160"),
        ("banner", "16384x160"),
    ],
)
def test_bad_sizes_exit_2(
    media: types.ModuleType,
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    kind: str,
    sizes: str,
) -> None:
    """Sizes outside 1 to 16383, or of the wrong shape, are a usage error."""
    fake = install_pillow(monkeypatch, FakePillow())
    assert media.main([kind, "master.png", f"--sizes={sizes}"]) == 2
    assert "size" in capsys.readouterr().err
    assert fake.saves == []


def test_an_output_that_is_the_master_is_refused(
    media: types.ModuleType, project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """--force must never overwrite the master being read."""
    fake = install_pillow(monkeypatch, FakePillow())
    (project / "icon-32.webp").write_text("the master", encoding="utf-8")
    argv = ["icon", "icon-32.webp", "--out", ".", "--sizes", "16,32", "--force"]
    assert media.main(argv) == 2
    assert fake.saves == []
    assert (project / "icon-32.webp").read_text(encoding="utf-8") == "the master"
    assert media.main(argv[:-1]) == 0, "without --force the master is simply kept"
    assert (project / "icon-32.webp").read_text(encoding="utf-8") == "the master"


# --- keeping files ----------------------------------------------------------------------------


def test_an_existing_file_is_kept_without_force(
    media: types.ModuleType,
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    """An existing file is reported as kept and left byte for byte."""
    install_pillow(monkeypatch, FakePillow())
    out = project / "img"
    out.mkdir()
    (out / "icon-32.webp").write_text("mine", encoding="utf-8")
    (out / "icon-64.webp").symlink_to("nowhere")  # a dangling link is still not replaced
    argv = ["icon", "master.png", "--out", "img", "--sizes", "16,32,64"]
    assert media.main(argv) == 0
    assert capsys.readouterr().out.splitlines() == [
        "wrote img/icon-16.webp",
        "kept img/icon-32.webp",
        "kept img/icon-64.webp",
    ]
    assert (out / "icon-32.webp").read_text(encoding="utf-8") == "mine"
    assert os.readlink(out / "icon-64.webp") == "nowhere"


def test_force_overwrites(
    media: types.ModuleType, project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """--force replaces an existing file."""
    install_pillow(monkeypatch, FakePillow())
    out = project / "img"
    out.mkdir()
    (out / "icon-32.webp").write_text("mine", encoding="utf-8")
    argv = ["icon", "master.png", "--out", "img", "--sizes", "32", "--force"]
    assert media.main(argv) == 0
    assert (out / "icon-32.webp").read_text(encoding="utf-8") == "pillow"
    assert names(out) == ["icon-32.webp"]


# --- configuration ----------------------------------------------------------------------------

CONFIG = "readme:\n  media:\n    icon: [24, 96]\n    banner: [800x200]\n"


@pytest.mark.parametrize(
    ("kind", "expected"),
    [("icon", ["icon-24.webp", "icon-96.webp"]), ("banner", ["banner-800x200.webp"])],
)
def test_config_sizes_are_read(
    media: types.ModuleType,
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
    expected: list[str],
) -> None:
    """readme.media replaces the default set."""
    install_pillow(monkeypatch, FakePillow())
    config(project, CONFIG)
    assert media.main([kind, "master.png"]) == 0
    assert names(project / "assets" / "brand") == sorted(expected)


def test_sizes_on_the_command_line_win_over_config(
    media: types.ModuleType, project: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """--sizes is used instead of readme.media; a repeated size is written once."""
    fake = install_pillow(monkeypatch, FakePillow())
    config(project, CONFIG)
    assert media.main(["icon", "master.png", "--sizes", "40, 40"]) == 0
    assert names(project / "assets" / "brand") == ["icon-40.webp"]
    assert len(fake.saves) == 1


@pytest.mark.parametrize(
    "text",
    [
        "",
        "readme:\n",
        "readme:\n  roadmap_path: docs/ROADMAP.md\n",
        "readme:\n  media:\n    banner: [800x200]\n",
    ],
    ids=["empty", "no-keys", "no-media", "other-kind-only"],
)
def test_config_without_this_kind_uses_the_defaults(
    media: types.ModuleType, project: Path, monkeypatch: pytest.MonkeyPatch, text: str
) -> None:
    """Each kind falls back to its own default set."""
    install_pillow(monkeypatch, FakePillow())
    config(project, text)
    assert media.main(["icon", "master.png"]) == 0
    assert names(project / "assets" / "brand") == sorted(ICON_NAMES)


@pytest.mark.parametrize(
    "text",
    [
        "readme: [\n",
        "- a list\n",
        "readme: yes\n",
        "readme:\n  media: [16]\n",
        "readme:\n  media:\n    icon: 16\n",
        "readme:\n  media:\n    icon: []\n",
        "readme:\n  media:\n    icon: [0]\n",
        "readme:\n  media:\n    icon: [true]\n",
        "readme:\n  media:\n    icon: [16x16]\n",
    ],
)
def test_a_bad_config_exits_2(
    media: types.ModuleType,
    project: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    text: str,
) -> None:
    """A config that cannot be used is a usage error that names the file."""
    fake = install_pillow(monkeypatch, FakePillow())
    config(project, text)
    assert media.main(["icon", "master.png"]) == 2
    assert ".agents/local/hacf.yml" in capsys.readouterr().err
    assert fake.saves == []


# --- the template rule ------------------------------------------------------------------------


def test_the_readme_template_states_the_embed_rule() -> None:
    """The one line of MR 4, in the shipped README template."""
    rule = (
        "embed the size just above the displayed size "
        "(for example `icon-256.webp` for a 128 px display)."
    )
    lines = TEMPLATE.read_text(encoding="utf-8").splitlines()
    assert sum(rule in line for line in lines) == 1
