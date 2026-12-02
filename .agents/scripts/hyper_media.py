#!/usr/bin/env python3
"""hyper_media.py: make a project's icon and banner size sets from one master image.

CLI:
    icon   <master> [--out <dir>] [--sizes 16,32,…]      [--backend pillow|magick] [--force]
    banner <master> [--out <dir>] [--sizes 1280x320,…]   [--backend pillow|magick] [--force]

`icon` writes <dir>/icon-<px>.webp (square) and `banner` writes <dir>/banner-<w>x<h>.webp. Both
center-crop the master to the target's aspect and then resize it, so nothing is stretched. The
default <dir> is assets/brand/. The sizes come from --sizes, else from `readme.media.icon` (a list
of pixel counts) or `readme.media.banner` (a list of `<w>x<h>`) in .agents/local/hacf.yml, else
from the default sets. Relative paths are relative to the working directory.

The image backend is optional and nothing is installed for you: Pillow, else the ImageMagick
`magick` command. It reads and writes local files only and never uses the network. An existing
file is kept unless --force is given.

Exit codes: 0 success, 1 a backend or write error, 2 usage (a missing master, bad sizes or a bad
config), 3 unavailable (no backend).
"""

from __future__ import annotations

import argparse
import importlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _runtime import require_runtime  # noqa: E402

EXIT_OK, EXIT_BACKEND, EXIT_USAGE, EXIT_UNAVAILABLE = 0, 1, 2, 3
LOCAL_REL = ".agents/local/hacf.yml"
DEFAULT_OUT = "assets/brand"
DEFAULT_SIZES = {
    "icon": [(px, px) for px in (16, 32, 48, 64, 128, 256, 512)],
    "banner": [(640, 160), (1280, 320), (2560, 640)],
}
SHAPES = {"icon": re.compile(r"(\d+)"), "banner": re.compile(r"(\d+)x(\d+)")}
MAX_SIDE = 16383  # WebP's largest side
UNAVAILABLE = "unavailable: install Pillow (pip install pillow) or ImageMagick"
BACKENDS = ("pillow", "magick")
MAGICK_TIMEOUT = 300

Size = tuple  # (width, height)
# A backend writes the master, cropped and resized to `size`, to `target` as WebP.
Backend = Callable[[Path, Size, Path], None]


class UsageError(Exception):
    """The command line or the project's configuration cannot be used."""


class BackendError(Exception):
    """The image backend could not make a file."""


# --- sizes ------------------------------------------------------------------------------------


def _size(kind: str, text: str, where: str) -> Size:
    """Read one size: `<px>` for an icon, `<w>x<h>` for a banner."""
    match = SHAPES[kind].fullmatch(text.strip())
    sides = [int(part) for part in match.groups()] if match else []
    if not sides or not all(1 <= side <= MAX_SIDE for side in sides):
        shape = "<px>" if kind == "icon" else "<width>x<height>"
        raise UsageError(
            f"{where}: bad {kind} size {text!r}; use {shape}, each side 1 to {MAX_SIDE}"
        )
    return (sides[0], sides[-1])


def configured_sizes(kind: str, path: Path) -> list[Size] | None:
    """Return `readme.media.<kind>` from the config at `path`, None when it is not set."""
    try:
        text = path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError) as error:
        raise UsageError(f"{LOCAL_REL} cannot be read: {error}") from error
    require_runtime()
    import yaml

    try:
        node = yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise UsageError(f"{LOCAL_REL} is not valid YAML: {error}") from error
    name = ""
    for key in ("readme", "media", kind):
        if node is None:
            return None
        if not isinstance(node, dict):
            raise UsageError(f"{LOCAL_REL}: {name or 'the root'} must be a mapping")
        node = node.get(key)
        name = f"{name}.{key}" if name else key
    if node is None:
        return None
    if not isinstance(node, list) or not node:
        raise UsageError(f"{LOCAL_REL}: {name} must be a non-empty list of sizes")
    return [_size(kind, str(item), f"{LOCAL_REL}: {name}") for item in node]


def wanted_sizes(kind: str, option: str | None) -> list[Size]:
    """Return the sizes to make, without repeats: --sizes, else the config, else the defaults."""
    if option is not None:
        sizes = [_size(kind, part, "--sizes") for part in option.split(",")]
    else:
        sizes = configured_sizes(kind, Path(LOCAL_REL)) or DEFAULT_SIZES[kind]
    return list(dict.fromkeys(sizes))


def file_name(kind: str, size: Size) -> str:
    """Return the output file's name for `size`."""
    width, height = size
    return f"icon-{width}.webp" if kind == "icon" else f"banner-{width}x{height}.webp"


# --- backends ---------------------------------------------------------------------------------


