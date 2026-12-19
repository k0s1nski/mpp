#!/bin/sh
# Restore drill: decrypt a backup into a scratch database, compare the row count
# of every table with the live database, then drop the scratch database.
# Usage: restore-check.sh [backup file]   (default: the newest in BACKUP_DIR)
# Needs AGE_IDENTITY_FILE (the private key, mounted only for the drill) and a
# database user allowed to create databases. Run it right after a backup: rows
# written since then show up as differences.
. /usr/local/bin/common.sh

IDENTITY_FILE="${AGE_IDENTITY_FILE:-/run/age-identity}"
file="${1:-$(ls -1t "$BACKUP_DIR"/mpp-*.dump.age 2>/dev/null | head -n 1)}"
if [ -z "$file" ] || [ ! -r "$file" ]; then
  echo "no backup file to check in $BACKUP_DIR" >&2
  exit 2
fi
if [ ! -r "$IDENTITY_FILE" ]; then
  echo "cannot read the age identity $IDENTITY_FILE" >&2
  exit 2
fi

scratch="${DATABASE_NAME}_restore_check"
trap 'dropdb --if-exists "$scratch" >/dev/null 2>&1 || true; rm -rf "$WORK_DIR"' EXIT INT TERM
dropdb --if-exists "$scratch"
createdb "$scratch"
age --decrypt --identity "$IDENTITY_FILE" "$file" \
  | pg_restore --no-owner --no-privileges --exit-on-error --dbname="$scratch"

counts() {
  tables="$(psql -At -d "$1" -c "select quote_ident(table_name) from information_schema.tables where table_schema = 'public' and table_type = 'BASE TABLE' order by 1")"
  for table in $tables; do
    printf '%s %s\n' "$table" "$(psql -At -d "$1" -c "select count(*) from public.$table")"
  done
}
counts "$DATABASE_NAME" > "$WORK_DIR/live"
counts "$scratch" > "$WORK_DIR/restored"

echo "restored $(basename "$file") into $scratch: $(wc -l < "$WORK_DIR/restored") tables"
if diff -u "$WORK_DIR/live" "$WORK_DIR/restored" > "$WORK_DIR/diff"; then
  echo "row counts match the live database"
else
  echo "row counts differ (live -> restored):" >&2
  grep '^[-+][^-+]' "$WORK_DIR/diff" >&2
  exit 1
fi
