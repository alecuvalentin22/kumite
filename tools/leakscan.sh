#!/bin/sh
# leakscan: look for leaked private material in the tracked files of a git repository.
# Usage: tools/leakscan.sh [--root DIR] [--denylist FILE | --generic-only]
# Output: one line per hit, "<path>:<line>: <category>" (line 0 for a file name),
# then "leakscan: N hits". Matched text and denylist terms are never printed.
# Exit: 0 no hits, 1 hits, 2 usage error.

root=.
denylist=
generic=0

usage() {
    echo "usage: leakscan.sh [--root DIR] [--denylist FILE | --generic-only]" >&2
    exit 2
}

while [ $# -gt 0 ]; do
    case "$1" in
        --root) [ $# -ge 2 ] || usage; root=$2; shift 2 ;;
        --denylist) [ $# -ge 2 ] || usage; denylist=$2; shift 2 ;;
        --generic-only) generic=1; shift ;;
        *) usage ;;
    esac
done

if [ -z "$denylist" ] && [ "$generic" -eq 0 ]; then
    echo "leakscan: give --denylist FILE or --generic-only" >&2
    exit 2
fi
if [ -n "$denylist" ] && [ "$generic" -eq 1 ]; then
    usage
fi
if [ -n "$denylist" ] && { [ ! -f "$denylist" ] || [ ! -r "$denylist" ]; }; then
    echo "leakscan: denylist file not readable" >&2
    exit 2
fi

tmp=$(mktemp -d "${TMPDIR:-/tmp}/leakscan.XXXXXX") || exit 2
trap 'rm -rf "$tmp"' EXIT HUP INT TERM

# The list must be the one of --root. A git hook, for one, sets these variables, and git would then list the files of
# another repository or index. GIT_CONFIG* stays: it can hold the safe.directory that git needs to read --root at all.
unset GIT_DIR GIT_COMMON_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES \
    GIT_NAMESPACE

# Names come from "ls-files -z": NUL becomes the line separator and a newline inside a
# name becomes \001 (mapped back by unmap before a name is used).
if ! git -C "$root" ls-files -z > "$tmp/files0" 2>/dev/null; then
    echo "leakscan: not a git repository" >&2
    exit 2
fi
tr '\000\n' '\n\001' < "$tmp/files0" > "$tmp/files"

# unmap STRING: set $r to STRING with \001 mapped back to a newline.
unmap() {
    r=$(printf '%s\n' "$1" | tr '\001' '\n'; echo x)
    r=${r%x}
    r=${r%?}
}

: > "$tmp/hits"

# Prepared denylist: comments and blank lines removed, one term per line.
if [ -n "$denylist" ]; then
    if ! cat "$denylist" > "$tmp/deny.raw" 2>/dev/null; then
        echo "leakscan: denylist file not readable" >&2
        exit 2
    fi
    tr -d '\r' < "$tmp/deny.raw" | tr '\t' ' ' | sed -e 's/#.*//' -e 's/^ *//' -e 's/ *$//' |
        grep -v '^$' > "$tmp/terms"
    [ -s "$tmp/terms" ] || : > "$tmp/terms"
fi

# Generic content patterns: "category<TAB>flags<TAB>pattern". Written with character
# classes so that this file does not match itself. The rules ipv4 and number-12 are
# done per match by scan_numbers below, because a few exact values are allowed.
cat > "$tmp/patterns" <<'PATS'
home-path	-E	/Use[r]s/[^/[:space:]]+
home-path	-E	/hom[e]/[^/[:space:]]+
email	-E	[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}
token	-E	(^|[^A-Za-z0-9])s[k]-[A-Za-z0-9_-]{8,}
token	-E	gh[p]_[A-Za-z0-9]{8,}
token	-E	AKI[A][0-9A-Z]{8,}
token	-E	xo[x][a-z]?-[A-Za-z0-9-]{8,}
token	-E	-----BEGI[N] ([A-Z]+ )*PRIVATE KE[Y]
slice-id	-Ei	a[3][-_]f[0-9]+
PATS

