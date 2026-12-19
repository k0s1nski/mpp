# Encrypted backups and restore

The database is backed up every night with `pg_dump` (custom format) piped
straight into [age](https://age-encryption.org), so the dump never sits on disk
in clear. The backup job only holds age *public* keys (recipients); the private
key that decrypts a backup stays off the server.

Sensitive columns are also encrypted inside the database (ADR 0021): a backup
is useless without the data and index keys, so keep those keys too, in a
separate place from the backups.

## What to keep, and where

| Item | Where it lives | Needed for |
|---|---|---|
| Encrypted dumps `mpp-<UTC time>.dump.age` | `./backups/` (Compose) or the backup PVC (Helm); copy them off the host (NAS, cloud bucket) | Any restore |
| age private key (`AGE-SECRET-KEY-1…`) | Password manager or offline storage, **never** on the server | Decrypting a dump |
| `secrets/data_encryption_key` | Same safe place as the age key, not next to the dumps | Reading encrypted columns (labels, IBANs, notes, bank sessions) |
| `secrets/data_index_key` | Same | Duplicate detection and IBAN matching |
| `secrets/settings_encryption_key` | Same | Settings stored encrypted (provider keys, Enable Banking key) |
| `secrets/postgres_password` | Same (or regenerate) | Connecting to the database |

Rotated keys keep their older lines (`k1:…`, `k2:…`): back up the whole file
after each rotation, or older backups will not decrypt.

## Set up (Compose)

1. Create a key pair once, on your own computer:

   ```sh
   age-keygen -o ~/mpp-backup.key        # private key: keep it safe, off the server
   age-keygen -y ~/mpp-backup.key > secrets/backup_age_recipients   # public key, on the server
   ```

   Several recipients (one per line) let any of their private keys decrypt.
2. Run a backup: `make compose-backup`. The file appears in `./backups/`
   (`BACKUP_HOST_DIR` changes the folder), readable only by your user.
   Backups older than `BACKUP_KEEP_DAYS` (default 30) are removed.
3. Let it run every day (ADR 0025): add `COMPOSE_PROFILES=backup` to `.env`,
   then `docker compose up -d`. The `backup` service stays up and makes one
   backup a day after `BACKUP_HOUR` (default 3, Paris time), or at once when the
   last one is older than 26 hours (the host was off). No cron needed;
   `docker compose logs backup` shows each run.

4. Copy `./backups/` off the host (rsync, rclone, NAS sync). The files are
   already encrypted.

## Set up (Helm)

```sh
helm upgrade mpp deploy/helm/trading-back --reuse-values \
  --set backup.enabled=true \
  --set backup.ageRecipients[0]="$(age-keygen -y ~/mpp-backup.key)"
```

The CronJob (`backup.schedule`, default 03:30 UTC) writes to a PVC kept on
uninstall, or to `backup.persistence.existingClaim`. It mounts only the
database password, never the data or settings keys. The image is
`ghcr.io/<owner>/mpp/backup`, built from `deploy/backup/Dockerfile`.

## Restore drill (each quarter)

Restores the newest backup into a scratch database, compares the row count of
every table with the live database, then drops the scratch database. Run it
right after a backup, since rows written in between show as differences.

```sh
make compose-backup
make compose-restore-check AGE_IDENTITY=~/mpp-backup.key
# optionally FILE=/backups/mpp-20261219T033000Z.dump.age
```

Expected end: `row counts match the live database`. On Kubernetes, run
`restore-check.sh` in a one-off pod from the backup image with the private key
mounted at `/run/age-identity` for the duration of the drill only.

## Full restore

1. Put the keys back (`secrets/data_encryption_key`, `data_index_key`,
   `settings_encryption_key`, `postgres_password`) exactly as they were when
   the backup was taken.
2. Stop the API and the collector: `docker compose stop backend frontend`.
3. Start the database alone (`docker compose up -d db`) and restore:

   ```sh
   BACKUP_UID=$(id -u) BACKUP_GID=$(id -g) docker compose --profile backup run --rm -e CONFIRM_RESTORE=yes \
     -v ~/mpp-backup.key:/run/age-identity:ro \
     backup restore.sh /backups/mpp-<time>.dump.age
   ```

   The restore runs in one transaction and replaces the content of the
   database.
4. Start the stack again (`make compose-up`): the API applies any newer
   migrations at startup.
5. Sign in and check the net worth and the latest movements.

Bank consents (Enable Banking) restored from an old backup may have expired;
the Comptes page then asks to link the bank again.
