"""`hacf-state.py scan` (OPR.99.0.20.2): the rules, the allow-comment, the output and T-K1.

No full key-like literal is written here: every planted secret is joined from fragments at run time.
"""

from __future__ import annotations

import base64
import random
import re
import shutil
import string
import subprocess
import time

import pytest

from .conftest import RIG

# 40 distinct characters: about 5.3 bits of entropy per character.
RANDOM = (string.ascii_letters + string.digits)[7:47]
UPPER = (string.ascii_uppercase + string.digits) * 2


def join(*parts: str) -> str:
    """The text of a planted or near-miss fixture."""
    return "".join(parts)


def pem(kind: str) -> str:
    """The first line of a private-key block of `kind`."""
    return join("-" * 5, "BEGIN ", kind, "-" * 5)


# rule-id -> (text before the secret, the secret, text after it).
PLANTED = {
    "private-key-block": ("", pem(join("OPENSSH ", "PRIVATE", " KEY")), ""),
    "age-secret-key": ("value ", join("AGE-SECRET", "-KEY-1", UPPER[:58]), ""),
    "aws-access-key-id": ("id ", join("AK", "IA", UPPER[:16]), " here"),
    "github-token": ("use ", join("gh", "p_", RANDOM[:36]), ""),
    "gitlab-token": ("use ", join("gl", "pat-", RANDOM[:20]), ""),
    "slack-token": ("use ", join("xo", "xb-", RANDOM[:12]), ""),
    "anthropic-key": ("use ", join("sk-", "ant-", RANDOM[:24]), ""),
    "openai-key": ("use ", join("sk-", "proj-", RANDOM[:24]), ""),
    "google-api-key": ("use ", join("AI", "za", RANDOM[:35]), ""),
    "bearer": (join("Authorization", ": Bearer "), RANDOM[:24], ""),
    "url-credentials": ("git ", join("https", "://user:", RANDOM[:10], "@"), "host/repo"),
    "secret-assignment": (join("pass", "word = "), RANDOM[:12], ""),
    "high-entropy": ("the key is ", RANDOM, ""),
}

# rule-id -> lines that look close and must not fire any rule.
NEAR_MISS = {
    "private-key-block": [pem("PUBLIC KEY"), pem("CERTIFICATE")],
    "age-secret-key": [join("AGE-SECRET", "-KEY-1", UPPER[:57])],
    "aws-access-key-id": [join("AK", "IA", UPPER[:15]), join("XAK", "IA", UPPER[:16])],
    "github-token": [join("gh", "p_", RANDOM[:35]), join("github", "_pat_", RANDOM[:21])],
    "gitlab-token": [join("gl", "pat-", RANDOM[:19])],
    "slack-token": [join("xo", "xb-", RANDOM[:9]), join("xo", "xz-", RANDOM[:12])],
    "anthropic-key": [join("sk-", "ant-", RANDOM[:19])],
    "openai-key": [join("sk-", RANDOM[:19]), join("ta", "sk-", RANDOM[:24])],
    "google-api-key": [join("AI", "za", RANDOM[:34])],
    "bearer": [join("Authorization", ": Bearer ", RANDOM[:15])],
    "url-credentials": ["https://host:8080/path", "git@host:owner/repo", "https://user@host/"],
    "secret-assignment": [
        join("pass", "word = ", "<your-password-here>"),
        join("tok", "en: ", "${SERVICE_TOKEN}"),
        join("sec", "ret = ", "{value-from-vault}"),
        join("api", "_key=", "*" * 12),
        join("pass", "wd: ", "x" * 12),
        join("pass", "word = ", RANDOM[:7]),
    ],
    "high-entropy": [join("the key is ", "ab" * 20), join("commit ", RANDOM)],
}


# An age identity names SECRET and KEY itself, so high-entropy sees it too. Every other planted or
# near-miss line fires its own rule or nothing.
ALSO = {"age-secret-key": ["high-entropy"]}


def found(tool, line: str) -> list[str]:
    """The rule ids that `scan_paths` reports for one line."""
    return [f.rule for f in tool.scan_paths([("hacf/x.md", f"{line}\n".encode())])]


def scan(fix):
    """Run `hacf-state.py scan --rig <rig>` as a user does."""
    return fix.cli("scan", "--rig", RIG)


