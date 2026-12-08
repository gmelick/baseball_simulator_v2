#!/usr/bin/env sh
# =============================================================================
# operations/backup/postgres/pg_backup.sh — the nightly Postgres backup.
#
# The script dumps the database in directory format, the only pg_dump format
# that restores in parallel. It runs in the db container as the postgres OS
# user over the unix socket, so it needs no password. It never echoes a command.
#
# One run writes one set:
#
#   $BACKUP_ROOT/postgres/<TS>/
#       dump/              pg_dump -Fd (toc.dat and one .dat.gz per table)
#       counts_before.tsv  'schema.table<TAB>count', just before the dump
#       counts_after.tsv   the same, just after the dump
#       manifest.json      written last; a set without it is incomplete
#
# TS is the UTC start time, %Y%m%dT%H%M%SZ. The set is built as <TS>.partial
# and renamed after every file is synced. The next run deletes any partial set.
# A set whose manifest.json does not read as one JSON object is broken: the
# free-space guard and the retention neither count it nor delete it, and the
# run logs its name for a person to check.
# The live service may write during the dump, so the restore checks each
# table's count against the two counts.
#
# Callers:
#   Ofelia, nightly at 10:00 UTC:  sh /opt/baseball/backup/pg_backup.sh
#   By hand:                       make backup
#
# Exit codes: 0 the set is complete; 1 the backup failed (nothing is pruned);
# 2 a refusal before any write (a bad root or setting, too little free space,
# or another run holds the lock).
#
# The lock folder $BACKUP_ROOT/postgres/.lock allows one run at a time; its
# owner file holds the pid and the start epoch. A lock is stale when its pid
# is gone or it is older than BACKUP_LOCK_STALE_S.
#
# Settings (environment, with defaults):
#   BACKUP_ROOT=/backups  BACKUP_KEEP=3  PG_DUMP_JOBS=4  PG_DUMP_COMPRESS=3
#   POSTGRES_USER=baseball_user  POSTGRES_DB=baseball_sim
#   BACKUP_MIN_FREE_GB=10  BACKUP_FREE_FACTOR_TENTHS=15 (1.5 x the newest set)
#   BACKUP_LOCK_STALE_S=21600 (6 h)
# =============================================================================
set -eu

root="${BACKUP_ROOT:-/backups}"
keep="${BACKUP_KEEP:-3}"
dump_jobs="${PG_DUMP_JOBS:-4}"
dump_compress="${PG_DUMP_COMPRESS:-3}"
pg_user="${POSTGRES_USER:-baseball_user}"
pg_db="${POSTGRES_DB:-baseball_sim}"
min_free_gb="${BACKUP_MIN_FREE_GB:-10}"
free_factor_tenths="${BACKUP_FREE_FACTOR_TENTHS:-15}"
lock_stale_s="${BACKUP_LOCK_STALE_S:-21600}"

log() { echo "[pg-backup $(date -u '+%Y-%m-%dT%H:%M:%SZ')] $*"; }
err() { echo "[pg-backup $(date -u '+%Y-%m-%dT%H:%M:%SZ')] ERROR: $*" >&2; }
fail() { err "$*"; exit 1; }
refuse() { err "$*"; exit 2; }

usage() {
    echo "usage: sh pg_backup.sh   (settings come from the environment; see the header)"
}

case "${1:-}" in
    "") ;;
    -h | --help) usage; exit 0 ;;
    *) usage >&2; exit 2 ;;
esac

# Each numeric setting must be a whole number.
for pair in "BACKUP_KEEP=$keep" "PG_DUMP_JOBS=$dump_jobs" "PG_DUMP_COMPRESS=$dump_compress" \
    "BACKUP_MIN_FREE_GB=$min_free_gb" "BACKUP_FREE_FACTOR_TENTHS=$free_factor_tenths"     "BACKUP_LOCK_STALE_S=$lock_stale_s"; do
    case "${pair#*=}" in
        "" | *[!0-9]*) refuse "${pair%%=*} must be a whole number, not '${pair#*=}'" ;;
    esac
