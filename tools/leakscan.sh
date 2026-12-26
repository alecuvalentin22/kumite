#!/bin/sh
# leakscan: look for leaked private material in the tracked files of a git repository.
# Usage: tools/leakscan.sh [--root DIR] [--denylist FILE | --generic-only]
# Output: one line per hit, "<path>:<line>: <category>" (line 0 for a file name),
# then "leakscan: N hits". Matched text and denylist terms are not printed, with one
# exception: a file name is printed whole, on stdout and on stderr, also when it holds a term or is the hit itself;
# a newline in it is printed as the byte \001.
# Exit: 0 no hits, 1 hits, 2 usage error or a scan that could not be done in full: then one line on stderr says why and
# there is no "hits" line. So it is when --root is empty or not the top level of its own work tree, when a tracked name
# holds the byte \001, when a tracked file or the target of a tracked link cannot be read, when a tracked name is no
# regular file (a pipe, a socket, a folder where no submodule is tracked, a link to one of these where no link is
# tracked), when a file cannot be searched (grep fails on it), when the denylist holds a NUL byte, and when a
# temporary file or a step fails.
# GIT_DIR and the other variables that send git to another repository have no effect here: --root alone decides.
# GIT_TRACE and each variable that starts so have no effect either; a trace that git's configuration asks for is written.
# Not scanned: a tracked name that is absent from the work tree, a tracked symbolic link that leads to no regular file, any
# link that leads to nothing, the text of a link itself (where it points), the content of a file that grep takes as binary, a submodule.
# The tool trusts its own temporary folder and the programs of the system; a read of its own lists that fails halfway is
# not proven to be seen.

unset GREP_OPTIONS      # some greps still take options from it; -q would hide every hit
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

# From here on the only line on stderr is the one of die.
exec 3>&2 2>/dev/null
die() {
    printf '%s\n' "leakscan: $1" >&3
    exit 2
}
step="a step or a temporary file failed"

[ -n "$root" ] || die "--root is empty"
tmp=$(mktemp -d "${TMPDIR:-/tmp}/leakscan.XXXXXX") || die "$step"
trap 'rm -rf "$tmp"' EXIT HUP INT TERM

# The list must be the one of --root. A git hook, for one, sets these variables, and git would then list the files of
# another repository or index. GIT_CONFIG* stays: it can hold the safe.directory that git needs to read --root at all.
unset GIT_DIR GIT_COMMON_DIR GIT_WORK_TREE GIT_INDEX_FILE GIT_OBJECT_DIRECTORY GIT_ALTERNATE_OBJECT_DIRECTORIES \
    GIT_NAMESPACE GIT_REFERENCE_BACKEND
# With one of these git writes a file, and it can be one of any folder.
traces=$(env) || die "$step"
traces=$(printf '%s\n' "$traces" | sed -n 's/^\(GIT_TRACE[A-Za-z0-9_]*\)=.*/\1/p') || die "$step"
for name in $traces; do unset "$name"; done

# In a subfolder, or with a core.worktree above --root, git lists names that are not those of --root.
inside=$(git -C "$root" rev-parse --is-inside-work-tree) || die "not a git repository"
up=$(git -C "$root" rev-parse --show-cdup) || die "not a git repository"
[ "$inside" = true ] && [ -z "$up" ] || die "--root is not the top level of its own work tree"

# look OUT ARGS...: grep with ARGS into the file OUT; 0 a match, 1 none. Any other exit code of grep ends the scan.
look() {
    out=$1
    shift
    true > "$out" || die "$step"            # else grep's 1 could mean "not written"
    grep "$@" > "$out"
    case $? in
        0) return 0 ;;
        1) return 1 ;;
        *) die "cannot be searched: $f" ;;
    esac
}

# Entries come from "ls-files -s -z", "<mode> <sha> <stage><TAB><name>": NUL becomes the line separator and a newline
# inside a name becomes \001 (mapped back by unmap before a name is used).
tab=$(printf '\t')
git -C "$root" ls-files -s -z > "$tmp/files0" || die "git cannot list the files"
LC_ALL=C tr -dc '\001' < "$tmp/files0" > "$tmp/marks" || die "$step"
marks=$(wc -c < "$tmp/marks") || die "$step"      # not [ -s ]: a failed lookup looks like an empty file there
[ "$((marks))" -eq 0 ] || die "a tracked name holds the byte \001"
LC_ALL=C tr '\000\n' '\n\001' < "$tmp/files0" > "$tmp/files" || die "$step"

# unmap STRING: set $r to STRING with \001 mapped back to a newline.
unmap() {
    r=$(printf '%s\n' "$1" | LC_ALL=C tr '\001' '\n' && echo x) || die "$step"
    r=${r%x}
    r=${r%?}
}

true > "$tmp/hits" || die "$step"

# Prepared denylist: comments and blank lines removed, one term per line.
f="the denylist"
terms=0
if [ -n "$denylist" ]; then
    cat < "$denylist" > "$tmp/deny.raw" || die "denylist file not readable"
    LC_ALL=C tr -dc '\000' < "$tmp/deny.raw" > "$tmp/nuls" || die "$step"
    nuls=$(wc -c < "$tmp/nuls") || die "$step"
    [ "$((nuls))" -eq 0 ] || die "the denylist holds a NUL byte, so its terms cannot be read"    # grep would hide them
    tr -d '\r' < "$tmp/deny.raw" > "$tmp/deny.lf" || die "$step"
    tr '\t' ' ' < "$tmp/deny.lf" > "$tmp/deny.sp" || die "$step"
    sed -e 's/#.*//' -e 's/^ *//' -e 's/ *$//' < "$tmp/deny.sp" > "$tmp/deny.cut" || die "$step"
    look "$tmp/terms" -v '^$' "$tmp/deny.cut"
    terms=$(wc -l < "$tmp/terms") || die "$step"
    terms=$((terms))
