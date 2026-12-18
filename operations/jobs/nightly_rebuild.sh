#!/usr/bin/env sh
# =============================================================================
# operations/jobs/nightly_rebuild.sh — rebuild the current season's profiles and the engine bundle.
#
# The profile step writes DuckDB and needs its write lock; the bundle step reads
# it and publishes a new bundle version. The app holds no handle on the file, so
# the scheduler runs this job beside the app at 08:00 UTC. The app restarts
# itself on the new bundle (api/app/bundle_watch.py).
#
# Each step reruns by its own rule, so a failed bundle build never repeats the
# profile step:
#   - the profile step runs again only after a crash (with_retry.sh);
#   - the bundle step runs once more after ANY failure. The image's random memory
#     fault (CLAUDE.md section 2a) can surface as an ordinary exception with exit
#     1, as on 2026-12-01 and 2026-12-17. A real bug fails twice and still fails
#     the job.
# The second bundle build does not start when it could outlast the data backup's
# wait for this job (REBUILD_RETRY_LIMIT_S below). RETRY_SLEEP_S overrides the
# 30-second pause before it.
#
# By hand:
#   docker compose run --rm app sh /app/operations/jobs/nightly_rebuild.sh
# =============================================================================
set -eu

YEAR="$(date -u +%Y)"
# No default password: the container composes the DSN from .env.
: "${BASEBALL_DB_DSN:?BASEBALL_DB_DSN is not set - the jobs service composes it from .env (see .env.example)}"
export BASEBALL_DB_DSN
export BASEBALL_DUCKDB_PATH="${BASEBALL_DUCKDB_PATH:-/data/baseball_sim.duckdb}"

JOBS="$(dirname "$0")"
MARK_DIR="${INGEST_MARK_DIR:-/data/ingest_marks}"
# The data backup waits 2 hours for this job, then skips the DuckDB copy. The
# longest measured bundle build took 96 minutes. So a second build may start until
# the backup has waited 20 minutes. Before the backup starts, there is always time.
LIMIT_S="${REBUILD_RETRY_LIMIT_S:-1200}"
# An older mark is one a dead backup left (the backups use the same 6 hours).
STALE_S=21600

log() { echo "[nightly-rebuild $(date -u '+%Y-%m-%dT%H:%M:%SZ')] $*"; }

# True when a second bundle build could outlast the data backup's wait.
too_late() {
  f="$MARK_DIR/nightly-backup.running"
  [ -f "$f" ] || return 1
  started="$(cat "$f" 2>/dev/null || echo 0)"
  waited=$(( $(date -u +%s) - ${started:-0} ))
  [ "$waited" -gt "$LIMIT_S" ] && [ "$waited" -lt "$STALE_S" ]
}

build_bundle() { python -m bundle.build_bundle --what all; }

# The profiles read Postgres, so the night's loads go first: the finals, the
# Savant numbers and the bullpen availability.
# The wait never fails the rebuild.
log "0/2 wait for the raw-data loads"
sh "$JOBS/wait_for_ingest.sh"

log "1/2 profiles.build_profiles --seasons ${YEAR}"
sh "$JOBS/with_retry.sh" 3 python -m profiles.build_profiles --seasons "${YEAR}"

log "2/2 bundle.build_bundle --what all"
code=0
build_bundle || code=$?
if [ "$code" -ne 0 ]; then
  if too_late; then
    log "the bundle build exited ${code}; too late for a second try, the data backup is waiting"
    exit "$code"
  fi
  log "the bundle build exited ${code}; running it once more"
  sleep "${RETRY_SLEEP_S:-30}"
  build_bundle
fi

log "done"
