"""Every reader of `.agents/local/hacf.yml` tolerates a `data:` block (S10, Part C).

The data guard adds a `data:` key (guard, paths, project_id) to the tracked project config. Each
module of the kit that reads that file must load it without an error and read exactly what it read
without the key. Every project is synthetic and lives under tmp_path.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import pytest
import yaml
from test_sources_schema import SCRIPTS, make_repo

if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

import hyper_codegraph  # noqa: E402
import hyper_engine  # noqa: E402
import hyper_media  # noqa: E402
import hyper_migrate  # noqa: E402
import hyper_openrig  # noqa: E402
import hyper_readme  # noqa: E402
import hyper_scaffold  # noqa: E402

LOCAL = ".agents/local/hacf.yml"
USUAL = {
    "ides": ["claude", "cursor"],
    "code_graph": {"backend": "none"},
    "readme": {"roadmap_path": "docs/PLAN.md", "media": {"banner": ["800x200"]}},
    "openrig": {"range_probe": False},
    "orchestration": {},
}
DATA = {"guard": "warn", "paths": ["data/**", "**/*.xyz"], "project_id": "project-a"}


def project(tmp_path: Path, name: str, with_data: bool) -> Path:
    """A repository whose hacf.yml holds the usual keys, and the `data:` block when asked."""
    sub = tmp_path / name
    sub.mkdir()
    top = make_repo(sub)
    config = top / LOCAL
    config.parent.mkdir(parents=True)
    body: dict[str, Any] = {**USUAL, **({"data": DATA} if with_data else {})}
    config.write_text(yaml.safe_dump(body, sort_keys=False), encoding="utf-8")
    return top


def read_engine(top: Path) -> Any:
    """hyper_engine.resolve_config: the resolved configuration and the ignored overrides."""
    return hyper_engine.resolve_config(top)


def read_codegraph(top: Path) -> Any:
    """hyper_codegraph.load_local: the `code_graph` mapping."""
    section, path = hyper_codegraph.load_local(top)
    return section, path.name if path else None


def read_openrig(top: Path) -> Any:
    """hyper_openrig.range_probe_setting: (state, reason) of `openrig.range_probe`."""
    return hyper_openrig.range_probe_setting(top)


def read_media(top: Path) -> Any:
    """hyper_media.configured_sizes: the `readme.media.banner` sizes."""
    return hyper_media.configured_sizes("banner", top / LOCAL)


def read_migrate(top: Path) -> Any:
    """hyper_migrate.configured_ides: the firewall IDE ids."""
    hyper_migrate._load_modules()  # as main() does before it reads anything
    return hyper_migrate.configured_ides(top)


def read_readme(top: Path) -> Any:
    """hyper_readme.roadmap_path: the roadmap file's path."""
    return hyper_readme.roadmap_path(top)


def read_scaffold(top: Path) -> Any:
    """hyper_scaffold.check: every item's class, and the local file's planned step."""
    items = hyper_scaffold.check(top)
    steps = hyper_scaffold.plan(top, items)
    local = [(s.path, s.status) for s in steps if s.path == LOCAL]
    return [(i.item, i.cls) for i in items], local


READERS = {
    "hyper_engine.resolve_config": read_engine,
    "hyper_codegraph.load_local": read_codegraph,
    "hyper_openrig.range_probe_setting": read_openrig,
    "hyper_media.configured_sizes": read_media,
    "hyper_migrate.configured_ides": read_migrate,
    "hyper_readme.roadmap_path": read_readme,
    "hyper_scaffold.check+plan": read_scaffold,
}


@pytest.mark.parametrize("reader", list(READERS), ids=list(READERS))
def test_a_data_block_changes_nothing_a_reader_reads(tmp_path: Path, reader: str) -> None:
    """No error, and the same value as the same file without the `data:` key."""
    plain = READERS[reader](project(tmp_path, "plain", with_data=False))
    marked = READERS[reader](project(tmp_path, "marked", with_data=True))
    assert marked == plain


def test_the_readers_read_the_keys_they_own(tmp_path: Path) -> None:
    """The comparison above is not vacuous: the usual keys reach each reader."""
    top = project(tmp_path, "keys", with_data=True)
    assert read_readme(top) == "docs/PLAN.md"
    assert read_migrate(top) == ["claude", "cursor"]
    assert read_openrig(top)[0] == "disabled"
    assert [str(s) for s in read_media(top)] and read_codegraph(top)[0] == {"backend": "none"}