def test_the_rule_ids_are_the_specified_ones(tool) -> None:
    """Every rule has a planted fixture and a near-miss, and no rule is missing (MR 1, MR 5)."""
    ids = [rule for rule, _ in tool.SCAN_RULES]
    assert sorted(ids) == sorted(PLANTED) == sorted(NEAR_MISS)


@pytest.mark.parametrize("rule", PLANTED)
def test_planted_secret_fires_its_rule(tool, rule: str) -> None:
    """Each planted fixture fires its rule, and no other beyond the known overlap."""
    assert found(tool, "".join(PLANTED[rule])) == [rule, *ALSO.get(rule, [])]


@pytest.mark.parametrize("rule", NEAR_MISS)
def test_near_miss_does_not_fire(tool, rule: str) -> None:
    """Each near-miss fires nothing."""
    for line in NEAR_MISS[rule]:
        assert found(tool, line) == ALSO.get(rule, []), line


@pytest.mark.parametrize(
    "kind",
    [
        "OPENSSH PRIVATE" + " KEY",
        "RSA PRIVATE" + " KEY",
        "EC PRIVATE" + " KEY",
        "DSA PRIVATE" + " KEY",
        "PGP PRIVATE" + " KEY BLOCK",
        "PRIVATE" + " KEY",
        "ENCRYPTED PRIVATE" + " KEY",
    ],
)
def test_every_private_key_block_kind_fires(tool, kind: str) -> None:
    """OpenSSH, RSA, EC, DSA, PGP and PKCS#8 headers (MR 1)."""
    assert found(tool, pem(kind)) == ["private-key-block"]


@pytest.mark.parametrize(
    ("rule", "secret"),
    [
        ("aws-access-key-id", join("AS", "IA", UPPER[:16])),
        *(("github-token", join("gh", c, "_", RANDOM[:36])) for c in "pousr"),
        ("github-token", join("github", "_pat_", RANDOM[:22])),
        ("openai-key", join("sk-", RANDOM[:24])),
    ],
)
def test_other_spellings_fire(tool, rule: str, secret: str) -> None:
    """The other prefixes of the rules that have several (MR 1)."""
    assert found(tool, f"use {secret}") == [rule]


def test_an_anthropic_key_never_fires_openai_key(tool) -> None:
    """`sk-ant-` belongs to anthropic-key alone, also when that rule is allowed (MR 1)."""
    line = "".join(PLANTED["anthropic-key"])
    assert found(tool, line) == ["anthropic-key"]
    findings = tool.scan_paths([("x", f"{line} # hacf-state: allow anthropic-key".encode())])
    assert [(f.rule, f.allowed) for f in findings] == [("anthropic-key", True)]


def test_a_real_value_after_a_placeholder_still_fires(tool) -> None:
    """A placeholder does not hide a second assignment on the same line."""
    line = join("pass", "word = ", "x" * 8, " tok", "en = ", RANDOM[-12:])
    assert found(tool, line) == ["secret-assignment"]


def test_findings_are_sorted_by_path_line_and_rule(tool) -> None:
    """`scan_paths` orders by display path, then line number, then rule id (MR 3, MR 4)."""
    both = "".join(PLANTED["slack-token"]) + " " + "".join(PLANTED["gitlab-token"])
    one = "".join(PLANTED["aws-access-key-id"])
    data = "\n".join(["", both, *[""] * 7, one]).encode()
    findings = tool.scan_paths([("b", data), ("a", one.encode())])
    assert [(f.path, f.line, f.rule) for f in findings] == [
        ("a", 1, "aws-access-key-id"),
        ("b", 2, "gitlab-token"),
        ("b", 2, "slack-token"),
        ("b", 10, "aws-access-key-id"),
    ]


def test_bytes_that_are_not_utf8_are_still_scanned(tool) -> None:
    """`scan_paths` takes any bytes, as the staged copy may be handed to it (MR 4)."""
    data = b"\xff\xfe\n" + "".join(PLANTED["github-token"]).encode() + b"\r\n"
    findings = tool.scan_paths([("x", data)])
    assert [(f.line, f.rule) for f in findings] == [(2, "github-token")]


