# ADR 0031: Native Android app, phones accepted from the internal address, intrusion bans

- Title: Native Android app, phones accepted from the internal address, intrusion bans
- Status: accepted (owner, 2026-12-26: access from everywhere through the encrypted tunnel). Replaces phase 2 of ADR 0022 and the mobile token flow of ADR 0021. Implemented: server, gateway, Réglages. Next: the Android app.
- Date: 2026-12-26

## Context

The owner asked for a real Android app, installed on their phone and linked to
their server, with these rules:

- the link is secure and reliable;
- a new phone is accepted only from the internal address of the app;
- that address must be the one served by the cluster, not the copy relayed by
  the owner's reverse proxy;
- attempts to get in are banned (fail2ban) and raise an alert;
- the security is checked several times: "un véritable bunker".

Today the internal address is plain HTTP, and the planned outside access ends
TLS on the edge nginx (ADR 0021), so the edge would read every password, token
and balance. `POST /api/auth/token` gives a token to any client that knows the
password and a TOTP code: nobody has to accept the phone.

## Problem

Link known phones to the server so that an unknown client cannot even talk to
the API, the relay in between cannot read or change anything, and nobody can
accept a phone from outside the home network.

## Decision

### 1. One private door for phones: the mobile gateway

A new nginx in the cluster (the **gateway**) is the only entry for the app. It
ends TLS itself, inside the cluster, and asks every client for a certificate
issued by the server's own device authority (mutual TLS, TLS 1.3 only).

```
phone ══TLS 1.3, both sides prove who they are══▶ gateway (cluster) ──▶ API
            │ outside: the edge only forwards the encrypted bytes (TCP stream)
```

- **The app checks the server.** The QR code scanned at pairing carries the
  fingerprint of the server's authority. The app trusts that authority alone,
  not the phone's public ones. A proxy, a hostile Wi-Fi network or a wrongly
  issued public certificate fails the handshake: the app talks to the cluster
  or to nobody.
- **The server checks the phone.** Without an accepted certificate, a request
  stops at one question the gateway asks the API ("may this one pass?"). The edge has no key and sees no content.
- Two listeners: one for the home network, one for the edge. The second takes
  the real client address from the PROXY protocol, believed only from the
  edge's address.
- The gateway has its own load-balancer address with `externalTrafficPolicy:
  Local`, so it sees real client addresses. The shared ingress controller does
  not: with the `Cluster` policy the source may be a node's address, which
  would make both the internal check and the bans unreliable.

### 2. Pairing

1. On the internal address, an admin opens **Réglages › Appareils**, asks for a
   new phone and types a fresh TOTP code. The page shows a QR code: gateway
   addresses, authority fingerprint and a 256-bit secret, single use, 10 minutes.
2. The app scans it and creates two P-256 keys in the Android Keystore. They
   never leave the phone. It sends the public keys with proof of the secret.
   This enrolment route is the only one open without a certificate. It exists
   only while a pairing is open, and only on the home-network listener.
3. The phone and the page show the same 6-digit number, computed from the
   secret and the phone's keys. The admin compares them and accepts with
   another TOTP code. Only then does the server sign the phone's certificate.
4. Refusing, waiting 10 minutes, or three wrong proofs closes the pairing.

`POST /api/auth/token` and `/refresh` are removed: they would be a way around
the acceptance.

### 3. "Internal" is checked by the server

Opening and accepting a pairing need all of these; any doubt refuses:

- the request came through the gateway's internal web listener, not through the
  ingress controller. The internal name must therefore resolve to the gateway's
  address. The gateway proves itself to the API with a secret that only the two
  hold, because the cluster's network does not filter traffic between pods; a
  header sent by a client is overwritten;
- the host name is exactly the configured internal one, and `Origin` matches;
- no address in the connection chain is the edge proxy's, and the client is in
  the configured home networks. The host name alone is not enough: anyone can
  send `Host: <internal name>` to the public address;
- an admin session, plus a TOTP code typed for this action and never reused.

With no internal host or network configured, pairing stays closed.

### 4. Daily use

