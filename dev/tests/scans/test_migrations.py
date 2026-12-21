"""`hyper_scans.py migrations` (v0618 slice 06, OPR.99.0.33.6: T1 to T7).

Every migration file here is bytes a test writes: a statement, a comment or a string over a table
called `accounts`. No SQL parser or linter is read or used. The report never holds SQL text, and a
test id never does either: each parametrised case has an explicit id. The `hyper_pr.py check` cases
use the fixture the pull-request tests already have (`dev/tests/pr/conftest.py`): slice 06's own
fixture, which T7 names, is that world with a migration branch, and its golden outputs were
recorded at the slice's Start commit, before any code of the slice existed.
"""

from __future__ import annotations

import json
import re
import subprocess
import sys

import pytest
from conftest import REPO_ROOT

# The fixture of v0617's pull-request slices: `world` is a project, a bare remote and a host clone.
from pr.conftest import world  # noqa: F401
from pr.test_check import (
    ADVICE,
    check,
    checked,
    commit_file,
    good,
    reasons,
    run_check,
    says,
    shown,
    then,
)

SCRIPT = REPO_ROOT / ".agents" / "scripts" / "hyper_scans.py"
GLOB = "db/migrations/*.sql"
MARKER = "-- hacf: expand-contract"


def scans():
    """The module under test; imported late, so that a missing function fails each test alone."""
    import hyper_scans

    return hyper_scans


def found(text: str, added: set[int] | None = None) -> list[tuple[int, str]]:
    """The (line, label) pairs of one file's text; `None` means every line is added."""
    return scans().file_findings(text, added)[0]


def labels(text: str) -> list[str]:
    """Only the labels of `found`."""
    return [label for _line, label in found(text)]


# ---- T1: each rule of MR 3 ----------------------------------------------------------------

RULES = [
    pytest.param("DROP TABLE accounts;", "drops a table", id="drop-table"),
    pytest.param("DROP TABLE IF EXISTS accounts;", "drops a table", id="drop-table-if-exists"),
    pytest.param("ALTER TABLE accounts DROP COLUMN email;", "drops a column", id="drop-column"),
    pytest.param("ALTER TABLE accounts DROP email;", "drops a column", id="drop-bare-column"),
    pytest.param(
        "ALTER TABLE accounts DROP COLUMN IF EXISTS email;", "drops a column", id="drop-if-exists"
    ),
    pytest.param("TRUNCATE accounts;", "truncates a table", id="truncate"),
    pytest.param("TRUNCATE TABLE accounts;", "truncates a table", id="truncate-table"),
    pytest.param(
        "ALTER TABLE accounts RENAME TO users;", "renames a table or column", id="rename-table"
    ),
    pytest.param(
        "ALTER TABLE accounts RENAME COLUMN a TO b;",
        "renames a table or column",
        id="rename-column",
    ),
    pytest.param(
        "ALTER TABLE accounts ALTER COLUMN a TYPE bigint;",
        "changes a column's type",
        id="retype",
    ),
    pytest.param(
        "ALTER TABLE accounts ALTER a SET DATA TYPE bigint;",
        "changes a column's type",
        id="retype-set-data",
    ),
    pytest.param(
        "ALTER TABLE accounts ALTER COLUMN a SET NOT NULL;",
        "sets a column NOT NULL",
        id="set-not-null",
    ),
    pytest.param(
        "ALTER TABLE accounts ADD COLUMN a int NOT NULL;",
        "adds a NOT NULL column with no default",
        id="add-not-null",
    ),
    pytest.param(
        "ALTER TABLE accounts ADD a int NOT NULL;",
        "adds a NOT NULL column with no default",
        id="add-bare-not-null",
    ),
    pytest.param(
        "alter   table\n  accounts\n  drop\n  column email;",
        "drops a column",
        id="case-and-whitespace",
    ),
    pytest.param(
        'ALTER TABLE "accounts" DROP COLUMN "email";', "drops a column", id="quoted-identifiers"
    ),
    pytest.param(
        "ALTER TABLE ONLY public.accounts DROP COLUMN email;", "drops a column", id="only-schema"
    ),
    pytest.param(
        'ALTER TABLE "public"."accounts" DROP COLUMN "email";',
        "drops a column",
        id="quoted-schema-and-table",
    ),
    pytest.param(
        'ALTER TABLE "public".accounts DROP COLUMN email;',
        "drops a column",
        id="quoted-schema-bare-table",
    ),
    pytest.param(
        'ALTER TABLE "a""b" DROP COLUMN c;', "drops a column", id="doubled-quote-in-table-name"
    ),
    pytest.param(
        'ALTER TABLE "my table" DROP COLUMN c;', "drops a column", id="quoted-name-with-a-space"
    ),
    pytest.param(
        'ALTER TABLE "public"."accounts" RENAME TO users;',
        "renames a table or column",
        id="quoted-schema-rename",
    ),
    pytest.param(
        'ALTER TABLE "public"."accounts" ALTER COLUMN a TYPE bigint;',
        "changes a column's type",
        id="quoted-schema-retype",
    ),
    pytest.param(
        'ALTER TABLE ONLY "public"."accounts" ADD COLUMN a int NOT NULL;',
        "adds a NOT NULL column with no default",
        id="quoted-schema-add-not-null",
    ),
    pytest.param(
        'ALTER TABLE "public"."accounts" ALTER COLUMN a SET NOT NULL;',
        "sets a column NOT NULL",
        id="quoted-schema-set-not-null",
    ),
    pytest.param(
        "ALTER TABLE accounts ADD COLUMN b int, DROP COLUMN email;",
        "drops a column",
        id="second-action",
    ),
    pytest.param(
        "ALTER TABLE accounts ADD COLUMN a int NOT NULL, ADD COLUMN b int DEFAULT 0;",
        "adds a NOT NULL column with no default",
        id="default-on-another-action",
    ),
]