def test_the_allow_comment_suppresses_one_rule_on_one_line(fix) -> None:
    """A suppression is listed, covers only its rule and line, and exits 0 alone (MR 2)."""
    gitlab = "".join(PLANTED["gitlab-token"])
    slack = "".join(PLANTED["slack-token"])
    fix.put("hacf", "handoffs/a.md", f"{gitlab} <!-- hacf-state: allow gitlab-token -->\n")
    done = scan(fix)
    assert done.returncode == 0, done.stderr
    assert done.stdout == "hacf/handoffs/a.md:1:gitlab-token (allowed)\n"
    fix.put(
        "hacf",
        "handoffs/a.md",
        f"{gitlab} {slack} # hacf-state: allow gitlab-token\n{gitlab}\n",
    )
    done = scan(fix)
    assert done.returncode == 3, done.stderr
    assert done.stdout.splitlines() == [
        "hacf/handoffs/a.md:1:gitlab-token (allowed)",
        "hacf/handoffs/a.md:1:slack-token",
        "hacf/handoffs/a.md:2:gitlab-token",
    ]


def test_an_allow_comment_for_another_rule_suppresses_nothing(tool) -> None:
    """Only the named rule is suppressed, and the name must be whole."""
    line = "".join(PLANTED["gitlab-token"])
    for comment in ("hacf-state: allow slack-token", "hacf-state: allow gitlab-tokens"):
        findings = tool.scan_paths([("x", f"{line} {comment}".encode())])
        assert [(f.rule, f.allowed) for f in findings] == [("gitlab-token", False)]


def test_each_rule_on_a_line_needs_its_own_allow_comment(fix) -> None:
    """The words of an allow-comment count as the line's context for high-entropy (MR 1, MR 2)."""
    line = "".join(PLANTED["github-token"])
    fix.put("hacf", "briefs/a.md", f"{line} hacf-state: allow github-token\n")
    done = scan(fix)
    assert done.returncode == 3, done.stderr
    assert done.stdout.splitlines() == [
        "hacf/briefs/a.md:1:github-token (allowed)",
        "hacf/briefs/a.md:1:high-entropy",
    ]
    both = f"{line} hacf-state: allow github-token hacf-state: allow high-entropy\n"
    fix.put("hacf", "briefs/a.md", both)
    done = scan(fix)
    assert done.returncode == 0, done.stderr
    assert done.stdout.splitlines() == [
        "hacf/briefs/a.md:1:github-token (allowed)",
        "hacf/briefs/a.md:1:high-entropy (allowed)",
    ]


@pytest.mark.parametrize("rule", PLANTED)
def test_no_matched_text_reaches_stdout_or_stderr(fix, tool, rule: str) -> None:
    """The value is in no output and in no finding, found or allowed (MR 3)."""
    before, secret, after = PLANTED[rule]
    line = f"{before}{secret}{after}"
    fix.put("project", "spec/process/n.md", f"{line}\n{line} hacf-state: allow {rule}\n")
    done = scan(fix)
    assert done.returncode == 3, done.stderr
    lines = done.stdout.splitlines()
    assert f"project/spec/process/n.md:1:{rule}" in lines
    assert f"project/spec/process/n.md:2:{rule} (allowed)" in lines
    assert secret not in done.stdout
    assert secret not in done.stderr
    assert secret not in repr(tool.scan_paths([("x", line.encode())]))


def test_a_clean_set_prints_nothing_and_exits_0(fix) -> None:
    """No finding, no output."""
    fix.put("hacf", "current-run.md", "# Current run\nPhase: 2.execute\n")
    done = scan(fix)
    assert (done.returncode, done.stdout) == (0, ""), done.stderr


def test_every_root_is_scanned_and_named(fix) -> None:
    """Paths are prefixed by their root name, in path order (MR 3)."""
    line = "".join(PLANTED["github-token"])
    fix.put("topology", "LEARNED.md", line)
    fix.put("rigspec", "culture.md", line)
    fix.put("project", "spec/active/Draft.md", line)
    fix.put("hacf", "loops/a.md", line)
    done = scan(fix)
    assert done.returncode == 3, done.stderr
    assert done.stdout.splitlines() == [
        "hacf/loops/a.md:1:github-token",
        "project/spec/active/Draft.md:1:github-token",
        "rigspec/culture.md:1:github-token",
        "topology/LEARNED.md:1:github-token",
    ]


