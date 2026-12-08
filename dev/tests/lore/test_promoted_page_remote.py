"""The page the person approved, kept byte for byte; this pins the bytes, not the renderer."""

import hashlib
from pathlib import Path

PAGE = Path(__file__).resolve().parent / "fixtures" / "review_page" / "remote.html"
SHA256 = "b13adb3aef56c3773996bac80cecd66ac17a27b6281d2b45774e229d8c643dce"


def test_the_approved_page_is_kept_byte_for_byte() -> None:
    """The fixture has the approved page's sha256."""
    assert hashlib.sha256(PAGE.read_bytes()).hexdigest() == SHA256