- The certificate key identifies the phone. The second key needs a fingerprint
  or face (class 3 biometrics) for each unlock: it signs a one-time challenge
  and the API returns a 15-minute access token, valid only with that phone's
  certificate. Nothing reusable is stored, and a lost reply costs a retry
  instead of the link, unlike rotating refresh tokens.
- The app tries the home address first, then the outside one.
- Certificates last one year and renew themselves on the phone. Revoking a
  phone in Réglages takes effect on its next request.
- `FLAG_SECURE`, no backup, no financial data written to disk, locked after two
  minutes in the background.

### 5. Bans and alerts

- The gateway asks the API before every request. The API counts, per address,
  calls without a certificate, unknown or revoked certificates, failed proofs
  and unlocks, and requests the app never makes. Failed web logins are recorded
  and notified too, but ban nobody: behind the ingress controller the address
  may be a cluster node's. The account lockout of ADR 0021 covers them.
- 3 attempts in 10 minutes ban the address for 1 hour, then 1 day, then 30
  days. A banned address gets a closed connection.
- An accepted phone is never blocked by an address ban: mobile networks share
  addresses. The edge, the cluster and the home networks are never banned, but
  attempts from them still raise an alert.
- Alerts: a notification on paired phones (checked every 15 minutes through the
  certificate, no Google service, no amounts), Accueil › À faire, and Web Push
  where it works. **Réglages › Sécurité** lists attempts and bans, with Lever.
- An accepted phone gets a short list of read routes (`auth/mobile_door.py`):
  login, users, settings, imports and exports do not exist on its door.
- No jail runs on the edge host: it only sees encrypted bytes and cannot tell a
  refused client from a phone. The API logs one fixed-format line per attempt.

### 6. The app

Kotlin and Jetpack Compose in `app/android/`, Océan look. First version, read
only: net worth, accounts, movements, placements, à faire, security alerts.
Changes stay on the web. The APK is built and signed in CI and installed by
hand; Android's developer verification does not cover direct installs yet, and
Google documents a free account for up to 50 personal devices.

## Alternatives considered

- **Through the edge with Let's Encrypt (ADR 0021):** simplest, but the edge
  reads everything and the login page is open to the internet. Rejected.
- **Home network or VPN only:** the smallest surface; kept as an option, by not
  opening the edge port. The app and the pairing are identical.
- **Request signatures inside ordinary HTTPS:** a home-made protocol. Rejected.
- **A web page in an app shell:** no hardware keys for the connection. Rejected.
- **Firebase notifications:** tells Google when alerts happen. Rejected.

## Consequences

- The web pages no longer need to be reachable from the internet.
- The edge needs one TCP port forwarded, with no certificate to renew for it.
- Losing the device authority key means pairing the phones again: it joins the
  keys to back up.

## Risks

- The internal page is plain HTTP: someone able to intercept traffic on the home
  network could steal a session and a code in flight and accept their own phone.
  HTTPS on that page closes this; it was proposed to the owner.
- A wrong edge setting hides real addresses: the listener refuses connections
  without the PROXY protocol instead of blaming the edge.
- A stolen, unlocked phone still needs the owner's biometrics; revoke it in
  Réglages.
- Whoever controls the cluster controls the app: out of scope.

## Migration or rollout plan

1. API: device authority, pairing, bans, alerts, contract, migration.
2. Gateway in the Helm chart, edge samples; the owner points the internal DNS
   name to the gateway's address.
3. Réglages › Appareils and Sécurité.
4. Android app, signed APK.
5. Security reviews and attack tests, then the outside port.

## Validation plan

- Attack tests against a real nginx: no certificate, a foreign one, a revoked
  one; pairing with a forged `Host`, forged forwarding headers and through the
  edge; replayed secret, challenge and TOTP; ban and expiry; relay in the middle.
- App tests: wrong authority refused, token useless without its certificate.
- Three separate reviews: design, code, running deployment.

## Related code

`app/backend/src/auth/`, `app/backend/src/api/auth.py`, `app/frontend/nginx.conf`,
`auth/gateway.py`, `auth/devices.py`, `auth/authority.py`, `services/intrusion.py`,
`deploy/helm/files/`, `docs/operations/android.md`, new `app/android/`.

## Related issues or pull requests

None yet.