done
[ "$keep" -ge 1 ] || refuse "BACKUP_KEEP must be at least 1"

psql_q() {
    psql -q -X --no-password -v ON_ERROR_STOP=1 -At -U "$pg_user" -d "$pg_db" "$@"
}

# Escape a JSON string body: the backslash and the double quote.
json_esc() { printf '%s' "$1" | sed 's/\\/\\\\/g; s/"/\\"/g'; }

# --- The set lister (tests/unit/operations/test_backup_sets.py runs this block alone) ---
# A set is complete only when its manifest.json reads as one JSON object, the
# rule of the Python lister (operations/backup/find_sets.py). A set whose
# manifest does not read is broken: no lister counts it, and nothing deletes it.

# Exit 0 when the file $1 holds one JSON object and nothing else. The awk
# program follows the JSON grammar and reads NaN and Infinity, as Python does.
# Like Python, it refuses a byte sequence that is not UTF-8.
manifest_reads() {
    LC_ALL=C awk '
    BEGIN { for (i = 128; i < 256; i++) hi[sprintf("%c", i)] = i }
    function byte_at(q,    c) { c = substr(s, q, 1); return (c in hi) ? hi[c] : 0 }
    function utf8(    b, k, lo, up, i) {
        b = byte_at(p)
        if (b >= 194 && b <= 223) { k = 1; lo = 128; up = 191 }
        else if (b == 224) { k = 2; lo = 160; up = 191 }
        else if ((b >= 225 && b <= 236) || b == 238 || b == 239) { k = 2; lo = 128; up = 191 }
        else if (b == 237) { k = 2; lo = 128; up = 159 }
        else if (b == 240) { k = 3; lo = 144; up = 191 }
        else if (b >= 241 && b <= 243) { k = 3; lo = 128; up = 191 }
        else if (b == 244) { k = 3; lo = 128; up = 143 }
        else return 0
        for (i = 1; i <= k; i++) {
            b = byte_at(p + i)
            if (i == 1 && (b < lo || b > up)) return 0
            if (i > 1 && (b < 128 || b > 191)) return 0
        }
        p += k + 1
        return 1
    }
    function skip_ws() { while (p <= n && index(" \t\n\r", substr(s, p, 1)) > 0) p++ }
    function value(    c) {
        skip_ws()
        c = substr(s, p, 1)
        if (c == "{") return object()
        if (c == "[") return array()
        if (c == "\"") return string()
        if (substr(s, p, 4) == "true" || substr(s, p, 4) == "null") { p += 4; return 1 }
        if (substr(s, p, 5) == "false") { p += 5; return 1 }
        if (substr(s, p, 3) == "NaN") { p += 3; return 1 }
        if (substr(s, p, 8) == "Infinity") { p += 8; return 1 }
        if (substr(s, p, 9) == "-Infinity") { p += 9; return 1 }
        return number()
    }
    function object(    c) {
        p++
        skip_ws()
        if (substr(s, p, 1) == "}") { p++; return 1 }
        while (1) {
            skip_ws()
            if (substr(s, p, 1) != "\"" || !string()) return 0
            skip_ws()
            if (substr(s, p, 1) != ":") return 0
            p++
            if (!value()) return 0
            skip_ws()
            c = substr(s, p, 1)
            p++
            if (c == "}") return 1
            if (c != ",") return 0
        }
    }
    function array(    c) {
        p++
        skip_ws()
        if (substr(s, p, 1) == "]") { p++; return 1 }
        while (1) {
            if (!value()) return 0
            skip_ws()
            c = substr(s, p, 1)
            p++
            if (c == "]") return 1
            if (c != ",") return 0
        }
    }
    function string(    c) {
        p++
        while (p <= n) {
            c = substr(s, p, 1)
            if (c == "\"") { p++; return 1 }
            if (c == "\\") {
                c = substr(s, p + 1, 1)
                if (c != "" && index("\"\\/bfnrt", c) > 0) { p += 2; continue }
                if (c == "u" && substr(s, p + 2, 4) ~ /^[0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f][0-9A-Fa-f]$/) { p += 6; continue }
                return 0
            }
            if (c in hi) {
                if (!utf8()) return 0
                continue
            }
            if (c < " ") return 0
            p++
        }
        return 0
    }
    function number() {
        if (!match(substr(s, p, 1024), /^-?(0|[1-9][0-9]*)(\.[0-9]+)?([eE][-+]?[0-9]+)?/)) return 0
        p += RLENGTH
        return 1
    }
    { s = s $0 "\n" }
    END {
        n = length(s)
        p = 1
        skip_ws()
        if (substr(s, p, 1) != "{" || !value()) exit 1
        skip_ws()
        if (p <= n) exit 1
        exit 0
    }' "$1" 2>/dev/null
}

