# shellcheck shell=bash
# Test-environment helpers for dev/scripts/check.sh, which sources this file.
#
# Sourcing it has no side effects: it defines three constants and fourteen functions, and the
# functions only print or return non-zero. They never create a directory, export a variable or
# change the working directory; check.sh does that with what they print.

# Memory kept free for everything else on the host (the other seat, the desktop, another project's runs).
HACF_TEST_HEADROOM_MB=4096
# Peak resident memory one xdist worker is budgeted (slice 3 sets the measured value).
HACF_TEST_PER_WORKER_MB=256
# The xdist distribution mode (slice 3 sets the measured mode; `loadgroup` once any test uses
# xdist_group).
HACF_TEST_DIST=loadgroup

# hacf_worker_budget <nproc> <memavail_mb>
# Print max(1, min(nproc / 2, (memavail_mb - HEADROOM) / (2 * PER_WORKER))), integer division,
# a negative term counted as 0. The memory term is sized for two suites at once (the builder and
# the auditor). An empty memavail_mb (no /proc/meminfo) drops the memory term.
hacf_worker_budget() {
    local nproc=${1:-1} mem=${2-} n m
    n=$((nproc / 2))
    if [[ -n $mem ]]; then
        m=$(((mem - HACF_TEST_HEADROOM_MB) / (2 * HACF_TEST_PER_WORKER_MB)))
        if [[ $m -lt 0 ]]; then
            m=0
        fi
        if [[ $m -lt $n ]]; then
            n=$m
        fi
    fi
    if [[ $n -lt 1 ]]; then
        n=1
    fi
    printf '%s\n' "$n"
}

# hacf_test_workers <nproc> <memavail_mb>
# Print the -n value check.sh passes to both pytest legs. HACF_TEST_WORKERS unset or empty: the
# budget. `auto`: auto. A positive integer without leading zeros: itself. `0`: nothing (serial:
# no -n and no --dist). Anything else: a message on stderr and status 2.
hacf_test_workers() {
    local value=${HACF_TEST_WORKERS-}
    if [[ -z $value ]]; then
        hacf_worker_budget "${1-}" "${2-}"
    elif [[ $value == auto || $value =~ ^[1-9][0-9]*$ ]]; then
        printf '%s\n' "$value"
    elif [[ $value == 0 ]]; then
        return 0
    else
        printf '❌  check.sh: HACF_TEST_WORKERS=%s is not valid; use a positive integer, auto, 0 (serial) or leave it unset (the memory-headroom budget).\n' "$value" >&2
        return 2
    fi
}

# _hacf_fs_type <path>: the filesystem type of the nearest existing ancestor of <path>.
_hacf_fs_type() {
    local p=$1
    while [[ ! -e $p && $p != / ]]; do
        p=$(dirname -- "$p")
    done
    # GNU stat only. BSD stat has no -c: it fails, and may print first, so only a success counts.
    local type
    if type=$(stat -f -c %T -- "$p" 2>/dev/null); then
        printf '%s\n' "$type"
    fi
}

# _hacf_realpath_m <path>
# Print <path> resolved, whether or not it exists: GNU `realpath -m`, else (macOS) Python's
# non-strict os.path.realpath. Status non-zero when neither works.
_hacf_realpath_m() {
    local out
    if out=$(realpath -m -- "$1" 2>/dev/null); then
        printf '%s\n' "$out"
        return 0
    fi
    python3 -c 'import os,sys; print(os.path.realpath(sys.argv[1]))' "$1"
}