def test_a_file_plan_excluded_is_not_scanned(fix) -> None:
    """Denied, not allowed, over-cap and binary files are never scanned."""
    line = "".join(PLANTED["github-token"])
    fix.put("project", "spec/process/credentials.md", line)
    fix.put("project", "spec/process/record.md", line)
    fix.put("project", "notes.md", line)
    fix.put("hacf", "handoffs/big.md", line + "\n" + "a " * (200 * 1024))
    fix.put("hacf", "handoffs/binary.md", line.encode() + b"\0")
    done = scan(fix)
    assert (done.returncode, done.stdout) == (0, ""), done.stderr


def test_a_key_path_inside_a_root_exits_7_and_scans_nothing(fix) -> None:
    """`scan` refuses the same layout `plan` refuses (T-K2)."""
    fix.put("hacf", "handoffs/a.md", "".join(PLANTED["github-token"]))
    fix.set(key_paths=[str(fix.hacf / "identity.txt")])
    done = scan(fix)
    assert (done.returncode, done.stdout) == (7, "KEY PATH INSIDE ROOT: hacf\n"), done.stderr


def test_a_copied_age_identity_fires_age_secret_key(fix, tmp_path) -> None:
    """T-K1 (scanner part): a real identity copied into an allowed file is found, never printed."""
    keygen = shutil.which("age-keygen")
    assert keygen, "age not installed (dev requirement)"
    identity = tmp_path / "identity.txt"
    subprocess.run([keygen, "-o", str(identity)], capture_output=True, check=True, timeout=60)
    text = identity.read_text(encoding="utf-8")
    (number,) = [n for n, s in enumerate(text.splitlines(), 1) if s.startswith("AGE-SECRET")]
    secret = text.splitlines()[number - 1]
    fix.put("hacf", "briefs/copied.md", text)
    done = scan(fix)
    assert done.returncode == 3, done.stderr
    assert f"hacf/briefs/copied.md:{number}:age-secret-key" in done.stdout.splitlines()
    assert secret not in done.stdout + done.stderr


def test_an_openssh_private_key_block_fires_private_key_block(fix) -> None:
    """A whole block, found at its header line (MR 5)."""
    block = [
        pem(join("OPENSSH ", "PRIVATE", " KEY")),
        RANDOM,
        join("-" * 5, "END OPENSSH ", "PRIVATE", " KEY", "-" * 5),
    ]
    fix.put("project", "spec/process/k.md", "\n".join(["intro", *block]) + "\n")
    done = scan(fix)
    assert done.returncode == 3, done.stderr
    assert done.stdout == "project/spec/process/k.md:2:private-key-block\n"


# ------------------------------------------------------------------ precision (OPR.99.0.20.7)

ALNUM = string.ascii_letters + string.digits
BASE64 = ALNUM + "+/"


def drawn(seed: int, alphabet: str, size: int) -> str:
    """`size` characters of `alphabet` from a seeded generator: random-looking and repeatable."""
    rng = random.Random(seed)
    return "".join(rng.choice(alphabet) for _ in range(size))


def raw(seed: int, size: int) -> bytes:
    """`size` seeded random bytes."""
    return random.Random(seed).randbytes(size)


ABSOLUTE = "/".join(["", "srv", "Quartz-Fjord", "mnt42", "Vexing_Bumblebee", "kj9", "ZephyrDawn"])
HOMEWARD = "/".join(["", "Quartz-Fjord", "mnt42", "Vexing_Bumblebee", "kj9", "ZephyrDawn"])
RELATIVE = "/".join(["Quartz-Fjord", "mnt42", "Vexing_Bumblebee", "kj9", "Zephyr", "notes"])
UNDERSCORED = "_".join(["Quartz", "fjord", "VEXING", "bumblebee", "2049", "Zephyr", "jk"])
HYPHENATED = "-".join(["Quartz", "fjord", "VEXING", "bumblebee", "2049", "Zephyr", "jk"])

# case -> (text before the token, the token): each would have fired before the shape tests.
NOT_A_SECRET = {
    "absolute-path": ("the token file is ", ABSOLUTE),
    "home-path": ("the token file is ~", HOMEWARD),
    "relative-path": ("the key lives in ", RELATIVE),
    "underscored-identifier": ("the key name is ", UNDERSCORED),
    "hyphenated-identifier": ("the token name is ", HYPHENATED),
}


