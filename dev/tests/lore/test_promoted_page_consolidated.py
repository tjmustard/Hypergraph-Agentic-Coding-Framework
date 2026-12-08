"""The page the person approved, kept byte for byte; this pins the bytes, not the renderer."""

import hashlib
from pathlib import Path

PAGE = Path(__file__).resolve().parent / "fixtures" / "review_page" / "consolidated.html"
SHA256 = "92c07fdf475978815a4702944d99e27dda57773307d1bf27125f9eee5f2a16f8"


def test_the_approved_page_is_kept_byte_for_byte() -> None:
    """The fixture has the approved page's sha256."""
    assert hashlib.sha256(PAGE.read_bytes()).hexdigest() == SHA256