# The complete sets of the store, oldest first (the names sort by time).
complete_sets() {
    for d in "$store"/*; do
        [ -d "$d" ] || continue
        name="${d##*/}"
        case "$name" in *.partial) continue ;; esac
        [ -f "$d/manifest.json" ] && manifest_reads "$d/manifest.json" && echo "$name"
    done | LC_ALL=C sort
}

# The broken sets of the store: a manifest.json that does not read.
broken_sets() {
    for d in "$store"/*; do
        [ -d "$d" ] || continue
        name="${d##*/}"
        case "$name" in *.partial) continue ;; esac
        [ -f "$d/manifest.json" ] || continue
        manifest_reads "$d/manifest.json" || echo "$name"
    done | LC_ALL=C sort
}
# --- end of the set lister ---

# The bytes a set's manifest records, else the folder's size.
set_bytes() {
    b=$(sed -n 's/^[[:space:]]*"bytes":[[:space:]]*\([0-9][0-9]*\).*/\1/p' "$1/manifest.json" | head -n 1)
    if [ -z "$b" ]; then
        b=$(( $(du -sk "$1" | awk '{print $1}') * 1024 ))
    fi
    echo "$b"
}

# Flush one tree to disk, file by file. A bare `sync` flushes every file
# system the container sees and can stall for minutes on a bind mount.
sync_tree() { find "$1" -exec sync {} +; }

# The free KiB on the backup root (the bind mount reports the host disk).
free_kb() { df -Pk "$root" | awk 'NR == 2 {print $4}'; }

TABLES_SQL="select n.nspname || '.' || c.relname
from pg_catalog.pg_class c
join pg_catalog.pg_namespace n on n.oid = c.relnamespace
where c.relkind = 'r' and n.nspname in ('raw', 'sim', 'public')
order by 1"

# Write 'schema.table<TAB>count' for every table of raw, sim and public, sorted.
take_counts() {
    out="$1"
    tables=$(psql_q -c "$TABLES_SQL") || fail "cannot list the tables"
    : > "$out.unsorted"
    for t in $tables; do
        schema="${t%%.*}"
        rel="${t#*.}"
        n=$(psql_q -c "select count(*) from \"$schema\".\"$rel\"") || fail "cannot count $t"
        printf '%s\t%s\n' "$t" "$n" >> "$out.unsorted"
    done
    LC_ALL=C sort "$out.unsorted" > "$out"
    rm -f "$out.unsorted"
}

# --- 1. The root must exist and be writable. ---------------------------------
if [ ! -d "$root" ] || [ ! -w "$root" ]; then
    refuse "the backup root $root is missing or not writable"
fi
store="$root/postgres"
mkdir -p "$store" || refuse "cannot create $store"