@pytest.mark.parametrize(("sql", "label"), RULES)
def test_t1_each_rule_finds_its_statement_with_its_line(sql: str, label: str) -> None:
    """T1: one statement, found at the line it starts on, with the rule's label."""
    assert found(f"-- a first line\n{sql}\n") == [(2, label)]


def test_t1_two_rules_in_one_statement_are_one_finding_with_both_labels() -> None:
    """One statement is one finding; its labels are joined, in the order of its actions."""
    text = "ALTER TABLE accounts DROP COLUMN a, ALTER COLUMN b SET NOT NULL;"
    assert found(text) == [(1, "drops a column, sets a column NOT NULL")]


def git_repo_with(repo, rel: str, text: str):
    """Write one file, stage it and return the repo."""
    repo.write(rel, text)
    repo.git("add", "--", rel)
    return repo


def cli(repo, *args: str) -> subprocess.CompletedProcess:
    """`hyper_scans.py migrations <args>` in the repository."""
    return subprocess.run(
        [sys.executable, "-B", str(SCRIPT), "migrations", *args],
        cwd=repo.path,
        env={**repo.env, "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


ALL_RULES = "\n".join(
    [
        "SELECT 1;",  # 1
        "DROP TABLE accounts;",  # 2
        "ALTER TABLE accounts DROP COLUMN email;",  # 3
        "TRUNCATE accounts;",  # 4
        "ALTER TABLE accounts RENAME TO users;",  # 5
        "ALTER TABLE accounts ALTER COLUMN a TYPE bigint;",  # 6
        "ALTER TABLE accounts ALTER COLUMN a SET NOT NULL;",  # 7
        "ALTER TABLE accounts ADD COLUMN a int NOT NULL;",  # 8
        "",
    ]
)
ALL_LINES = [
    "db/migrations/0001.sql:2: drops a table",
    "db/migrations/0001.sql:3: drops a column",
    "db/migrations/0001.sql:4: truncates a table",
    "db/migrations/0001.sql:5: renames a table or column",
    "db/migrations/0001.sql:6: changes a column's type",
    "db/migrations/0001.sql:7: sets a column NOT NULL",
    "db/migrations/0001.sql:8: adds a NOT NULL column with no default",
]


def test_t1_the_command_prints_file_line_and_label_and_never_the_sql(tmp_git_repo) -> None:
    """T1: exit 1; a line for each statement; the statement's own words are in no output."""
    repo = git_repo_with(tmp_git_repo, "db/migrations/0001.sql", ALL_RULES)
    done = cli(repo, "--staged", "--paths", GLOB)
    assert done.returncode == 1, done.stdout + done.stderr
    assert done.stdout.splitlines() == ALL_LINES
    both = done.stdout + done.stderr
    for word in ("accounts", "email", "bigint", "users", "SELECT"):
        assert word not in both, "SQL text reached the output"


def test_t1_json_has_the_same_rows_and_no_sql(tmp_git_repo) -> None:
    """`--json`: file, line, label and `excused`; no statement text."""
    repo = git_repo_with(tmp_git_repo, "db/migrations/0001.sql", ALL_RULES)
    done = cli(repo, "--staged", "--paths", GLOB, "--json")
    assert done.returncode == 1, done.stdout + done.stderr
    data = json.loads(done.stdout)
    assert [(h["file"], h["line"], h["label"], h["excused"]) for h in data["hits"]] == [
        ("db/migrations/0001.sql", int(line.split(":")[1]), line.split(": ", 1)[1], None)
        for line in ALL_LINES
    ]
    assert data["untold"] == []
    assert "accounts" not in done.stdout


# ---- T2: what is not found ----------------------------------------------------------------

QUIET = [
    pytest.param("-- DROP TABLE accounts;\n-- TRUNCATE accounts;\n", id="line-comment"),
    pytest.param("SELECT 1; -- DROP TABLE accounts;\n", id="trailing-line-comment"),
    pytest.param("/* a /* DROP TABLE accounts; */ TRUNCATE accounts; */\nSELECT 1;", id="nested"),
    pytest.param("/* DROP TABLE accounts;\nTRUNCATE accounts; */\n", id="block-comment"),
    pytest.param("INSERT INTO t VALUES ('it''s DROP TABLE accounts; ok');", id="string"),
    pytest.param("INSERT INTO t VALUES ('');\nSELECT 'DROP TABLE accounts';", id="strings"),
    pytest.param('SELECT "DROP TABLE" FROM t;', id="double-quoted-identifier"),
    pytest.param('SELECT "a ""DROP TABLE"" b" FROM t;', id="doubled-quote-in-identifier"),
    pytest.param("DO $$ BEGIN DROP TABLE accounts; END $$;", id="dollar-quote"),
    pytest.param(
        "CREATE FUNCTION f() RETURNS void AS $fn$\nBEGIN\nTRUNCATE accounts;\nEND\n$fn$"
        " LANGUAGE plpgsql;",
        id="tagged-dollar-quote",
    ),
    pytest.param(
        "DO $a$ x $b$ TRUNCATE accounts; $b$ y $a$;", id="dollar-quote-with-another-tag-inside"
    ),
    pytest.param(
        "ALTER TABLE accounts ADD COLUMN a int NOT NULL DEFAULT 0;", id="not-null-default"
    ),
    pytest.param(
        "ALTER TABLE accounts ADD COLUMN a int DEFAULT 0 NOT NULL;", id="default-before-not-null"
    ),
    pytest.param("ALTER TABLE accounts ADD COLUMN a int NULL;", id="add-nullable"),
    pytest.param("ALTER TABLE accounts ADD COLUMN a int;", id="add-plain"),
    pytest.param("SELECT 1;\nCREATE TABLE accounts (a int NOT NULL);", id="create-table"),
    pytest.param("ALTER TABLE accounts DROP CONSTRAINT c;", id="drop-constraint"),
    pytest.param("ALTER TABLE accounts DROP CONSTRAINT IF EXISTS c;", id="drop-constraint-if"),
    pytest.param("ALTER TABLE accounts ALTER COLUMN a DROP NOT NULL;", id="drop-not-null"),
    pytest.param("ALTER TABLE accounts ALTER COLUMN a DROP DEFAULT;", id="drop-default"),
    pytest.param("ALTER TABLE accounts ALTER COLUMN a SET DEFAULT 0;", id="set-default"),
    pytest.param("ALTER TABLE accounts RENAME CONSTRAINT a TO b;", id="rename-constraint"),
    pytest.param("ALTER TABLE accounts ADD CONSTRAINT c CHECK (a IS NOT NULL);", id="add-check"),
    pytest.param("ALTER TABLE accounts ADD COLUMN a int CHECK (a IS NOT NULL);", id="is-not-null"),
    pytest.param("DROP INDEX i;\nDROP VIEW v;\nDROP SCHEMA s;", id="other-drops"),
    pytest.param("SELECT $1, $2;\nSELECT 'TRUNCATE accounts';", id="positional-parameters"),
    pytest.param("", id="empty"),
    # Each keyword below would START a statement if its removal failed (the cases above mostly
    # leave a harmless lead before it), so each is red when its own rule is turned off.
    pytest.param("SELECT 1;\n-- x;DROP TABLE accounts;", id="start-line-comment"),
    pytest.param("SELECT 1; /* x;DROP TABLE accounts; */", id="start-block-comment"),
    pytest.param("SELECT 1; /* /* */ ;DROP TABLE accounts; */", id="start-nested-block-comment"),
    pytest.param("SELECT 'x;DROP TABLE accounts';", id="start-string"),
    pytest.param('SELECT 1 AS "x;TRUNCATE accounts";', id="start-identifier"),
    pytest.param("DO $$ BEGIN NULL; DROP TABLE accounts; END $$;", id="start-dollar-quote"),
    pytest.param("DO $fn$ BEGIN NULL; DROP TABLE accounts; END $fn$;", id="start-tagged-body"),
]


@pytest.mark.parametrize("text", QUIET)
def test_t2_not_found(text: str) -> None:
    """T2: a keyword in a comment, a string, an identifier or a dollar-quoted body is nothing."""
    assert found(text) == []


# What hides what: each of these holds a real statement after the thing that could swallow it.
@pytest.mark.parametrize(
    ("text", "line"),
    [
        pytest.param("SELECT '--'; DROP TABLE accounts;", 1, id="string-hides-a-comment-start"),
        pytest.param("SELECT '/*'; DROP TABLE accounts;", 1, id="string-hides-a-block-start"),
        pytest.param("-- it's\nDROP TABLE accounts;", 2, id="comment-hides-a-quote"),
        pytest.param("/* ' */ DROP TABLE accounts;", 1, id="block-hides-a-quote"),
        pytest.param("-- /*\nDROP TABLE accounts;", 2, id="comment-hides-a-block-start"),
        pytest.param("/* -- */ DROP TABLE accounts;", 1, id="block-hides-a-comment-start"),
        pytest.param('SELECT "a;b"; DROP TABLE accounts;', 1, id="identifier-hides-a-semicolon"),
        pytest.param("SELECT 'a;b'; DROP TABLE accounts;", 1, id="string-hides-a-semicolon"),
        pytest.param("SELECT $1; DROP TABLE accounts;", 1, id="parameter-is-not-a-tag"),
        pytest.param("SELECT a$b$c; DROP TABLE accounts;", 1, id="tag-after-a-name-is-no-tag"),
        pytest.param("SELECT $$ ; $$; DROP TABLE accounts;", 1, id="body-hides-a-semicolon"),
        pytest.param("/* a\nb */\nDROP TABLE accounts;", 3, id="lines-kept-across-a-comment"),
        pytest.param("SELECT 'a\nb';\nDROP TABLE accounts;", 3, id="lines-kept-across-a-string"),
        pytest.param("SELECT $$a\nb$$;\nDROP TABLE accounts;", 3, id="lines-kept-across-a-body"),
    ],
)
def test_t2_what_hides_what_does_not_hide_a_statement(text: str, line: int) -> None:
    """T2: strings and comments are read in one pass, so each hides the other's marks."""
    assert found(text) == [(line, "drops a table")]


def test_t2_a_statement_is_found_at_its_first_line_not_at_the_one_before_it() -> None:
    """A statement starts at its first word, after the comments and blank lines before it."""
    assert found("-- why\n\n/* x */\n  DROP TABLE accounts\n;") == [(4, "drops a table")]


def test_t2_a_leading_byte_order_mark_does_not_hide_the_first_statement() -> None:
    """A BOM is not text: the first statement of a file an editor wrote with one is read."""
    assert found("\ufeffDROP TABLE accounts;") == [(1, "drops a table")]
    assert found("\ufeff-- why\nTRUNCATE accounts;") == [(2, "truncates a table")]


def test_t2_a_file_with_no_final_semicolon_still_ends_a_statement() -> None:
    """The last statement of a file needs no `;`."""
    assert found("SELECT 1;\nTRUNCATE accounts") == [(2, "truncates a table")]


def test_t2_a_carriage_return_is_whitespace_and_lines_split_at_a_newline_only() -> None:
    """A CRLF file and a form feed in a line: a line number counts newlines only."""
    assert found("SELECT 1;\r\nDROP TABLE accounts;\r\n") == [(2, "drops a table")]
    assert found("SELECT 1;\x0c\x85\u2028\nDROP TABLE accounts;") == [(2, "drops a table")]


# ---- T3: an unterminated string or comment is `cannot tell` -------------------------------

UNTOLD = [
    pytest.param("SELECT 'abc;\nDROP TABLE accounts;\n", 1, "string", id="string"),
    pytest.param("SELECT 1;\nSELECT 'abc''\n;", 2, "string", id="doubled-quote-then-end"),
    pytest.param('SELECT 1;\n\nSELECT "abc;\n', 3, "identifier", id="identifier"),
    pytest.param("SELECT 1;\n/* abc\n/* b */\nDROP TABLE accounts;", 2, "comment", id="comment"),
    pytest.param(
        "SELECT 1;\nDO $x$ abc\nDROP TABLE accounts;", 2, "dollar-quoted string", id="tag"
    ),
    pytest.param("SELECT $$ abc", 1, "dollar-quoted string", id="bare-dollar-quote"),
    # The line counts on past a multi-line thing: the string that never closes is on line 3.
    pytest.param("/* a\nb */\nSELECT 'x;", 3, "string", id="line-after-a-multi-line-comment"),
    pytest.param("SELECT 'a\nb';\nSELECT 'x;", 3, "string", id="line-after-a-multi-line-string"),
    pytest.param('SELECT "a\nb";\nSELECT \'x;', 3, "string", id="line-after-a-multi-line-name"),
    pytest.param("SELECT $$a\nb$$;\nSELECT 'x;", 3, "string", id="line-after-a-multi-line-body"),
]


@pytest.mark.parametrize(("text", "line", "what"), UNTOLD)
def test_t3_an_unterminated_string_or_comment_names_its_line(
    text: str, line: int, what: str
) -> None:
    """T3: the file cannot be told; the line is where the string or comment opened."""
    with pytest.raises(scans().Unterminated) as caught:
        found(text)
    assert (caught.value.line, caught.value.what) == (line, what)


def test_t3_the_command_exits_3_with_the_file_and_line_and_no_sql(tmp_git_repo) -> None:
    """T3: exit 3, `<file>:<line>: cannot tell: unterminated <what>`; nothing of the file's text."""
    repo = git_repo_with(tmp_git_repo, "db/migrations/0001.sql", "SELECT 1;\nSELECT 'xyz;\n")
    done = cli(repo, "--staged", "--paths", GLOB)
    assert done.returncode == 3, done.stdout + done.stderr
    assert done.stdout.splitlines() == [
        "db/migrations/0001.sql:2: cannot tell: unterminated string"
    ]
    assert "xyz" not in done.stdout + done.stderr


def test_t3_a_found_statement_in_another_file_still_exits_1(tmp_git_repo) -> None:
    """Found outranks cannot tell, as in `licences`; both lines are printed."""
    repo = git_repo_with(tmp_git_repo, "db/migrations/0001.sql", "SELECT 'abc;\n")
    git_repo_with(repo, "db/migrations/0002.sql", "DROP TABLE accounts;\n")
    done = cli(repo, "--staged", "--paths", GLOB)
    assert done.returncode == 1, done.stdout + done.stderr
    assert done.stdout.splitlines() == [
        "db/migrations/0001.sql:1: cannot tell: unterminated string",
        "db/migrations/0002.sql:1: drops a table",
    ]


# ---- T4: the marker -------------------------------------------------------------------------

WHY = "the old column is unused since the last release"


def test_t4_a_marker_with_a_reason_excuses_the_files_statements(tmp_git_repo) -> None:
    """T4: each statement is reported `excused: <why>`; exit 0."""
    text = f"{MARKER} {WHY}\nDROP TABLE accounts;\nTRUNCATE accounts;\n"
    repo = git_repo_with(tmp_git_repo, "db/migrations/0001.sql", text)
    done = cli(repo, "--staged", "--paths", GLOB)
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout.splitlines() == [
        f"db/migrations/0001.sql:2: drops a table: excused: {WHY}",
        f"db/migrations/0001.sql:3: truncates a table: excused: {WHY}",
    ]
    data = json.loads(cli(repo, "--staged", "--paths", GLOB, "--json").stdout)
    assert [h["excused"] for h in data["hits"]] == [WHY, WHY]


def test_t4_the_marker_may_come_after_the_statements_and_covers_the_whole_file() -> None:
    """`anywhere in the file`: before or after, and the first one with a reason is the reason."""
    text = f"DROP TABLE accounts;\n  {MARKER}   {WHY}  \nTRUNCATE accounts;\n"
    findings, why = scans().file_findings(text, None)
    assert [line for line, _ in findings] == [1, 3]
    assert why == WHY


@pytest.mark.parametrize(
    "marker",
    [
        pytest.param(MARKER, id="no-reason"),
        pytest.param(MARKER + "   ", id="blank-reason"),
        pytest.param("-- hacf: expand-contractor because", id="longer-word"),
        pytest.param("-- hacf: expand contract because", id="wrong-words"),
        pytest.param("-- expand-contract because", id="no-hacf"),
        pytest.param(f"/* {MARKER} because */", id="block-comment"),
        pytest.param(f"SELECT '\n{MARKER} because\n';", id="inside-a-string"),
        pytest.param(f"SELECT $$\n{MARKER} because\n$$;", id="inside-a-body"),
        pytest.param(f"SELECT 1; {MARKER} because", id="after-a-statement-on-its-line"),
    ],
)
def test_t4_a_marker_with_no_reason_or_not_a_comment_line_excuses_nothing(marker: str) -> None:
    """T4: a marker with no reason, and a marker that is not a `--` comment line, do not count."""
    findings, why = scans().file_findings(f"{marker}\nDROP TABLE accounts;\n", None)
    assert why is None
    assert [label for _line, label in findings] == ["drops a table"]


def test_t4_a_file_without_a_marker_is_not_excused_by_another_files(tmp_git_repo) -> None:
    """The marker excuses its own file only."""
    repo = git_repo_with(tmp_git_repo, "db/migrations/0001.sql", f"{MARKER} {WHY}\nSELECT 1;\n")
    git_repo_with(repo, "db/migrations/0002.sql", "DROP TABLE accounts;\n")
    done = cli(repo, "--staged", "--paths", GLOB)
    assert done.returncode == 1 and done.stdout.splitlines() == [
        "db/migrations/0002.sql:1: drops a table"
    ]


# ---- T5: only added lines count ------------------------------------------------------------


def test_t5_a_statement_already_in_the_base_and_untouched_is_not_reported(tmp_git_repo) -> None:
    """T5 (staged): the base file holds the statement; the change adds a safe one only."""
    repo = tmp_git_repo
    repo.write("db/migrations/0001.sql", "DROP TABLE accounts;\n")
    repo.commit("the base's migration")
    repo.write("db/migrations/0001.sql", "DROP TABLE accounts;\nSELECT 1;\n")
    repo.git("add", "--", "db/migrations/0001.sql")
    done = cli(repo, "--staged", "--paths", GLOB)
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout == ""


def test_t5_range_counts_added_lines_of_the_range_only(tmp_git_repo) -> None:
    """T5 (range): the same, over `a..b`; and a statement added in the range is found."""
    repo = tmp_git_repo
    repo.write("db/migrations/0001.sql", "DROP TABLE accounts;\n")
    first = repo.commit("the base's migration")
    repo.write("db/migrations/0001.sql", "DROP TABLE accounts;\nSELECT 1;\n")
    second = repo.commit("a safe line")
    repo.write("db/migrations/0001.sql", "DROP TABLE accounts;\nSELECT 1;\nTRUNCATE accounts;\n")
    third = repo.commit("a truncate")
    quiet = cli(repo, "--range", f"{first}..{second}", "--paths", GLOB)
    assert (quiet.returncode, quiet.stdout) == (0, ""), quiet.stderr
    loud = cli(repo, "--range", f"{first}..{third}", "--paths", GLOB)
    assert loud.returncode == 1, loud.stdout + loud.stderr
    assert loud.stdout.splitlines() == ["db/migrations/0001.sql:3: truncates a table"]


def test_t5_a_statement_is_counted_when_any_of_its_lines_is_added() -> None:
    """One line of a statement that spans three, added: the statement counts, at its first line."""
    text = "ALTER TABLE accounts\n  DROP COLUMN\n  email;\n"
    assert found(text, {3}) == [(1, "drops a column")]
    assert found(text, {2}) == [(1, "drops a column")]
    assert found(text, {4}) == []
    assert found(text, set()) == []


def test_t5_a_comment_line_inside_a_statement_is_not_one_of_its_lines() -> None:
    """Only a line that holds part of the statement counts, not a comment between its lines."""
    text = "ALTER TABLE accounts\n-- why\n  DROP COLUMN email;\n"
    assert found(text, {2}) == []
    assert found(text, {3}) == [(1, "drops a column")]


def test_t5_a_whole_new_file_is_all_added(tmp_git_repo) -> None:
    """A new file's lines are all added, in staged and in range mode."""
    repo = tmp_git_repo
    base = repo.git("rev-parse", "HEAD").strip()
    repo.write("db/migrations/0001.sql", "SELECT 1;\nDROP TABLE accounts;\n")
    tip = repo.commit("a new file")
    done = cli(repo, "--range", f"{base}..{tip}", "--paths", GLOB)
    assert done.returncode == 1 and done.stdout.splitlines() == [
        "db/migrations/0001.sql:2: drops a table"
    ]


def test_t5_a_moved_file_with_no_edit_adds_no_line(tmp_git_repo) -> None:
    """The rename mode is explicit (`-M`): moving a file adds nothing; moving and editing does."""
    repo = tmp_git_repo
    repo.git("config", "diff.renames", "false")  # the repository's own setting must not matter
    body = "SELECT 1;\nSELECT 2;\nSELECT 3;\nSELECT 4;\nDROP TABLE accounts;\n"
    repo.write("db/migrations/0001.sql", body)
    first = repo.commit("the base's migration")
    repo.git("mv", "db/migrations/0001.sql", "db/migrations/0002.sql")
    moved = repo.commit("moved")
    repo.write("db/migrations/0002.sql", body + "TRUNCATE accounts;\n")
    edited = repo.commit("moved and edited")
    quiet = cli(repo, "--range", f"{first}..{moved}", "--paths", GLOB)
    assert (quiet.returncode, quiet.stdout) == (0, ""), quiet.stderr
    loud = cli(repo, "--range", f"{first}..{edited}", "--paths", GLOB)
    assert loud.stdout.splitlines() == ["db/migrations/0002.sql:6: truncates a table"]


def test_t5_the_file_is_read_at_the_head_and_a_staged_file_in_the_index(tmp_git_repo) -> None:
    """Staged mode reads the index, not the work tree: a later edit on disk changes nothing."""
    repo = git_repo_with(tmp_git_repo, "db/migrations/0001.sql", "DROP TABLE accounts;\n")
    repo.write("db/migrations/0001.sql", "SELECT 1;\n")  # not staged
    done = cli(repo, "--staged", "--paths", GLOB)
    assert done.returncode == 1 and done.stdout.splitlines() == [
        "db/migrations/0001.sql:1: drops a table"
    ]


# ---- MR 1: the paths, and nothing runs without them ------------------------------------------


def test_mr1_without_paths_nothing_runs(tmp_git_repo) -> None:
    """No `--paths`: exit 0, `no migration paths set`, no matter what the change holds."""
    repo = git_repo_with(tmp_git_repo, "db/migrations/0001.sql", "DROP TABLE accounts;\n")
    done = cli(repo, "--staged")
    assert done.returncode == 0, done.stdout + done.stderr
    assert done.stdout == "" and "no migration paths set" in done.stderr
    as_json = json.loads(cli(repo, "--staged", "--json").stdout)
    assert as_json["hits"] == [] and as_json["paths"] == []


def test_mr1_only_the_files_the_globs_name_are_read(tmp_git_repo) -> None:
    """A file outside the globs is not read; `*` crosses `/`, as in `protected_paths`."""
    repo = git_repo_with(tmp_git_repo, "other/0001.sql", "DROP TABLE accounts;\n")
    git_repo_with(repo, "db/migrations/sub/0002.sql", "TRUNCATE accounts;\n")
    git_repo_with(repo, "db/migrations/0003.txt", "TRUNCATE accounts;\n")
    done = cli(repo, "--staged", "--paths", GLOB)
    assert done.stdout.splitlines() == ["db/migrations/sub/0002.sql:1: truncates a table"]
    both = cli(repo, "--staged", "--paths", GLOB, "other/*.sql")
    assert both.stdout.splitlines() == [
        "db/migrations/sub/0002.sql:1: truncates a table",
        "other/0001.sql:1: drops a table",
    ]


def test_mr1_the_glob_rule_is_the_one_check_uses_for_protected_paths() -> None:
    """One source: `hyper_scans.path_matches` agrees with `hyper_engine._matches`."""
    import hyper_engine

    cases = [
        ("db/migrations/0001.sql", [GLOB]),
        ("db/migrations/a/b/0001.sql", [GLOB]),
        ("db/migrations/0001.SQL", [GLOB]),
        ("db/migrations", [GLOB]),
        ("x/db/migrations/0001.sql", [GLOB]),
        ("a.sql", ["*.sql", "b"]),
        ("a.sql", []),
        ("a[1].sql", ["a[1].sql"]),
        ("a1.sql", ["a[1].sql"]),
        ("a.sql", ["?.sql"]),
    ]
    for path, globs in cases:
        assert scans().path_matches(path, globs) == hyper_engine._matches(path, globs), (
            path,
            globs,
        )


def test_mr1_a_bad_range_or_both_modes_is_a_usage_error(tmp_git_repo) -> None:
    """Exit 2 for `--range` not `a..b`, a leading dash, and for no mode or two."""
    repo = tmp_git_repo
    for args in (
        ["--range", "nope", "--paths", GLOB],
        ["--range", "-a..b", "--paths", GLOB],
        ["--paths", GLOB],
        ["--staged", "--range", "a..b", "--paths", GLOB],
    ):
        assert cli(repo, *args).returncode == 2, args


def test_mr1_a_range_git_cannot_read_is_cannot_tell(tmp_git_repo) -> None:
    """Two names that are no commit: git says no, and the answer is exit 3, not a clean pass."""
    done = cli(tmp_git_repo, "--range", "nothing..nowhere", "--paths", GLOB)
    assert done.returncode == 3, done.stdout + done.stderr
    assert "cannot tell" in done.stderr


# ---- T6: `hyper_pr.py check` -----------------------------------------------------------------

ON = f'scans:\n  migrations:\n    paths:\n      - "{GLOB}"\n'
DROP_COLUMN = "ALTER TABLE accounts DROP COLUMN email;\n"
STOP = "destructive migration: db/migrations/0002_drop.sql:1: drops a column"


def migrations_of(out: str) -> list[str]:
    """The reason lines this check writes about migrations: its stops and its `cannot tell` asks."""
    return [r for r in reasons(out) if r.startswith(("destructive migration:", "migrations:"))]


def migration_branch(world, text: str = DROP_COLUMN, rel: str = "db/migrations/0002_drop.sql"):  # noqa: F811
    """`good` plus one commit that adds a migration file."""
    name = good(world)

    def edit() -> None:
        commit_file(world, rel, text, "a migration")

    return then(world, name, edit)


def test_t6_paths_at_the_base_and_a_drop_column_on_the_branch_is_a_stop(world) -> None:  # noqa: F811
    """T6: one `stop` with the file, the line and the label, and no SQL."""
    checked(world)
    world.host_commit(".agents/local/hacf.yml", ON, "the base names its migrations")
    out = run_check(world, migration_branch(world))
    assert migrations_of(out) == [STOP], out
    assert says(out, STOP, "stop")
    assert "verdict: stop" in out
    assert "accounts" not in out and "email" not in out


def test_t6_set_only_on_the_branch_does_not_count(world) -> None:  # noqa: F811
    """A branch cannot turn the check on: the base's file is the one read."""
    checked(world)
    name = good(world)

    def edit() -> None:
        commit_file(world, ".agents/local/hacf.yml", ON, "turn it on here")
        commit_file(world, "db/migrations/0002_drop.sql", DROP_COLUMN, "a migration")

    then(world, name, edit)
    out = run_check(world, name)
    assert migrations_of(out) == [], out


def test_t6_a_branch_cannot_turn_it_off(world) -> None:  # noqa: F811
    """The base names the paths; the branch's own `paths: []` changes nothing."""
    checked(world)
    world.host_commit(".agents/local/hacf.yml", ON, "the base names its migrations")
    name = good(world)

    def edit() -> None:
        commit_file(world, ".agents/local/hacf.yml", "scans:\n  migrations:\n    paths: []\n")
        commit_file(world, "db/migrations/0002_drop.sql", DROP_COLUMN, "a migration")

    then(world, name, edit)
    out = run_check(world, name)
    assert migrations_of(out) == [STOP], out


@pytest.mark.parametrize(
    ("value", "named"),
    [
        pytest.param('paths: "db/migrations/*.sql"', "scans.migrations.paths", id="a-string"),
        pytest.param("paths: yes", "scans.migrations.paths", id="a-bare-yes"),
        pytest.param("paths: 3", "scans.migrations.paths", id="a-number"),
        pytest.param("paths: {a: b}", "scans.migrations.paths", id="a-mapping"),
        pytest.param('paths: ["db/*.sql", 7]', "scans.migrations.paths", id="a-number-in-a-list"),
        pytest.param("paths: [~]", "scans.migrations.paths", id="a-null-in-a-list"),
        pytest.param("paths:", "scans.migrations.paths", id="a-null"),
        pytest.param('path: ["db/*.sql"]', "scans.migrations.path", id="an-unknown-key"),
    ],
)
def test_t6_odd_paths_are_one_ask_naming_the_key(world, value: str, named: str) -> None:  # noqa: F811
    """T6 (F13): one `ask` that names the key; never on, never off, never exit 2."""
    checked(world)
    world.host_commit(
        ".agents/local/hacf.yml", f"scans:\n  migrations:\n    {value}\n", "an odd value"
    )
    name = migration_branch(world)
    done = check(world, name)
    assert done.returncode == 0, shown(done)
    asks = [line for line in reasons(done.stdout, "ask") if "scans.migrations" in line]
    assert len(asks) == 1 and named in asks[0], done.stdout
    assert migrations_of(done.stdout) == []
    assert ADVICE in done.stdout


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("scans:\n  migrations: yes\n", id="a-bare-yes"),
        pytest.param("scans:\n  migrations: [a]\n", id="a-list"),
        pytest.param("scans:\n  migrations: on\n", id="a-bare-on"),
    ],
)
def test_t6_a_migrations_value_that_is_not_a_mapping_is_one_ask(world, text: str) -> None:  # noqa: F811
    """`scans.migrations` itself must be a mapping."""
    checked(world)
    world.host_commit(".agents/local/hacf.yml", text, "an odd value")
    done = check(world, migration_branch(world))
    asks = [line for line in reasons(done.stdout, "ask") if "scans.migrations" in line]
    assert done.returncode == 0 and len(asks) == 1, done.stdout


