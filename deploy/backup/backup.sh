#!/bin/sh
# Nightly encrypted backup: pg_dump (custom format) piped into age, so the dump
# never touches the disk in clear. Only the age *recipients* (public keys) are
# needed here; the private identity stays off the server.
#
# Environment: DATABASE_HOST, DATABASE_PORT, DATABASE_NAME, DATABASE_USER,
# DATABASE_PASSWORD_FILE, BACKUP_AGE_RECIPIENTS_FILE (one age public key per line),
# BACKUP_DIR (default /backups), BACKUP_KEEP_DAYS (default 30).
. /usr/local/bin/common.sh

RECIPIENTS_FILE="${BACKUP_AGE_RECIPIENTS_FILE:-/run/secrets/backup_age_recipients}"
KEEP_DAYS="${BACKUP_KEEP_DAYS:-30}"

if ! grep -q '^age1' "$RECIPIENTS_FILE" 2>/dev/null; then
  echo "no age recipient (a line starting with age1) in $RECIPIENTS_FILE" >&2
  exit 2
fi
mkdir -p "$BACKUP_DIR"

stamp="$(date -u +%Y%m%dT%H%M%SZ)"
target="$BACKUP_DIR/mpp-$stamp.dump.age"
partial="$target.partial"
trap 'rm -rf "$WORK_DIR" "$partial"' EXIT INT TERM

pg_dump --format=custom --no-owner --no-privileges --dbname="$DATABASE_NAME" \
  | age --encrypt --recipients-file "$RECIPIENTS_FILE" --output "$partial"
mv "$partial" "$target"
echo "backup written: $(basename "$target") ($(wc -c < "$target") bytes)"

# Retention: drop encrypted dumps older than KEEP_DAYS and leftovers of failed runs.
find "$BACKUP_DIR" -maxdepth 1 -name 'mpp-*.dump.age' -mtime +"$KEEP_DAYS" -print -delete | sed 's#.*/#removed old backup: #'
find "$BACKUP_DIR" -maxdepth 1 -name 'mpp-*.dump.age.partial' -mmin +60 -delete
