"""The engine and the kept refs of proof candidates (B44, P354).

The engine's ref guard restores any ref change it did not make and blames the slice whose phase is
running, so the engine's own `proof` must write no kept ref.
"""

from __future__ import annotations

import engine_support as es
import pytest
from conftest import GitRepo

# Slice b stays in execute until slice a has recorded its proof and been integrated.
BODY = """
import glob, time
if phase == 'execute':
    name = 'a' if slice_id == {first!r} else 'b'
    Path('src/' + name).mkdir(parents=True, exist_ok=True)
    Path('src/' + name + '/x.txt').write_text('x\\n')
    if name == 'b':
        end = time.monotonic() + 60
        while time.monotonic() < end:
            events = glob.glob({runs!r} + '/*/events.jsonl')
            if '"integrated"' in ''.join(Path(p).read_text() for p in events):
                break
            time.sleep(0.05)
        else:
            sys.exit('slice a was not integrated while slice b executed')
"""


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    es.engine_env(monkeypatch, tmp_path)


def test_a_parallel_slice_is_not_blocked_by_a_proof(
    tmp_git_repo: GitRepo, run_script, tmp_path
) -> None:
    """Both slices end audited, with no ref_violation and no kept ref left behind."""
    repo = es.engine_repo(tmp_git_repo, run_script, names=())
    ids = es.v6_mission(repo, run_script, ("01-a", ["src/a/**"]), ("02-b", ["src/b/**"]))
    body = BODY.format(first=ids[0], runs=str(repo.path / ".agents" / "state" / "runs"))
    script = es.fake_script(tmp_path, body + es.AUDIT_PASS)

    rc = es.run(repo, es.make_probes(executor=es.fake_executor(script)))

    slices = es.state(repo)["slices"]
    assert {sid: slices[sid]["status"] for sid in ids} == dict.fromkeys(ids, "audited"), slices
    assert rc == 0
    assert not [e for e in es.events(repo) if "ref_violation" in str(e)]
    assert not [name for name in es.refs(repo) if name.startswith("refs/hacf/kept/")]