fi

# Generic content patterns: "category<TAB>flags<TAB>pattern". Written with character
# classes so that this file does not match itself. The rules ipv4 and number-12 are
# done per match by scan_numbers below, because a few exact values are allowed.
cat > "$tmp/patterns" <<'PATS' || die "$step"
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
hit() { printf '%s:%s: %s\n' "$f" "$1" "$2" >> "$tmp/hits" || die "$step"; }
# named CATEGORY ARGS...: a hit when grep with ARGS finds the name in the file "name".
named() {
    category=$1
    shift
    if look "$tmp/found" "$@" "$tmp/name"; then hit 0 "$category"; fi
}
while IFS= read -r f; do
    [ -n "$f" ] || continue
    f=${f#*"$tab"}
    unmap "$f"
    printf '%s\n' "$r" > "$tmp/name" || die "$step"
    named slice-id -Ei 'a[3][-_]f[0-9]+'
    named pycache -E '(^|/)__pyca[c]he__(/|$)'
    named pyc -E '\.py[c]$'
    named ds-store -E '(^|/)\.DS_Stor[e]$'
    named home-path -E '/Use[r]s/|/hom[e]/'
    if [ "$terms" -gt 0 ]; then
        named denylist -Fi -f "$tmp/terms"
    fi
done < "$tmp/files" || die "$step"

# scan_numbers FILE: a hit ipv4 or number-12 for each line of a text file that holds
# a whole run of digits and dots that is exactly 4 groups of 1 to 3 digits (an address), or a
# whole run of exactly 12 digits, as the old rules did. The decision is per match, never per
# line. These whole matches are allowed: 127.0.0.1 and 0.0.0.0 (loopback and any-address
# literals) and 999999999999 (the overflow marker of the short cost line). Any other value on
# the same line is still a hit.
scan_numbers() {
    look "$tmp/found" -I . -- "$1" || return 0
    LC_ALL=C awk '{
        s = $0
        while (match(s, /[0-9.]+/)) { print NR "\td\t" substr(s, RSTART, RLENGTH); s = substr(s, RSTART + RLENGTH) }
        s = $0
        while (match(s, /[0-9]+/)) { print NR "\tn\t" substr(s, RSTART, RLENGTH); s = substr(s, RSTART + RLENGTH) }
    }' < "$1" > "$tmp/runs" || die "$step"
    if look "$tmp/whole" -E "^[0-9]+${tab}d${tab}([0-9]{1,3}\.){3}[0-9]{1,3}\$" "$tmp/runs" &&
        look "$tmp/found" -Ev "${tab}(127\.0\.0\.1|0\.0\.0\.0)\$" "$tmp/whole"; then lines ipv4 "$tab"; fi
    if look "$tmp/whole" -E "^[0-9]+${tab}n${tab}[0-9]{12}\$" "$tmp/runs" &&
        look "$tmp/found" -Ev "${tab}999999999999\$" "$tmp/whole"; then lines number-12 "$tab"; fi
}

# lines CATEGORY SEPARATOR: a hit for each line of the file "found"; the number stands before the separator.
lines() {
    cut -d "$2" -f 1 < "$tmp/found" > "$tmp/numbers" || die "$step"
    while IFS= read -r n; do
        hit "$n" "$1"
    done < "$tmp/numbers" || die "$step"
}

# Contents.
while IFS= read -r f; do
    [ -n "$f" ] || continue
    mode=${f%% *}
    f=${f#*"$tab"}
    unmap "$f"
    p=$root/$r
    if [ ! -f "$p" ]; then
        # Only the reason that ls gives tells an absent name from one that cannot be reached. With "/." it is the reason
        # of the target of a link.
        q=$p
        if [ -L "$p" ] && [ ! -e "$p" ]; then q=$p/.; fi
        if why=$(LC_ALL=C ls -d -- "$q" 2>&1 > "$tmp/found"); then
            { [ "$mode" = 120000 ] && [ -L "$p" ]; } || { [ "$mode" = 160000 ] && [ ! -L "$p" ] && [ -d "$p" ]; } || die "no regular file: $f"
        else
            case $why in
                *": No such file or directory" | *": Not a directory") ;;
                *) die "cannot be read: $f" ;;
            esac
        fi
        continue
    fi
    while IFS='	' read -r category flags pat; do
        if look "$tmp/found" -In $flags -e "$pat" -- "$p"; then lines "$category" :; fi
    done < "$tmp/patterns" || die "$step"
    scan_numbers "$p"
    if [ "$terms" -gt 0 ]; then
        if look "$tmp/found" -InFi -f "$tmp/terms" -- "$p"; then lines denylist :; fi
    fi
done < "$tmp/files" || die "$step"

sort -u "$tmp/hits" > "$tmp/out" || die "$step"
count=$(wc -l < "$tmp/out") || die "$step"
count=$((count))
cat "$tmp/out" || die "$step"
echo "leakscan: $count hits" || die "$step"
[ "$count" -eq 0 ]