# --- 1b. The lock: one backup run at a time. ----------------------------------
lock="$store/.lock"
take_lock() {
    mkdir "$lock" 2>/dev/null || return 1
    printf '%s %s\n' "$$" "$(date -u '+%s')" > "$lock/owner"
}
if ! take_lock; then
    owner_pid=""
    owner_epoch=""
    if [ -f "$lock/owner" ]; then
        read -r owner_pid owner_epoch < "$lock/owner" || :
    fi
    case "$owner_epoch" in "" | *[!0-9]*) owner_epoch=0 ;; esac
    age_s=$(( $(date -u '+%s') - owner_epoch ))
    alive=0
    case "$owner_pid" in
        "" | *[!0-9]*) ;;
        *) if kill -0 "$owner_pid" 2>/dev/null; then alive=1; fi ;;
    esac
    if [ "$alive" = "1" ] && [ "$age_s" -lt "$lock_stale_s" ]; then
        refuse "another backup run (pid $owner_pid, ${age_s} s old) holds $lock; nothing deleted"
    fi
    log "removing a stale lock (pid ${owner_pid:-unknown}, ${age_s} s old)"
    rm -rf "$lock"
    take_lock || refuse "another backup run took $lock; nothing deleted"
fi
trap 'rm -rf "$lock"' EXIT
trap 'exit 1' INT TERM HUP

# --- 2. Delete the sets a dead run left behind. ------------------------------
for d in "$store"/*.partial; do
    [ -e "$d" ] || continue
    log "deleting the incomplete set ${d##*/}"
    rm -rf "$d"
done

# --- 2b. Name each broken set once; the guard and the retention leave it. ----
for name in $(broken_sets); do
    log "the set $name has a manifest that does not read; the guard and the retention leave it"
done

# --- 3. The free-space guard. -------------------------------------------------
while :; do
    newest=$(complete_sets | tail -n 1)
    newest_bytes=0
    if [ -n "$newest" ]; then
        newest_bytes=$(set_bytes "$store/$newest")
    fi
    need_kb=$(( min_free_gb * 1048576 ))
    factor_kb=$(( newest_bytes * free_factor_tenths / 10 / 1024 ))
    if [ "$factor_kb" -gt "$need_kb" ]; then
        need_kb="$factor_kb"
    fi
    have_kb=$(free_kb) || refuse "cannot read the free space on $root"
    case "$have_kb" in
        "" | *[!0-9]*) refuse "cannot read the free space on $root" ;;
    esac
    if [ "$have_kb" -ge "$need_kb" ]; then
        break
    fi
    count=$(complete_sets | wc -l)
    if [ "$count" -gt 2 ]; then
        oldest=$(complete_sets | head -n 1)
        log "free space ${have_kb} KiB is under ${need_kb} KiB: deleting the oldest set $oldest"
        rm -rf "${store:?}/$oldest"
        continue
    fi
    refuse "free space ${have_kb} KiB on $root is under the ${need_kb} KiB the guard needs"
done

# --- 4. Dump. -----------------------------------------------------------------
start_s=$(date -u '+%s')
ts=$(date -u '+%Y%m%dT%H%M%SZ')
final="$store/$ts"
partial="$final.partial"
[ ! -e "$final" ] || fail "the set $ts exists already"
mkdir -p "$partial" || fail "cannot create $partial"
log "start: database $pg_db, set $ts, $dump_jobs jobs, compression $dump_compress"

server_version=$(psql_q -c "show server_version") || fail "cannot read the server version"
client_version=$(pg_dump --version) || fail "cannot read the pg_dump version"

take_counts "$partial/counts_before.tsv"
log "counted $(wc -l < "$partial/counts_before.tsv" | tr -d ' ') tables before the dump"

pg_dump -Fd -j "$dump_jobs" -Z "$dump_compress" -U "$pg_user" -d "$pg_db" -f "$partial/dump" \
    || fail "pg_dump failed; the set stays incomplete"
pg_restore --list "$partial/dump" > /dev/null || fail "pg_restore --list cannot read the dump"
log "the dump reads back (pg_restore --list)"

