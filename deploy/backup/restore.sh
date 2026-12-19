#!/bin/sh
# Restore a backup INTO the application database, replacing its content.
# Stop the backend and the collector first. Usage:
#   CONFIRM_RESTORE=yes restore.sh <backup file>
# Needs AGE_IDENTITY_FILE (the private key). The data, index and settings keys
# that were in use when the backup was taken must be in place before the API starts.
. /usr/local/bin/common.sh

IDENTITY_FILE="${AGE_IDENTITY_FILE:-/run/age-identity}"
file="${1:-}"
if [ -z "$file" ] || [ ! -r "$file" ]; then
  echo "usage: CONFIRM_RESTORE=yes restore.sh <backup file>" >&2
  exit 2
fi
if [ "${CONFIRM_RESTORE:-}" != "yes" ]; then
  echo "this replaces the content of $DATABASE_NAME; set CONFIRM_RESTORE=yes to go on" >&2
  exit 2
fi
age --decrypt --identity "$IDENTITY_FILE" "$file" \
  | pg_restore --clean --if-exists --no-owner --no-privileges --single-transaction --exit-on-error --dbname="$DATABASE_NAME"
echo "restored $(basename "$file") into $DATABASE_NAME"