@pytest.mark.parametrize("case", NOT_A_SECRET)
def test_a_path_or_joined_words_do_not_fire_high_entropy(tool, case: str) -> None:
    """A path and joined words are quiet, though the whole token is long and mixed (MR 1, MR 4)."""
    before, token = NOT_A_SECRET[case]
    line = before + token
    pattern = dict(tool.SCAN_RULES)["high-entropy"][0]
    assert [m["token"] for m in pattern.finditer(line)] == [token]
    assert len(token) >= 32
    assert tool._entropy(token) >= tool._ENTROPY_BITS
    assert found(tool, line) == []


# case -> a token that high-entropy must still report.
STILL_A_SECRET = {
    "base64-of-32-bytes": base64.b64encode(raw(3, 32)).decode(),
    "base64-alphabet-with-slash": drawn(8, BASE64, 40),
    "base64-slash-no-plus": "/".join([drawn(6, ALNUM, 20), drawn(7, ALNUM, 19)]),
    "urlsafe-base64-of-32-bytes": base64.urlsafe_b64encode(raw(13, 32)).decode(),
    "path-with-a-random-segment": "/".join(["vault-data", drawn(13, ALNUM, 40), "item"]),
    "identifier-with-a-mixed-part": "_".join(["cedar", "harbor", drawn(17, ALNUM, 24), "lamp"]),
}


def test_the_still_fire_fixtures_have_the_shapes_they_name() -> None:
    """The seeded draws hold the characters that make each case worth testing (MR 4)."""
    assert "/" in STILL_A_SECRET["base64-of-32-bytes"]
    assert "/" in STILL_A_SECRET["base64-alphabet-with-slash"]
    assert not set("+=_-") & set(STILL_A_SECRET["base64-slash-no-plus"])
    assert set("_-") & set(STILL_A_SECRET["urlsafe-base64-of-32-bytes"])
    assert "/" not in STILL_A_SECRET["urlsafe-base64-of-32-bytes"]


@pytest.mark.parametrize("case", STILL_A_SECRET)
def test_a_secret_shaped_token_still_fires_high_entropy(tool, case: str) -> None:
    """Base64, URL-safe base64, a random path segment and a mixed part still fire (MR 4)."""
    assert found(tool, f"the key is {STILL_A_SECRET[case]}") == ["high-entropy"]


def url(password: str) -> str:
    """A URL that carries a user and a password."""
    return join("https", "://user:", password, "@", "host/repo")


@pytest.mark.parametrize("size", [10, 256])
def test_a_url_with_credentials_still_fires(tool, size: int) -> None:
    """A plain one, and a password at the bound of 256 characters (MR 2, MR 4)."""
    assert found(tool, f"git {url(drawn(19, ALNUM, size))}") == ["url-credentials"]


def test_a_long_unbroken_line_scans_in_under_a_second(tool) -> None:
    """256 KB of `a-b-` on one line: url-credentials is linear (MR 2, MR 4)."""
    line = "a-b-" * (64 * 1024)
    assert len(line) == 256 * 1024
    start = time.perf_counter()
    assert found(tool, line) == []
    seconds = time.perf_counter() - start
    assert seconds < 1.0, f"{seconds:.3f} s"


def test_the_other_rules_and_the_key_markers_are_unchanged(tool) -> None:
    """Slice 02's eleven other rules and `KEY_MARKERS`, pattern for pattern (MR 3)."""
    dashes = "-" * 5
    expected = {
        "private-key-block": [
            join(dashes, "BEGIN ", "[A-Z0-9 ]*PRIVATE", " KEY(?: BLOCK)?", dashes)
        ],
        "age-secret-key": [join("AGE-SECRET", "-KEY-1", "[0-9A-Z]{58}")],
        "aws-access-key-id": [join(r"\b(?:AK", "IA|AS", r"IA)[0-9A-Z]{16}\b")],
        "github-token": [
            join(r"\bgh", r"[pousr]_[A-Za-z0-9]{36,}\b"),
            join(r"\bgithub", r"_pat_[A-Za-z0-9_]{22,}\b"),
        ],
        "gitlab-token": [join(r"\bgl", r"pat-[A-Za-z0-9_-]{20,}\b")],
        "slack-token": [join(r"\bxo", r"x[abprs]-[A-Za-z0-9-]{10,}\b")],
        "anthropic-key": [join(r"\bsk-", "ant-", "[A-Za-z0-9_-]{20,}")],
        "openai-key": [join(r"\bsk-", "(?!ant-)(?:proj-)?", "[A-Za-z0-9_-]{20,}")],
        "google-api-key": [join(r"\bAI", r"za[0-9A-Za-z_-]{35}\b")],
        "bearer": [join(r"(?i)authorization:\s*", r"bearer\s+[A-Za-z0-9._~+/=-]{16,}")],
        "secret-assignment": [
            join(
                r"(?i)\b(?:password|passwd|secret|token|api[_-]?key)\b",
                r"""\s*[:=]\s*['"]?(?P<value>[^\s'"<>{}$]{8,})""",
            )
        ],
    }
    rules = {rule: [p.pattern for p in patterns] for rule, patterns in tool.SCAN_RULES}
    assert {r: p for r, p in rules.items() if r not in ("high-entropy", "url-credentials")} == (
        expected
    )
    assert rules["high-entropy"] == [r"(?P<token>[A-Za-z0-9+/=_-]{32,})"]
    assert (tool._ENTROPY_CONTEXT.pattern, tool._ENTROPY_BITS) == ("key|secret|token|password", 4.0)
    markers = (join("AGE-SECRET", "-KEY-1"), join("PRIVATE ", "KEY", dashes))
    assert tool.KEY_MARKERS == tuple(marker.encode() for marker in markers)