@pytest.mark.parametrize(
    "text",
    [
        pytest.param(None, id="no-file"),
        pytest.param("scans:\n", id="empty-scans"),
        pytest.param("scans: {}\n", id="scans-braces"),
        pytest.param("scans:\n  secrets: core\n", id="no-key"),
        pytest.param("scans:\n  migrations:\n", id="empty-migrations"),
        pytest.param("scans:\n  migrations: {}\n", id="migrations-braces"),
        pytest.param("scans:\n  migrations:\n    paths: []\n", id="no-paths"),
    ],
)
def test_t6_off_a_missing_key_an_empty_value_and_no_paths_give_no_rows(world, text) -> None:  # noqa: F811
    """No `scans:` key, `scans: {}`, `migrations:` empty and `paths: []` all run nothing."""
    checked(world)
    if text:
        world.host_commit(".agents/local/hacf.yml", text, "the base's setting")
    out = run_check(world, migration_branch(world))
    assert migrations_of(out) == [], out
    assert not says(out, "scans."), out


def test_t6_an_excused_file_and_a_cannot_tell_file(world) -> None:  # noqa: F811
    """The marker gives no row; a file that cannot be told is one `ask`, with its line."""
    checked(world)
    world.host_commit(".agents/local/hacf.yml", ON, "the base names its migrations")
    name = good(world)

    def edit() -> None:
        commit_file(world, "db/migrations/0002_drop.sql", f"{MARKER} {WHY}\n{DROP_COLUMN}")
        commit_file(world, "db/migrations/0003_open.sql", "SELECT 1;\nSELECT 'xyz;\n")
        commit_file(world, "db/other/0004.sql", DROP_COLUMN, "outside the paths")

    then(world, name, edit)
    out = run_check(world, name)
    assert migrations_of(out) == [
        "migrations: cannot tell: db/migrations/0003_open.sql:2: unterminated string"
    ], out
    assert says(out, "cannot tell: db/migrations/0003_open.sql:2", "ask")
    assert "xyz" not in out


