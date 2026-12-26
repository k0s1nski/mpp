# Android app: gateway, linking a phone, outside access

ADR 0031. Phones do not use the web address. They connect to a **gateway** in the
cluster, with certificates checked on both sides, and a phone is accepted only
from the internal web address.

```
phone at home ───────────────TLS 1.3, both certificates──▶ gateway :8443 ─┐
phone outside ──▶ edge :8444 (forwards bytes, no key) ──▶ gateway :8444 ─┼▶ API
your computer ──▶ https://<internal name> ──────────────▶ gateway :443  ─┘
```

## 1. Turn the gateway on

First give the cluster its authority ([internal-https.md](internal-https.md), steps 1 and 2):
the internal page is HTTPS. The gateway takes a new load-balancer address, because a shared ingress controller may
hide the real client address (`externalTrafficPolicy: Cluster`). Example values:

```yaml
mobile:
  enabled: true
  consoleHost: mpp.home.lan               # the internal name of the app
  homeNetworks: ["192.168.1.0/24"]        # your computers and phones
  edgeAddresses: []                       # your internet proxy; empty = no outside access
  urls: ["https://192.168.1.242:8443"]    # what the app calls, home first
  service:
    loadBalancerIP: 192.168.1.242         # a free address of your load balancer's pool
```

1. `helm upgrade` with these values (keep them in a values file).
2. Point the DNS record of `consoleHost` to the gateway's address:
   `kubectl -n mpp get svc mpp-trading-back-gateway`.
3. Trust the authority on your computer ([internal-https.md](internal-https.md), step 4).
4. Open `https://<consoleHost>`: Réglages › Compte › Sécurité shows **Ajouter un
   téléphone**. Through any other address it says where to go instead.
5. Set `ingress.enabled=false` once the name points to the gateway, so that only one
   way in remains.

The chart creates the Secret `<release>-trading-back-mobile` once and keeps it.
Back it up with the other keys: without it, every phone must be linked again.

## 2. Install the app

Android 12 or later, with a fingerprint or face set up.

1. On the phone, open the latest **Android** release of the GitHub repository and download the
   `.apk`. Android asks once to allow the browser to install applications; take that right back after.
2. Compare the certificate printed in the release notes with the one you wrote down when you
   created the signing key (below). On a computer, `gh attestation verify pecule-<version>.apk
   --repo k0s1nski/mpp` also proves which commit it was built from.
3. Update by installing the next release over it. Android refuses an update signed by another key.

The APK holds no secret and no address: it is useless until your server accepts the phone.

### Signing key

Once, by the owner, on their own computer:

```sh
app/android/make-keystore.sh ~/pecule-key      # writes down nothing secret on screen
```

Write down the fingerprint it prints, and copy the folder to a safe place offline: without
the key, the next version means uninstalling the app and linking the phone again. Then give the
key to the release workflow. On GitHub, Settings › Environments › **android-release**: limit it to
the branch `main`, add yourself as required reviewer if you want to approve each release, and add
two environment secrets:

| Secret | Value |
|---|---|
| `ANDROID_KEYSTORE` | output of `base64 -w0 ~/pecule-key/pecule-signing.p12` |
| `ANDROID_KEYSTORE_PASSWORD` | content of `~/pecule-key/pecule-signing.password` |

Whoever holds this key can sign an app that your phone takes for an update, but still has to
get you to install it. The server does not trust the key: it only trusts phones you accepted.

`.github/workflows/android.yml` tests the app on virtual phones, then signs and publishes it on
each change merged to `main`. Without the secrets it says so and publishes nothing.

## 3. Link a phone

On the home Wi-Fi: **Ajouter un téléphone**, type a code, scan the QR code with the
app, check that both screens show the same number, then accept with the **next** code
(a code never serves twice). The QR code serves once and lasts ten minutes.

## 4. Outside access

Add the edge proxy's address to `mobile.edgeAddresses` and the public address to
`mobile.urls` (for example `https://mpp.example.com:8444`), upgrade, then link the
phone again if it was linked before (the addresses come from the QR code).

On the edge nginx, at the top level of `nginx.conf` (beside `http {}`, not in it):

```nginx
stream {
    limit_conn_zone $binary_remote_addr zone=mpp_stream:10m;
    log_format mpp_stream '$remote_addr [$time_iso8601] $status $bytes_sent';

    server {
        listen 8444;
        proxy_pass 192.168.1.242:8444;   # the gateway's address
        proxy_protocol on;               # tells the gateway who is calling
        proxy_connect_timeout 5s;
        proxy_timeout 2m;
        limit_conn mpp_stream 20;
        access_log /var/log/nginx/mpp-stream.log mpp_stream;
    }
}
```

There is no certificate to install there: the edge cannot read the traffic. Forward
port 8444 of the router to the edge. Never forward port 80, 443 or 8443 of the gateway.

Check from outside, without a certificate; the connection must close with no answer,
and the attempt must appear in Réglages:

```sh
curl -vk https://mpp.example.com:8444/api/v1/auth/me     # empty reply
```

Three attempts in ten minutes ban your address for an hour (**Lever** ends it).

## 5. Attempts, bans and alerts

Réglages › Compte › **Tentatives d'accès** lists refused attempts and bans. Alerts go
to the paired phones, Accueil › À faire, and Web Push where the browser has it.

| Refused | What it means |
|---|---|
| Connexion sans téléphone accepté | a scan, or a phone that was never linked |
| Certificat étranger ou périmé | a certificate from another authority, or expired |
| Téléphone révoqué | a phone you removed is still trying |
| Faux appairage, Déverrouillage refusé | wrong proof during pairing or unlock |
| Demande interdite à l'application | an accepted phone asked for something the app never asks |
| Appairage tenté hors de l'adresse interne | someone signed in as you elsewhere: change your password |
| Connexion web refusée | wrong password or code on the web page |

A ban closes the connection right after the TLS handshake. The home networks, the edge
and the ingress controller's addresses are never banned, since that would lock you out;
failed web logins lock the account instead (five in 15 minutes).

The API logs one line per attempt, for an outside tool:
`intrusion kind=no_certificate zone=edge address=203.0.113.7 banned=true`.

## 6. A lost phone

Réglages › Compte › Sécurité › **Révoquer**. It is out at its next request.

## Limits to know

- `mobile.tls.enabled=false` puts the internal page back on plain HTTP: someone on your home
  network able to intercept traffic could then steal a session or a code and accept their own
  phone. Keep it on.
- Whoever controls the cluster controls the data and the authorities.