# ------------------------------------------------------------------ residue (OPR.99.0.20.9)


def hexed(seed: int, size: int) -> str:
    """`size` seeded lower-case hex digits."""
    return drawn(seed, "0123456789abcdef", size)


def digits(seed: int, size: int) -> str:
    """`size` seeded decimal digits."""
    return drawn(seed, string.digits, size)


STAMP = join(digits(41, 8), "T", digits(42, 4), "Z")
QUEUE_ID = "-".join(["qitem", "34567890" + "129876", "abcdef" + "abcdef" + "2457"])
VTAG = "v" + digits(45, 3)

# case -> (text before the token, the token): each fired under slice 07's rule.
IDENTIFIERS = {
    "queue-id": ("the token row is ", QUEUE_ID),
    "assigned-queue-id": ("the token ", "=".join(["Handoff", QUEUE_ID])),
    "path-with-a-stamp": (
        "the key file is ",
        "/".join(["Quartz-notes", "-".join(["Jukeboxwharf", "Glyphmanicured", STAMP])]),
    ),
    "path-with-a-version-tag": (
        "the key file is ",
        "/".join(["Quartz-notes", "-".join([VTAG, "Fjord", "Zephyr", "paused", hexed(46, 8)])]),
    ),
    "seven-parts-with-an-assignment": (
        "the token is ",
        "-".join(["Quartz", "fjord", "owner=Bumblebee", "VEXING", "2049", "Zephyr"]),
    ),
}


def assert_would_have_fired(tool, before: str, token: str) -> None:
    """The token is one regex match on a context line, long and mixed enough to be judged."""
    line = before + token
    pattern = dict(tool.SCAN_RULES)["high-entropy"][0]
    assert tool._ENTROPY_CONTEXT.search(line)
    assert [m["token"] for m in pattern.finditer(line)] == [token]
    assert len(token) >= 32
    assert tool._entropy(token) >= tool._ENTROPY_BITS


def slice_07_high_entropy(tool, token: str) -> bool:
    """`_high_entropy` as slice 07 left it, for the shapes R1 must judge the same."""

    def random_looking(part: str) -> bool:
        parts = re.split("[_-]", part)
        if len(parts) >= 3 and all(tool._WORD.fullmatch(p) for p in parts):
            return False
        return len(part) >= 32 and tool._entropy(part) >= 4.0

    if not random_looking(token):
        return False
    if "/" in token and set("_-") & set(token) and not set("=+") & set(token):
        return any(random_looking(segment) for segment in token.split("/"))
    return True


@pytest.mark.parametrize("case", IDENTIFIERS)
def test_an_identifier_with_a_stamp_tag_assignment_or_one_hex_part_is_quiet(tool, case) -> None:
    """MR 3 (R1): must not fire."""
    before, token = IDENTIFIERS[case]
    assert_would_have_fired(tool, before, token)
    assert slice_07_high_entropy(tool, token) is True
    assert found(tool, before + token) == []


def mixed(rng: random.Random, alphabet: str, size: int) -> str:
    """`size` characters of `alphabet` from `rng`."""
    return "".join(rng.choice(alphabet) for _ in range(size))