take_counts "$partial/counts_after.tsv"
alembic_head=$(psql_q -c "select version_num from public.alembic_version") \
    || fail "cannot read the alembic head"

# --- 4b. The off-site copy must be able to read the set. ----------------------
# pg_dump creates the dump folder 0700, and the off-site copy reads it as
# another user. The host folder's own permissions guard the files.
chmod -R u=rwX,go=rX "$partial" || fail "cannot make the set readable"

# --- 5. The manifest, written last. -------------------------------------------
files_list="$partial/.files.list"
files_part="$partial/.files.part"
(cd "$partial" && find . -type f ! -name manifest.json ! -name 'manifest.json.tmp' \
    ! -name '.files.*' | sed 's|^\./||' | LC_ALL=C sort) > "$files_list" \
    || fail "cannot list the set's files"
: > "$files_part"
total=0
n_files=0
while IFS= read -r p; do
    [ -n "$p" ] || continue
    # stat, never wc: busybox wc reads in small chunks, which takes minutes
    # per gigabyte over the Docker Desktop bind mount.
    size=$(stat -c %s "$partial/$p") || fail "cannot size $p"
    sum=$(sha256sum "$partial/$p" | awk '{print $1}') || fail "cannot hash $p"
    total=$(( total + size ))
    if [ "$n_files" -gt 0 ]; then
        printf ',\n' >> "$files_part"
    fi
    printf '    {"path": "%s", "bytes": %s, "sha256": "%s"}' \
        "$(json_esc "$p")" "$size" "$sum" >> "$files_part"
    n_files=$(( n_files + 1 ))
done < "$files_list"

sync_tree "$partial" || fail "cannot sync the set to disk"
seconds=$(( $(date -u '+%s') - start_s ))
created_at=$(date -u '+%Y-%m-%dT%H:%M:%SZ')
host=$(uname -n)
{
    printf '{\n'
    printf '  "store": "postgres",\n'
    printf '  "set": "%s",\n' "$ts"
    printf '  "created_at": "%s",\n' "$created_at"
    printf '  "seconds": %s.0,\n' "$seconds"
    printf '  "bytes": %s,\n' "$total"
    printf '  "host": "%s",\n' "$(json_esc "$host")"
    printf '  "tool": "operations/backup/postgres/pg_backup.sh",\n'
    printf '  "database": "%s",\n' "$(json_esc "$pg_db")"
    printf '  "server_version": "%s",\n' "$(json_esc "$server_version")"
    printf '  "client_version": "%s",\n' "$(json_esc "$client_version")"
    printf '  "format": "directory",\n'
    printf '  "jobs": %s,\n' "$dump_jobs"
    printf '  "compress": %s,\n' "$dump_compress"
    printf '  "alembic_head": "%s",\n' "$(json_esc "$alembic_head")"
    printf '  "pg_restore_list_ok": true,\n'
    printf '  "counts_files": ["counts_before.tsv", "counts_after.tsv"],\n'
    printf '  "files": [\n'
    cat "$files_part"
    printf '\n  ]\n}\n'
} > "$partial/manifest.json.tmp" || fail "cannot write the manifest"
rm -f "$files_list" "$files_part"
mv "$partial/manifest.json.tmp" "$partial/manifest.json" || fail "cannot write the manifest"
sync_tree "$partial" || fail "cannot sync the manifest to disk"
mv "$partial" "$final" || fail "cannot rename $partial"
sync "$store" || fail "cannot sync $store"

# --- 6. Retention: keep the newest BACKUP_KEEP complete sets. -----------------
count=$(complete_sets | wc -l)
excess=$(( count - keep ))
if [ "$excess" -gt 0 ]; then
    for old in $(complete_sets | head -n "$excess"); do
        [ "$old" = "$ts" ] && continue
        log "retention: deleting the set $old"
        rm -rf "${store:?}/$old"
    done
fi

echo "BACKUP OK postgres $ts $total bytes $seconds s"
