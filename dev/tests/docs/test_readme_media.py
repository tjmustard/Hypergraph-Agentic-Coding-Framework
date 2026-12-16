"""HACF's README images: the files exist, each has the size in its name, and nothing private is in.

Reads the WebP containers with the standard library, so no image package is needed (a fully
transparent corner is checked once, in the slice proof). Reads files, writes nothing.
"""

from __future__ import annotations

import re
import struct
from pathlib import Path

import pytest
from conftest import REPO_ROOT

MEDIA = REPO_ROOT / "media"
FLAGSHIP = ("640x357", "1024x572", "1280x715", "1920x1072", "2694x1504")
MINIMAL = ("640x360", "1024x576", "1280x720", "1920x1080", "2720x1530")
DERIVED = (
    *(f"banner/flagship/banner-flagship-{size}.webp" for size in FLAGSHIP),
    *(f"banner/minimal/banner-minimal-{size}.webp" for size in MINIMAL),
    "icons/icon-1024.webp",
    *(f"icons/web/icon-{px}.webp" for px in (128, 192, 256, 512)),
)
MASTERS = (
    "masters/icon-2048x2048.webp",
    "masters/banner-flagship-2694x1504.webp",
    "masters/banner-minimal-2720x1530.webp",
)
PIXEL_CHUNKS = {b"VP8X", b"ALPH", b"VP8 ", b"VP8L"}


def chunks(path: Path) -> dict[bytes, bytes]:
    """The RIFF chunks of a WebP file, by name."""
    data = path.read_bytes()
    assert (data[:4], data[8:12]) == (b"RIFF", b"WEBP"), path
    found: dict[bytes, bytes] = {}
    at = 12
    while at < len(data):
        (length,) = struct.unpack_from("<I", data, at + 4)
        found[data[at : at + 4]] = data[at + 8 : at + 8 + length]
        at += 8 + length + length % 2
    return found


def size_of(found: dict[bytes, bytes]) -> tuple[int, int]:
    """Width and height, from the VP8X canvas or else the lossy frame header."""
    if b"VP8X" in found:
        head = found[b"VP8X"]
        return (
            int.from_bytes(head[4:7], "little") + 1,
            int.from_bytes(head[7:10], "little") + 1,
        )
    width, height = struct.unpack_from("<HH", found[b"VP8 "], 6)
    return (width & 0x3FFF, height & 0x3FFF)


def named_size(name: str) -> tuple[int, int]:
    """The size a file name promises: `-<w>x<h>.webp` or `-<px>.webp`."""
    match = re.search(r"-(\d+)(?:x(\d+))?\.webp$", name)
    assert match, name
    return (int(match[1]), int(match[2] or match[1]))


def test_media_holds_exactly_the_image_set() -> None:
    """No file is missing, left over or forgotten."""
    present = {p.relative_to(MEDIA).as_posix() for p in MEDIA.rglob("*") if p.is_file()}
    assert present == {*DERIVED, *MASTERS}


@pytest.mark.parametrize("name", [*DERIVED, *MASTERS])
def test_each_file_has_the_size_in_its_name(name: str) -> None:
    """The name is the promise the README relies on."""
    assert size_of(chunks(MEDIA / name)) == named_size(name)


@pytest.mark.parametrize("name", DERIVED)
def test_a_derived_file_holds_pixels_only(name: str) -> None:
    """No EXIF, XMP, colour profile or content credentials."""
    assert set(chunks(MEDIA / name)) <= PIXEL_CHUNKS


@pytest.mark.parametrize("name", [name for name in DERIVED if name.startswith("icons/")])
def test_an_icon_has_an_alpha_channel(name: str) -> None:
    """VP8X flag 0x10: without it the icon is a black square on a light page."""
    assert chunks(MEDIA / name)[b"VP8X"][0] & 0x10


def test_the_readme_opens_with_the_icon_then_the_banner() -> None:
    """Both images exist, carry alt text and come before the pitch."""
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    top = readme.split("<!-- hacf:pitch -->", 1)[0]
    images = re.findall(r'<img src="\./(media/[^"]+)" alt="([^"]+)"', top)
    assert [path for path, _ in images] == [
        "media/icons/web/icon-256.webp",
        "media/banner/flagship/banner-flagship-1024x572.webp",
    ]
    for path in re.findall(r"media/[\w./-]+\.\w+", readme):
        assert (REPO_ROOT / path).is_file(), path
