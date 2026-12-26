# ADR 0032: HTTPS on the internal network, with an authority of our own

- Title: HTTPS on the internal network, with an authority of our own
- Status: accepted (owner, 2026-12-26)
- Date: 2026-12-26

## Context

ADR 0031 makes the internal web address the only place where a phone can be accepted.
That page was plain HTTP: ADR 0021 kept TLS for the edge.

## Problem

Someone on the home network who can intercept traffic could steal the session or a code
while the owner uses the page, and accept their own phone. A public authority such as
Let's Encrypt does not sign names like `home.lan`.

## Decision

- **cert-manager** issues and renews the certificates. It is installed as its own release:
  its documentation asks never to embed it in another chart, since a cluster has only one.
- **One authority per internal domain**, chart `deploy/authority`: a self-signed bootstrap
  issuer signs the authority, and ClusterIssuer `internal-authority` signs with it. Any
  application of the cluster can use it.
- The authority can only sign for its domain: a **critical name constraint** permits
  `<domain>` and excludes every IP address. Its key is the best thing to steal here, and
  devices refuse what it would sign for a bank.
- ECDSA P-256, ten years, same key at each renewal, kept when the release is removed:
  changing it means visiting every device.
- **The gateway** serves the internal address with TLS 1.3 only and HSTS, with a certificate for
  `mobile.consoleHost` (`mobile.tls`, on by default with the gateway). Port 80 redirects to
  that fixed name, whatever `Host` says, and never forwards anything to the API.
- **With an ingress** instead of the gateway, the pages redirect plain HTTP the same way, from
  the scheme that the ingress reports.
- The gateway reloads nginx when Kubernetes updates the certificate, without a restart.
- **The authority's certificate is downloadable** at `http://<internal name>/autorite.crt`.
  It is public, but a download over HTTP can be replaced on the way, so the owner compares
  its fingerprint with the one read from the cluster before trusting it.
- The Android app does not use this authority: it keeps trusting only the server authority
  of its QR code (ADR 0031). A stolen web authority does not open the phones' gateway.

## Alternatives considered

- **A public name with a DNS challenge:** no authority to install, but it needs a public
  domain, its DNS credentials in the cluster, and publishes internal names in public logs.
- **A certificate made by hand with openssl:** nothing to install in the cluster, but
  renewed by hand, so one day it expires.
- **cert-manager as a chart dependency:** refused by its own documentation; removing this
  application would remove the certificates of the others.
- **An offline root with an intermediate in the cluster:** a stolen cluster key could then
  be replaced without visiting the devices. More steps for the owner; can be added later.

## Consequences

- The session cookie is `Secure` at home too, and the page can install its service worker
  and receive Web Push.
- Each device that opens the web page must install the authority once.

## Risks

- Whoever reads Secrets in the `cert-manager` namespace can sign for the internal domain,
  and only for it. Protect the cluster's access and its backups.
- Name constraints are enforced by the devices. Browsers and OpenSSL do it; an old client
  that ignores them must refuse the certificate, because the constraint is critical.
- Losing the authority's Secret means a new authority on every device: back it up.

## Migration or rollout plan

`docs/operations/internal-https.md`. The existing ingress can use the authority at once
(`ingress.tls.*`), before the gateway is turned on.

## Validation plan

- `tests/test_gateway_nginx.py` against a real nginx: redirect to the fixed name, no API on
  port 80, `Secure` cookie even when a client claims HTTP, refusal without the authority,
  refusal of certificates outside the domain, renewal without a restart.
- CI renders both charts with and without TLS.

## Related code

`deploy/authority/`, `deploy/helm/files/gateway.conf`, `console.inc`, `gateway.sh`,
`deploy/helm/templates/gateway.yaml`, `frontend.yaml`, `ingress.yaml`.

## Related issues or pull requests

ADR 0021, ADR 0031.
