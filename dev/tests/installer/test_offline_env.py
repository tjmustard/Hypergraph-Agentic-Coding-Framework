"""The installer tests cannot reach the network through git, curl or a Python client (R844).

Every fetch here names `example.invalid` and is stopped on this host, by git's protocol list or
by the dead proxy, so no name is resolved and nothing leaves the machine.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from .conftest import Upstream, install_env

DEAD_PROXY = "http://127.0.0.1:9"
URL = "https://example.invalid/"
PROXY_NAMES = ("http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY")


@pytest.fixture
def offline(monkeypatch: pytest.MonkeyPatch, scratch: Path) -> dict[str, str]:
    """Return install_env's environment on a host whose own settings exempt the target."""
    monkeypatch.setenv("no_proxy", "example.invalid")
    monkeypatch.setenv("NO_PROXY", "example.invalid")
    return install_env(scratch, Upstream(scratch / "none.git", "").url)


def _fetch(argv: list[str], env: dict[str, str], cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        argv, cwd=cwd, env=env, capture_output=True, text=True, timeout=10, check=False
    )


def test_the_guard_variables_are_set(offline: dict[str, str]) -> None:
    """Git is limited to `file`, every proxy name is dead and nothing is exempt."""
    assert offline["GIT_ALLOW_PROTOCOL"] == "file"
    assert [offline[name] for name in PROXY_NAMES] == [DEAD_PROXY] * len(PROXY_NAMES)
    assert offline["no_proxy"] == offline["NO_PROXY"] == ""


def test_git_refuses_https(offline: dict[str, str], scratch: Path) -> None:
    """Git stops at its protocol list, before any name or connection."""
    proc = _fetch(["git", "ls-remote", URL + "x.git"], offline, scratch)
    assert proc.returncode != 0
    assert "transport 'https' not allowed" in proc.stderr


def test_curl_is_sent_to_the_dead_proxy(offline: dict[str, str], scratch: Path) -> None:
    """The real curl (the PATH shim is bypassed) cannot connect to the proxy (exit 7)."""
    curl = shutil.which("curl")
    if curl is not None:
        proc = _fetch([curl, "-sS", URL], offline, scratch)
        assert proc.returncode == 7, proc.stderr


def test_a_python_client_is_sent_to_the_dead_proxy(offline: dict[str, str], scratch: Path) -> None:
    """A Python HTTP client (pip reads the same variables) is refused by the proxy port."""
    code = f"import urllib.request; urllib.request.urlopen({URL!r})"
    proc = _fetch([sys.executable, "-c", code], offline, scratch)
    assert proc.returncode != 0
    assert "Connection refused" in proc.stderr
