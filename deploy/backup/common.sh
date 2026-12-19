#!/bin/sh
# Shared setup for the backup scripts: connection settings and a private pgpass file.
# Sourced, not run. Never prints the password.
set -eu
set -o pipefail
umask 077

: "${DATABASE_HOST:?DATABASE_HOST is required}"
DATABASE_PORT="${DATABASE_PORT:-5432}"
: "${DATABASE_NAME:?DATABASE_NAME is required}"
: "${DATABASE_USER:?DATABASE_USER is required}"
DATABASE_PASSWORD_FILE="${DATABASE_PASSWORD_FILE:-/run/secrets/postgres_password}"
BACKUP_DIR="${BACKUP_DIR:-/backups}"

if [ ! -r "$DATABASE_PASSWORD_FILE" ]; then
  echo "cannot read the database password file $DATABASE_PASSWORD_FILE" >&2
  exit 2
fi

WORK_DIR="$(mktemp -d)"
trap 'rm -rf "$WORK_DIR"' EXIT INT TERM
# pgpass fields escape backslash and colon.
password="$(sed -e 's/\\/\\\\/g' -e 's/:/\\:/g' "$DATABASE_PASSWORD_FILE" | head -n 1)"
printf '%s:%s:*:%s:%s\n' "$DATABASE_HOST" "$DATABASE_PORT" "$DATABASE_USER" "$password" > "$WORK_DIR/pgpass"
unset password
export PGPASSFILE="$WORK_DIR/pgpass" PGHOST="$DATABASE_HOST" PGPORT="$DATABASE_PORT" PGUSER="$DATABASE_USER"