def test_t6_a_statement_the_base_already_had_is_not_a_row(world) -> None:  # noqa: F811
    """Only added lines count: the base's own destructive statement is not reported."""
    checked(world)
    world.host_commit("db/migrations/0001.sql", DROP_COLUMN, "the base's migration")
    world.host_commit(".agents/local/hacf.yml", ON, "the base names its migrations")
    name = good(world)

    def edit() -> None:
        commit_file(world, "db/migrations/0001.sql", DROP_COLUMN + "SELECT 1;\n", "a safe line")

    then(world, name, edit)
    assert migrations_of(run_check(world, name)) == []


# ---- T7 (US1): golden outputs recorded at v0618 slice 06's Start commit, no `scans:` key -----

GOLDEN: dict[str, str] = {
    "recommend": (
        "verdict: recommend\n  checks: passed here, <time>\nadvice only: the person decides\n"
    ),
    "migration": (
        "verdict: ask\n"
        "  ask: commit <sha> has no HACF-Slice trailer: a migration\n"
        "  ask: changed, and no node covers: db/migrations/0002_drop.sql\n"
        "  ask: no passing run of the project's checks is recorded for this content; "
        "run check --refresh\n"
        "advice only: the person decides\n"
    ),
}


def shaped(text: str, world) -> str:  # noqa: F811
    """The report with shas, times and the temp folder made constant."""
    text = text.replace(str(world.top), "<top>").replace(str(world.tmp), "<tmp>")
    text = re.sub(r"\b[0-9a-f]{7,40}\b", "<sha>", text)
    return re.sub(r"\d{4}-\d\d-\d\dT[\d:.+Z-]+", "<time>", text)


