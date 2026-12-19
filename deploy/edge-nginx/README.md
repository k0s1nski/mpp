# Edge nginx: exposing Mon Pti'Pécule outside the private network

ADR 0021. The app runs in plain HTTP on the private network (Compose or Helm).
An nginx on the edge of that network, owned by you, is the only thing reachable
from the internet: it terminates TLS with a Let's Encrypt certificate and
forwards to the internal frontend.

```
internet ──HTTPS──▶ edge nginx (this folder) ──HTTP──▶ frontend nginx :8080 ──▶ API :8000
```

Do this only once authentication is deployed and the owner account exists (the **Premier lancement** screen, or `make compose-setup-admin`): until then the first-start screen is open to whoever reaches the app.

## Files

| File | Goes to | Role |
|---|---|---|
| `mpp.conf` | `/etc/nginx/conf.d/mpp.conf` | HTTP→HTTPS redirect, ACME challenge, TLS, HSTS, rate limit on login, API description hidden, proxy to the frontend |
| `mpp-proxy.inc` | `/etc/nginx/conf.d/mpp-proxy.inc` | Proxy headers (`X-Forwarded-Proto https`, client address); not loaded on its own (`.inc`) |

## Steps

1. Replace `mpp.example.com` with your domain and, in `upstream mpp_frontend`,
   the address of the internal frontend (Compose publishes it on
   `127.0.0.1:8080`; if nginx runs on another machine, publish the frontend on
   the LAN address instead and firewall it from everything but the edge).
2. Get the certificate:
   `certbot certonly --webroot -w /var/www/certbot -d mpp.example.com`
   (serve the port-80 block first, without the 443 block, the first time).
   certbot's timer renews it; add `--deploy-hook "systemctl reload nginx"`.
3. `nginx -t && systemctl reload nginx`.
4. In the app's `.env` (or Helm values), set
   `TRUSTED_SETTINGS_ORIGINS=https://mpp.example.com` so the browser's `Origin`
   is accepted for changes, and keep `TRUSTED_PROXIES` covering the frontend.
5. Check from outside: `https://mpp.example.com` shows Connexion, the session
   cookie is `Secure`, and `https://mpp.example.com/openapi.json` is 404.

## What it enforces

- HTTPS only, HSTS one year (no `preload`, so you can still change your mind).
- 5 requests a minute per address on `login`, `token`, `refresh`,
  `invitations` and `totp` (burst 5), on top of the account lockout in the API
  (5 failures in 15 minutes).
- Uploads up to 10 MB (statement imports).
- `X-Forwarded-For` is set to the real client address, never passed through,
  so the address written in the login journal cannot be forged from outside.

The frontend nginx adds the browser security headers (CSP `default-src
'self'`, `frame-ancestors 'none'`, `Referrer-Policy: no-referrer`, `nosniff`)
for internal and external visitors alike.

Validate a change locally (dummy certificate in `/tmp/le/live/mpp.example.com/`):

```
docker run --rm -v "$PWD/deploy/edge-nginx:/etc/nginx/conf.d:ro" -v /tmp/le:/etc/letsencrypt:ro nginx:stable nginx -t
```