# File names.
while IFS= read -r f; do
    [ -n "$f" ] || continue
    unmap "$f"
    rf=$r
    hit() { printf '%s:0: %s\n' "$f" "$1" >> "$tmp/hits"; }
    printf '%s\n' "$rf" | grep -Eiq 'a[3][-_]f[0-9]+' && hit slice-id
    printf '%s\n' "$rf" | grep -Eq '(^|/)__pyca[c]he__(/|$)' && hit pycache
    printf '%s\n' "$rf" | grep -Eq '\.py[c]$' && hit pyc
    printf '%s\n' "$rf" | grep -Eq '(^|/)\.DS_Stor[e]$' && hit ds-store
    printf '%s\n' "$rf" | grep -Eq '/Use[r]s/|/hom[e]/' && hit home-path
    if [ -n "$denylist" ] && [ -s "$tmp/terms" ]; then
        printf '%s\n' "$rf" | grep -Fiq -f "$tmp/terms" && hit denylist
    fi
done < "$tmp/files"

# scan_numbers FILE: print "N: ipv4" or "N: number-12" for each line N of a text file that holds
# a whole run of digits and dots that is exactly 4 groups of 1 to 3 digits (an address), or a
# whole run of exactly 12 digits, as the old rules did. The decision is per match, never per
# line. These whole matches are allowed: 127.0.0.1 and 0.0.0.0 (loopback and any-address
# literals) and 999999999999 (the overflow marker of the short cost line). Any other value on
# the same line is still a hit.
tab=$(printf '\t')
scan_numbers() {
    grep -Iq . "$1" 2>/dev/null || return 0
    LC_ALL=C awk '{
        s = $0
        while (match(s, /[0-9.]+/)) { print NR "\td\t" substr(s, RSTART, RLENGTH); s = substr(s, RSTART + RLENGTH) }
        s = $0
        while (match(s, /[0-9]+/)) { print NR "\tn\t" substr(s, RSTART, RLENGTH); s = substr(s, RSTART + RLENGTH) }
    }' < "$1" > "$tmp/runs"
    {
        grep -E "^[0-9]+${tab}d${tab}([0-9]{1,3}\.){3}[0-9]{1,3}\$" "$tmp/runs" |
            grep -Ev "${tab}(127\.0\.0\.1|0\.0\.0\.0)\$" | cut -f1 | sed 's/$/: ipv4/'
        grep -E "^[0-9]+${tab}n${tab}[0-9]{12}\$" "$tmp/runs" |
            grep -Ev "${tab}999999999999\$" | cut -f1 | sed 's/$/: number-12/'
    }
}

# Contents.
while IFS= read -r f; do
    [ -n "$f" ] || continue
    unmap "$root/$f"
    p=$r
    [ -f "$p" ] || continue
    while IFS='	' read -r cat flags pat; do
        grep -In $flags -e "$pat" "$p" 2>/dev/null | cut -d: -f1 | while IFS= read -r n; do
            printf '%s:%s: %s\n' "$f" "$n" "$cat" >> "$tmp/hits"
        done
    done < "$tmp/patterns"
    scan_numbers "$p" | while IFS= read -r hit_line; do
        printf '%s:%s\n' "$f" "$hit_line" >> "$tmp/hits"
    done
    if [ -n "$denylist" ] && [ -s "$tmp/terms" ]; then
        grep -InFi -f "$tmp/terms" "$p" 2>/dev/null | cut -d: -f1 | while IFS= read -r n; do
            printf '%s:%s: denylist\n' "$f" "$n" >> "$tmp/hits"
        done
    fi
done < "$tmp/files"

sort -u "$tmp/hits" > "$tmp/out"
count=$(wc -l < "$tmp/out" | tr -d ' ')
cat "$tmp/out"
echo "leakscan: $count hits"
[ "$count" -eq 0 ]