# case -> a generator of one token R1 must still report.
DRAWS = {
    "base64-of-32-bytes": lambda r: base64.b64encode(r.randbytes(32)).decode(),
    "urlsafe-base64-of-32-bytes": lambda r: base64.urlsafe_b64encode(r.randbytes(32)).decode(),
    "forty-with-dash-and-underscore": lambda r: mixed(r, ALNUM + "_-", 40),
    "assigned-base64": lambda r: "Value=" + base64.b64encode(r.randbytes(32)).decode(),
    "three-random-parts": lambda r: "-".join(mixed(r, ALNUM, 12) for _ in range(3)),
}


@pytest.mark.parametrize("case", DRAWS)
def test_a_random_token_still_fires_every_time(tool, case: str) -> None:
    """MR 7 (R1 must still fire): fire rate 1.0 over 1,000 seeded draws."""
    rng = random.Random(97)
    tokens = [DRAWS[case](rng) for _ in range(1000)]
    assert sum(tool._high_entropy(token) for token in tokens) == len(tokens)
    assert found(tool, f"the key is {tokens[0]}") == ["high-entropy"]


def uuid4_with_every_digit_twice(seed: int) -> str:
    """A version 4 UUID flat enough to reach 4.0 bits, which a hex alphabet rarely does."""
    rng = random.Random(seed)
    flat = list("0123456789abcdef" * 2)
    while not (flat[12] == "4" and flat[16] in "89ab"):
        rng.shuffle(flat)
    cuts = (0, 8, 12, 16, 20, 32)
    return "-".join("".join(flat[a:b]) for a, b in zip(cuts, cuts[1:]))


# case -> one token with too long a hex part, or more than one.
HEX_SHAPES = {
    "long-hex-part": "-".join(["Quartz", "fjord", hexed(51, 32)]),
    "uuid": uuid4_with_every_digit_twice(60),
    "two-hex-parts": "-".join(["Quartz", hexed(71, 16), hexed(72, 16)]),
}


@pytest.mark.parametrize("case", HEX_SHAPES)
def test_a_long_or_second_hex_part_is_judged_as_before(tool, case: str) -> None:
    """MR 3: why only one hex part of at most 16."""
    token = HEX_SHAPES[case]
    assert_would_have_fired(tool, "the key is ", token)
    assert slice_07_high_entropy(tool, token) is True
    assert tool._high_entropy(token) is True
    assert found(tool, f"the key is {token}") == ["high-entropy"]


# `token` followed by a lower-case word, which fired before R3.
TOKEN_WORDS = [
    join("the tok", "en: ", "unchanged"),
    join("TOK", "EN=", "unchanged"),
    join("tok", "en = '", "unchanged", "'"),
]


@pytest.mark.parametrize("line", TOKEN_WORDS)
def test_token_followed_by_a_lower_case_word_is_not_an_assignment(tool, line: str) -> None:
    """MR 5 (R3): must not fire, though the regex still matches."""
    pattern = dict(tool.SCAN_RULES)["secret-assignment"][0]
    (match,) = pattern.finditer(line)
    assert re.fullmatch("[a-z]+", match["value"]) and len(match["value"]) >= 8
    assert found(tool, line) == []


@pytest.mark.parametrize(
    "line",
    [
        join("tok", "en = ", drawn(81, ALNUM, 20)),
        join("tok", "en=", "unchanged", "2049"),
        join("tok", "en=", "Unchanged"),
        join("tok", "en: ", "un-changed"),
        join("pass", "word = ", "unchanged"),
        join("pass", "wd = ", "unchanged"),
        join("sec", "ret: ", "unchanged"),
        join("api", "_key=", base64.b64encode(raw(82, 24)).decode()),
        join("api", "-key: ", "unchanged"),
        join("tok", "en: ", "unchanged", " pass", "word: ", "unchanged"),
    ],
)
def test_other_assignments_still_fire(tool, line: str) -> None:
    """MR 5: only `token` with lower-case letters alone is skipped."""
    assert "secret-assignment" in found(tool, line)


def test_the_token_regex_and_thresholds_are_unchanged(tool) -> None:
    """MR 6, with `test_the_other_rules_and_the_key_markers_are_unchanged` for the rest."""
    assert (tool._ENTROPY_BITS, tool._ENTROPY_CHARS) == (4.0, 32)
    assert tool._WORD.pattern == "[a-z]{1,20}|[A-Z][a-z]{0,19}|[A-Z]{1,20}|[0-9]{1,20}"
