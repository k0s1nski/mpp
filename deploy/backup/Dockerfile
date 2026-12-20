# Backup image: PostgreSQL 16 client tools plus age (https://age-encryption.org).
# Used by the Compose `backup` profile and the Helm backup CronJob.
# age is built from source with a current Go toolchain: the published release binaries
# carry Go standard-library advisories that only a rebuild fixes (ADR 0026). The tag is
# checked against its commit, and Go verifies every module against sum.golang.org.
FROM golang:1.27-alpine@sha256:8a75a689dd0c842764e6df05ff6d8a06fd2c2824f3668352f747bef28e6b39fa AS age
ARG AGE_VERSION=v1.4.0
ARG AGE_COMMIT=27282b6f4feedd127d810e21e119d1ca61fcbadb
ENV CGO_ENABLED=0 GOFLAGS=-trimpath
RUN apk add --no-cache git \
    && git clone --quiet --depth 1 --branch "${AGE_VERSION}" https://github.com/FiloSottile/age /src \
    && test "$(git -C /src rev-parse HEAD)" = "${AGE_COMMIT}"
WORKDIR /src
# Newest golang.org/x/crypto for the same reason as the toolchain.
RUN go get golang.org/x/crypto@latest \
    && go mod tidy \
    && go build -ldflags "-s -w -X main.Version=${AGE_VERSION}" -o /out/ ./cmd/age ./cmd/age-keygen \
    && /out/age --version

# Base image pinned by digest; Dependabot proposes updates (ADR 0026).
FROM postgres:16-alpine@sha256:e7642ac3e515e24afb33f63eb6a21f3326e4c0ae6110129f5ef206ee48502c93

# Alpine security fixes since the base image was built; gosu is removed because this
# image never switches user at runtime (USER postgres, empty entrypoint).
RUN apk upgrade --no-cache && rm -f /usr/local/bin/gosu

COPY --from=age /out/age /out/age-keygen /usr/local/bin/
RUN age --version

COPY deploy/backup/backup.sh deploy/backup/backup-scheduler.sh deploy/backup/restore.sh deploy/backup/restore-check.sh deploy/backup/common.sh /usr/local/bin/
RUN chmod 0755 /usr/local/bin/backup.sh /usr/local/bin/backup-scheduler.sh /usr/local/bin/restore.sh /usr/local/bin/restore-check.sh

USER postgres
ENTRYPOINT []
CMD ["backup.sh"]