# hacf_run_dirs <logroot>
# Print, NUL-separated and sorted, the names of check.sh's run dirs in <logroot>: real directories
# (never a symlink) named <UTC %Y%m%dT%H%M%SZ>-<pid>. `find -print0`, which BSD find has too.
hacf_run_dirs() {
    local path name
    while IFS= read -r -d '' path; do
        name=${path##*/}
        if [[ $name =~ ^[0-9]{8}T[0-9]{6}Z-[0-9]+$ && -d $path && ! -L $path ]]; then
            printf '%s\0' "$name"
        fi
    done < <(find "$1" -mindepth 1 -maxdepth 1 -type d -print0) | sort -z
}

# hacf_pick_tmpdir <root>
# Print "<dir>\t<reason>": HACF_TEST_TMPDIR if set; else an inherited TMPDIR that is neither /tmp
# itself nor on a tmpfs; else ${XDG_CACHE_HOME:-$HOME/.cache}/hacf-tmp/check. The path is resolved
# with _hacf_realpath_m (`realpath -m`, else Python). A dir equal to or under <root> is refused on stderr with status 1.
hacf_pick_tmpdir() {
    local root dir reason inherited=${TMPDIR-}
    root=$(_hacf_realpath_m "$1") || return 1
    if [[ -n ${HACF_TEST_TMPDIR-} ]]; then
        dir=$HACF_TEST_TMPDIR
        reason=HACF_TEST_TMPDIR
    else
        dir="${XDG_CACHE_HOME:-$HOME/.cache}/hacf-tmp/check"
        reason=default
        if [[ -n $inherited ]]; then
            if [[ $(_hacf_realpath_m "$inherited") == /tmp ]]; then
                reason="default; inherited TMPDIR $inherited is /tmp"
            elif [[ $(_hacf_fs_type "$inherited") == tmpfs ]]; then
                reason="default; inherited TMPDIR $inherited is on tmpfs"
            else
                dir=$inherited
                reason="inherited TMPDIR"
            fi
        fi
    fi
    dir=$(_hacf_realpath_m "$dir") || return 1
    if [[ $dir == "$root" || $dir == "$root"/* ]]; then
        printf 'test temp %s is inside the work tree %s; refusing\n' "$dir" "$root" >&2
        return 1
    fi
    printf '%s\t%s\n' "$dir" "$reason"
}

# hacf_ruff_mode (run in the repository's work tree)
# Print `all` when there is no local `main` (a fresh clone of another branch) or when HEAD is the
# merge-base of HEAD and main (HEAD on main); otherwise print that merge-base. A `main` that shares
# no merge-base with HEAD: git's message on stderr and status 1.
hacf_ruff_mode() {
    local base head
    if ! git rev-parse -q --verify refs/heads/main >/dev/null; then
        printf 'all\n'
        return 0
    fi
    base=$(git merge-base HEAD main) || return 1
    head=$(git rev-parse HEAD) || return 1
    if [[ $base == "$head" ]]; then
        printf 'all\n'
    else
        printf '%s\n' "$base"
    fi
}

# hacf_ruff_files (run in the repository's work tree)
# Print, NUL-separated and sorted, the Python files check.sh's ruff leg lints: in the `all` mode of
# hacf_ruff_mode every tracked *.py, otherwise the paths changed since the merge-base
# (--diff-filter=d); untracked *.py in both modes. Paths missing from the work tree are skipped.
# Status 1 when hacf_ruff_mode fails.
hacf_ruff_files() {
    local mode path
    mode=$(hacf_ruff_mode) || return 1
    while IFS= read -r -d '' path; do
        if [[ $path == *.py && -f $path ]]; then
            printf '%s\0' "$path"
        fi
    done < <({
        if [[ $mode == all ]]; then
            git ls-files -z -- '*.py'
        else
            git diff --name-only -z --diff-filter=d "$mode" --
        fi
        git ls-files --others --exclude-standard -z
    } | sort -zu)
}

# hacf_cpu_count
# Print the CPU count: `nproc`, else `getconf _NPROCESSORS_ONLN`, else `sysctl -n hw.ncpu` (macOS).
# Status 1 and nothing printed when none of them gives a positive integer.
hacf_cpu_count() {
    local n
    for n in "$(nproc 2>/dev/null || true)" "$(getconf _NPROCESSORS_ONLN 2>/dev/null || true)" \
        "$(sysctl -n hw.ncpu 2>/dev/null || true)"; do
        if [[ $n =~ ^[1-9][0-9]*$ ]]; then
            printf '%s\n' "$n"
            return 0
        fi
    done
    return 1
}

# hacf_vm_stat_available_mb
# Print the memory macOS can give a job, in MB: (free + inactive + purgeable) pages x the page
# size, from `vm_stat`. The command is ${HACF_VM_STAT_CMD:-vm_stat} (a test feeds it fixed text).
# Nothing is printed when the text has no page size or no page count.
hacf_vm_stat_available_mb() {
    local text
    # shellcheck disable=SC2086  # HACF_VM_STAT_CMD is a command with arguments
    text=$(${HACF_VM_STAT_CMD:-vm_stat} 2>/dev/null || true)
    awk '
        /page size of/ { for (i = 1; i <= NF; i++) if ($i == "of") size = $(i + 1) + 0 }
        /^Pages free:/ { free = $3 + 0; seen = 1 }
        /^Pages inactive:/ { inactive = $3 + 0; seen = 1 }
        /^Pages purgeable:/ { purgeable = $3 + 0; seen = 1 }
        END { if (size > 0 && seen) print int((free + inactive + purgeable) * size / 1048576) }
    ' <<<"$text"
}

# hacf_mem_available_mb
# Print the available memory in MB: MemAvailable of ${HACF_CHECK_MEMINFO:-/proc/meminfo} (the
# variable is a test seam), else hacf_vm_stat_available_mb. Nothing is printed when neither reads.
hacf_mem_available_mb() {
    local mb
    mb=$(awk '/^MemAvailable:/ { print int($2 / 1024) }' "${HACF_CHECK_MEMINFO:-/proc/meminfo}" 2>/dev/null || true)
    if [[ -z $mb ]]; then
        mb=$(hacf_vm_stat_available_mb)
    fi
    if [[ -n $mb ]]; then
        printf '%s\n' "$mb"
    fi
}

# hacf_mem_after_reserve <memavail_mb>
# Print <memavail_mb> less HACF_MEM_RESERVE_MB (unset or empty: 0), never below 0; an empty
# <memavail_mb> stays empty. HACF_MEM_RESERVE_MB must be 0 or a positive integer without leading
# zeros: anything else is a message on stderr and status 2.
hacf_mem_after_reserve() {
    local mem=${1-} reserve=${HACF_MEM_RESERVE_MB-}
    if [[ -n $reserve && $reserve != 0 && ! $reserve =~ ^[1-9][0-9]*$ ]]; then
        printf '❌  check.sh: HACF_MEM_RESERVE_MB=%s is not valid; use 0 or a positive integer (MB kept free for other work).\n' "$reserve" >&2
        return 2
    fi
    if [[ -z $mem ]]; then
        return 0
    fi
    reserve=${reserve:-0}
    if [[ $((mem - reserve)) -lt 0 ]]; then
        printf '0\n'
    else
        printf '%s\n' "$((mem - reserve))"
    fi
}

# hacf_macos_mark <pyproject.toml> <job>
# The T4 mark: print max_linux_only_skips of `[tool.hacf.runners.macos_verdict]` and return 0 when
# one of its `jobs` regular expressions matches <job> and the table has an integer count and a
# non-empty `evidence`. Status 1, nothing printed, for anything else: no file, no table, a value
# out of shape, a pattern that does not compile (the client reads the mark the same way).
hacf_macos_mark() {
    python3 - "$1" "$2" <<'PY' 2>/dev/null
import re
import sys

path, job = sys.argv[1:3]
try:
    text = open(path, encoding="utf-8").read()
    try:
        import tomllib
    except ImportError:  # Python 3.10: one-line values only, as the shipped table is written
        tomllib = None
    if tomllib is not None:
        table = tomllib.loads(text)
        for part in "tool.hacf.runners.macos_verdict".split("."):
            table = table[part]
    else:
        head = re.search(r"(?m)^[ \t]*\[[ \t]*tool\.hacf\.runners\.macos_verdict[ \t]*\][ \t]*(?:#.*)?$", text)
        body = re.split(r"(?m)^[ \t]*\[", text[head.end():], maxsplit=1)[0]
        quoted = r"""'[^']*'|"(?:[^"\\]|\\.)*\""""
        table = {}
        jobs = re.search(r"(?m)^[ \t]*jobs[ \t]*=[ \t]*\[(.*?)\]", body, re.S)
        table["jobs"] = [m[1:-1] for m in re.findall(quoted, jobs[1])]
        count = re.search(r"(?m)^[ \t]*max_linux_only_skips[ \t]*=[ \t]*([0-9]+)[ \t]*(?:#.*)?$", body)
        table["max_linux_only_skips"] = int(count[1])
        proof = re.search(r"(?m)^[ \t]*evidence[ \t]*=[ \t]*(" + quoted + ")", body)
        table["evidence"] = proof[1][1:-1]
    jobs, skips, evidence = table["jobs"], table["max_linux_only_skips"], table["evidence"]
    ok = (
        isinstance(jobs, list)
        and all(isinstance(p, str) for p in jobs)
        and type(skips) is int
        and skips >= 0
        and isinstance(evidence, str)
        and evidence.strip() != ""
        and any(re.search(p, job) for p in jobs)
    )
except Exception:
    ok = False
if not ok:
    sys.exit(1)
print(skips)
PY
}

# hacf_linux_only_skips <junit.xml>...
# Print the highest, over the files, of the skipped tests whose reason names `linux_only`.
# Unreadable or missing files count 0.
hacf_linux_only_skips() {
    python3 - "$@" <<'PY' 2>/dev/null || printf '0\n'
import sys
import xml.etree.ElementTree as ET

most = 0
for path in sys.argv[1:]:
    try:
        root = ET.parse(path).getroot()
    except (OSError, ET.ParseError):
        continue
    count = 0
    for skipped in root.iter("skipped"):
        if "linux_only" in (skipped.get("message") or "") + (skipped.text or ""):
            count += 1
    most = max(most, count)
print(most)
PY
}