def golden_cases(world) -> dict[str, str]:  # noqa: F811
    """`check` on two branches of the existing fixture, with no `scans:` key in any base."""
    checked(world)
    names = {"recommend": good(world)}
    world.git("checkout", "-q", "-b", "feature/migrate", "main")
    commit_file(world, "db/migrations/0002_drop.sql", "DROP TABLE accounts;\n", "a migration")
    world.git("checkout", "-q", "main")
    names["migration"] = "feature/migrate"
    out = {}
    for label, name in names.items():
        done = check(world, name)
        assert done.returncode == 0, shown(done)
        out[label] = shaped(done.stdout, world)
    return out


def test_t7_check_with_no_scans_key_gives_what_it_gave_at_the_start(world) -> None:  # noqa: F811
    """T7 (US1): a destructive migration on a branch whose base names no paths adds no row."""
    got = golden_cases(world)
    assert got == GOLDEN
    assert migrations_of(got["migration"]) == []


# ---- the docs and the changelog (MR 7, MR 8) -------------------------------------------------


def test_the_docs_say_the_key_the_rules_the_marker_and_what_is_not_found() -> None:
    """The pull-request page names the key, each rule, the marker and the limit."""
    docs = (REPO_ROOT / "docs" / "PULL_REQUESTS.md").read_text(encoding="utf-8")
    assert "scans.migrations.paths" in docs
    for rule in (
        "`DROP TABLE`",
        "`ALTER TABLE … DROP [COLUMN]`",
        "`TRUNCATE`",
        "`ALTER TABLE … RENAME`",
        "`ALTER TABLE … ALTER [COLUMN] … [SET DATA] TYPE`",
        "`ALTER TABLE … ALTER [COLUMN] … SET NOT NULL`",
        "`ALTER TABLE … ADD [COLUMN] … NOT NULL`",
    ):
        assert rule in docs, rule
    assert "-- hacf: expand-contract <why>" in docs
    assert "statement forms not listed are not found" in docs


def test_the_changelog_has_the_line_of_mr_8_under_unreleased_added() -> None:
    """MR 8, word for word."""
    log = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    unreleased = log.split("## [0.6.18]", 1)[1].split("\n## [", 1)[0]
    added = unreleased.split("### Added", 1)[1].split("\n### ", 1)[0]
    line = (
        "- `hyper_scans.py migrations`: destructive SQL (drop, rename, type change, truncate, "
        "a new "
        "NOT NULL without a default) in the paths a project names, unless the file carries an "
        "expand-and-contract marker. A project turns it on for `hyper_pr.py check` with "
        "`scans.migrations.paths`."
    )
    assert line in added.splitlines()