def crop_box(master: Size, target: Size) -> tuple[int, int, int, int]:
    """Return the centred (left, top, right, bottom) box of `master` with `target`'s aspect."""
    width, height = master
    want_w, want_h = target
    if width * want_h > height * want_w:  # the master is wider than the target
        kept = max(1, (height * want_w + want_h // 2) // want_h)
        left = (width - kept) // 2
        return (left, 0, left + kept, height)
    kept = max(1, (width * want_h + want_w // 2) // want_w)
    top = (height - kept) // 2
    return (0, top, width, top + kept)


def _pillow() -> Backend | None:
    """Return the Pillow backend, None when Pillow cannot be imported."""
    try:
        image_module = importlib.import_module("PIL.Image")
    except ImportError:
        return None
    lanczos = getattr(image_module, "Resampling", image_module).LANCZOS

    def make(master: Path, size: Size, target: Path) -> None:
        try:
            with image_module.open(master) as image:
                # Palette and other modes resize badly or cannot be saved as WebP.
                if image.mode not in ("RGB", "RGBA"):
                    image = image.convert("RGBA")
                cropped = image.crop(crop_box(image.size, size))
                cropped.resize(size, lanczos).save(target, format="WEBP")
        # Pillow raises more than OSError and ValueError (its decompression-bomb error is neither).
        except Exception as error:
            raise BackendError(f"Pillow: {error}") from error

    return make


def _magick() -> Backend | None:
    """Return the ImageMagick backend, None when `magick` is not on PATH."""
    program = shutil.which("magick")
    if program is None:
        return None

    def make(master: Path, size: Size, target: Path) -> None:
        geometry = f"{size[0]}x{size[1]}"
        # Both paths are absolute, so neither can be read as an option or an `@file`.
        argv = [program, str(master.absolute()), "-resize", f"{geometry}^"]
        argv += ["-gravity", "center", "-extent", geometry, str(target.absolute())]
        try:
            result = subprocess.run(
                argv,
                capture_output=True,
                text=True,
                errors="replace",
                timeout=MAGICK_TIMEOUT,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as error:
            raise BackendError(f"magick: {error}") from error
        if result.returncode != 0:
            detail = result.stderr.strip() or f"exit {result.returncode}"
            raise BackendError(f"magick: {detail}")

    return make


def find_backend(name: str | None = None) -> Backend | None:
    """Return the named backend, or the first available of Pillow and magick, else None."""
    finders = {"pillow": _pillow, "magick": _magick}
    for key in (name,) if name else BACKENDS:
        backend = finders[key]()
        if backend is not None:
            return backend
    return None


# --- writing ----------------------------------------------------------------------------------


def _write(backend: Backend, master: Path, size: Size, target: Path) -> None:
    """Make `target` in a scratch directory beside it, then move it into place.

    A failed run therefore leaves no partial file for the next run to keep.
    """
    with tempfile.TemporaryDirectory(prefix=".hyper-media-", dir=target.parent) as scratch:
        made = Path(scratch) / target.name
        backend(master, size, made)
        if not made.is_file():
            raise BackendError("the backend wrote no file")
        os.replace(made, target)


def run(args: argparse.Namespace) -> int:
    """Make the size set that `args` asks for."""
    master = Path(args.master)
    if not master.is_file():
        raise UsageError(f"no master image at {args.master}")
    sizes = wanted_sizes(args.kind, args.sizes)
    out = Path(args.out)
    targets = [(size, out / file_name(args.kind, size)) for size in sizes]
    for _, target in targets:
        if args.force and target.exists() and target.samefile(master):
            raise UsageError(f"--force would overwrite the master {args.master}")
    backend = find_backend(args.backend)
    if backend is None:
        print(UNAVAILABLE)
        return EXIT_UNAVAILABLE
    for size, target in targets:
        # lexists: a dangling symlink is someone's file too.
        if os.path.lexists(target) and not args.force:
            print(f"kept {target.as_posix()}")
            continue
        try:
            out.mkdir(parents=True, exist_ok=True)
            _write(backend, master, size, target)
        except (BackendError, OSError) as error:
            print(f"hyper_media.py: {target.as_posix()}: {error}", file=sys.stderr)
            return EXIT_BACKEND
        print(f"wrote {target.as_posix()}")
    return EXIT_OK


def main(argv: list[str] | None = None) -> int:
    """Run the command line and return the exit code."""
    parser = argparse.ArgumentParser(description="Make icon and banner size sets.")
    commands = parser.add_subparsers(dest="kind", required=True)
    for kind, example in (("icon", "16,32"), ("banner", "1280x320")):
        sub = commands.add_parser(kind, help=f"write the {kind} size set from a master image")
        sub.add_argument("master", help="the master image")
        sub.add_argument("--out", default=DEFAULT_OUT, help=f"default: {DEFAULT_OUT}/")
        sub.add_argument("--sizes", help=f"comma-separated, for example {example}")
        sub.add_argument("--backend", choices=BACKENDS, help="use only this backend")
        sub.add_argument("--force", action="store_true", help="overwrite existing files")
    args = parser.parse_args(argv)
    try:
        return run(args)
    except UsageError as error:
        print(f"hyper_media.py: {error}", file=sys.stderr)
        return EXIT_USAGE


if __name__ == "__main__":
    sys.exit(main())
