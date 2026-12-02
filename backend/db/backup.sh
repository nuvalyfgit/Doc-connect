#!/bin/sh
# Nightly PostgreSQL backups for DocConnect (SEC-03). Runs as the `db-backup` service in
# docker-compose.dokploy.yml, in the same image as the database so pg_dump's version
# always matches the server's -- a pg_dump older than the server refuses to run.
#
#   sh /db/backup.sh          loop forever: one dump a day at $BACKUP_AT
#   sh /db/backup.sh now      one dump straight away, then exit (before a risky deploy)
#
# Connection details come from the standard PG* variables the service sets. Dumps land in
# /backups (the `backups` volume) as docconnect-YYYYMMDD-HHMMSS.dump, in pg_dump's custom
# format: compressed, and restorable table by table with pg_restore. Restoring is in
# backend/db/README.md.
#
# What this does NOT do: copy anything off this server. The volume sits on the same disk
# as the database, so it covers a bad migration, a deleted table or a corrupted database,
# and not the loss of the server itself. Copying /backups somewhere else is the remaining
# step -- see "Backups" in backend/db/README.md.
set -eu

DIR=/backups
KEEP_DAYS="${BACKUP_KEEP_DAYS:-14}"
AT="${BACKUP_AT:-02:30}"

log() { echo "$(date '+%Y-%m-%d %H:%M:%S %Z') db-backup: $*"; }

dump() {
  stamp=$(date +%Y%m%d-%H%M%S)
  final="$DIR/docconnect-$stamp.dump"
  partial="$final.partial"
  # Written under a temporary name and renamed only once pg_dump succeeds, so a dump
  # that died halfway can never be mistaken for a good one -- or prune a good one.
  if pg_dump --format=custom --file="$partial"; then
    mv "$partial" "$final"
    log "wrote $(basename "$final") ($(du -h "$final" | cut -f1))"
  else
    rm -f "$partial"
    log "ERROR pg_dump failed; the existing backups are untouched"
    return 1
  fi
  # Only after a successful dump, so a run of failures never deletes the last good copy.
  find "$DIR" -maxdepth 1 -name 'docconnect-*.dump' -mtime +"$KEEP_DAYS" -print -delete \
    | sed 's|^.*/|  pruned |'
}

seconds_until() {
  # Next occurrence of HH:MM in local time ($TZ).
  now=$(date +%s)
  target=$(date -d "today $1" +%s)
  if [ "$target" -le "$now" ]; then
    target=$(date -d "tomorrow $1" +%s)
  fi
  echo $((target - now))
}

case "${1:-loop}" in
  now)
    mkdir -p "$DIR"
    dump
    ;;
  loop)
    mkdir -p "$DIR"
    # PID 1 ignores SIGTERM unless told otherwise. `sleep & wait` keeps the wait
    # interruptible, so `docker stop` and a redeploy end this at once, not after 10s.
    trap 'log "stopping"; exit 0' TERM INT
    log "daily at $AT ($(date +%Z)), keeping $KEEP_DAYS days in $DIR"
    while true; do
      sleep "$(seconds_until "$AT")" &
      wait $!
      dump || true
    done
    ;;
  *)
    echo "usage: backup.sh [loop|now]" >&2
    exit 2
    ;;
esac
