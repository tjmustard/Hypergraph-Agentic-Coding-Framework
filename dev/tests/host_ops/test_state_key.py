"""The `state` key of host.yml (OPR.99.0.20.1): hacf-host accepts a mapping and checks no more."""

from __future__ import annotations

import re

import pytest
import yaml

from .conftest import EXAMPLE
from .test_core import cli

FULL = """\
state:
  host_label: here
  deny: ["**/*record*"]
  age_recipients: [age1example]
  key_paths: [~/.config/age/identity]
  metadata_only_rigs: [kernel]
  rigs:
    some-rig:
      allow: [{hacf: "notes/*.md"}]
      allow_exact: [{hacf: loops/one.md}]
      approved_rules_sha256: "0000000000000000000000000000000000000000000000000000000000000000"
      remote: file:///nowhere
      deploy_key: ~/.ssh/state-key
"""


@pytest.mark.parametrize("text", ["state: {}\n", FULL, "state: {anything: [1]}\n"])
def test_config_check_accepts_a_state_mapping(host, text: str) -> None:
    """Any mapping passes: its contents are hacf-state.py's to check."""
    host.write_config(text)
    done = cli("config", "check")
    assert done.returncode == 0, done.stdout + done.stderr


@pytest.mark.parametrize("text", ["state: []\n", "state:\n", "state: a\n"])
def test_config_check_refuses_a_state_that_is_not_a_mapping(host, tool, text: str) -> None:
    """Anything else is `expected a mapping`, and the default stays."""
    path = host.write_config(text)
    config, problems = tool.load_config(path)
    assert problems == ["host.yml: state: expected a mapping"]
    assert config["state"] == {}
    done = cli("config", "check")
    assert done.returncode != 0
    assert "host.yml: state: expected a mapping" in done.stdout + done.stderr


def test_the_example_documents_state_commented_out(tool) -> None:
    """host.example.yml names each key, after autopark, and sets nothing."""
    text = EXAMPLE.read_text(encoding="utf-8")
    assert yaml.safe_load(text)["state"] == {}
    block = text[text.index("restore_timeout_s: 900") :]
    for key in (
        "host_label",
        "deny",
        "age_recipients",
        "key_paths",
        "metadata_only_rigs",
        "rigs",
        "allow",
        "allow_exact",
        "approved_rules_sha256",
        "remote",
        "deploy_key",
    ):
        assert re.search(rf"^#\s+{key}:", block, re.M), key
    lines = block.splitlines()
    shown = "\n".join(line[4:] for line in lines[lines.index("#   state:") :] if line[:1] == "#")
    example = yaml.safe_load(shown)
    assert list(example) == ["state"]
    assert tool.check_config(example)[1] == []
