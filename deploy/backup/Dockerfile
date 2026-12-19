# Backup image: PostgreSQL 16 client tools plus age (https://age-encryption.org).
# Used by the Compose `backup` profile and the Helm backup CronJob.
# Base image pinned by digest; Dependabot proposes updates (ADR 0026).
FROM postgres:16-alpine@sha256:e7642ac3e515e24afb33f63eb6a21f3326e4c0ae6110129f5ef206ee48502c93

ARG TARGETARCH
ARG AGE_VERSION=v1.2.1
# SHA-256 of the official release archives (github.com/FiloSottile/age/releases).
ARG AGE_SHA256_AMD64=7df45a6cc87d4da11cc03a539a7470c15b1041ab2b396af088fe9990f7c79d50
ARG AGE_SHA256_ARM64=57fd79a7ece5fe501f351b9dd51a82fbee1ea8db65a8839db17f5c080245e99f

# Alpine security fixes since the base image was built; gosu is removed because this
# image never switches user at runtime (USER postgres, empty entrypoint).
RUN apk upgrade --no-cache && rm -f /usr/local/bin/gosu

RUN set -eu; \
    arch="${TARGETARCH:-$(uname -m)}"; \
    case "$arch" in \
      amd64|x86_64) arch=amd64; sum="$AGE_SHA256_AMD64" ;; \
      arm64|aarch64) arch=arm64; sum="$AGE_SHA256_ARM64" ;; \
      *) echo "unsupported architecture: $arch" >&2; exit 1 ;; \
    esac; \
    wget -q -O /tmp/age.tgz "https://github.com/FiloSottile/age/releases/download/${AGE_VERSION}/age-${AGE_VERSION}-linux-${arch}.tar.gz"; \
    echo "$sum  /tmp/age.tgz" | sha256sum -c -; \
    tar -xzf /tmp/age.tgz -C /tmp; \
    install -m 0755 /tmp/age/age /tmp/age/age-keygen /usr/local/bin/; \
    rm -rf /tmp/age /tmp/age.tgz; \
    age --version

COPY deploy/backup/backup.sh deploy/backup/backup-scheduler.sh deploy/backup/restore.sh deploy/backup/restore-check.sh deploy/backup/common.sh /usr/local/bin/
RUN chmod 0755 /usr/local/bin/backup.sh /usr/local/bin/backup-scheduler.sh /usr/local/bin/restore.sh /usr/local/bin/restore-check.sh

USER postgres
ENTRYPOINT []
CMD ["backup.sh"]
