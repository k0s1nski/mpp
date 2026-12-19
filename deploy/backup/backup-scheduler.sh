#!/bin/sh
# Keeps one encrypted backup a day without a cron on the host (ADR 0025).
# Every 15 minutes: when no backup is younger than 23 hours, it runs backup.sh
# once the clock has passed BACKUP_HOUR (default 3, container time zone TZ), or
# at once when the last one is older than 26 hours (the host was off: catch-up).
# The Compose `backup` service runs it with restart: unless-stopped.
. /usr/local/bin/common.sh

HOUR="${BACKUP_HOUR:-3}"
CHECK_SECONDS="${BACKUP_CHECK_SECONDS:-900}"

recent() {  # a backup younger than $1 minutes
  find "$BACKUP_DIR" -maxdepth 1 -name 'mpp-*.dump.age' -mmin -"$1" 2>/dev/null | head -n 1
}

mkdir -p "$BACKUP_DIR"
echo "backup scheduler: daily after ${HOUR}:00 ($(date +%Z)), checked every ${CHECK_SECONDS}s"
while :; do
  if [ -z "$(recent 1380)" ]; then
    now_hour="$(date +%H | sed 's/^0//')"
    if [ "${now_hour:-0}" -ge "$HOUR" ] || [ -z "$(recent 1560)" ]; then
      backup.sh || echo "backup failed; next try in ${CHECK_SECONDS}s" >&2
    fi
  fi
  sleep "$CHECK_SECONDS"
done
