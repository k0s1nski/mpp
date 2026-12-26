# Edge nginx: exposing Mon Pti'Pécule outside the private network

> The Android app does not need this page: it uses an encrypted tunnel to the cluster
> ([android.md](android.md)). Publishing the web pages as below is optional, and safer left out.

ADR 0021. The app runs in plain HTTP on the private network (Compose or Helm),
unless you give it HTTPS there too ([internal-https.md](internal-https.md)).
An nginx on the edge of that network, owned by you, is the only thing reachable
from the internet: it terminates TLS with a Let's Encrypt certificate and
forwards to the internal frontend.

```
internet ──HTTPS──▶ edge nginx ──HTTP──▶ frontend nginx :8080 ──▶ API :8000
```

Do this only once authentication is deployed and the owner account exists (the **Premier lancement** screen, or `make compose-setup-admin`): until then the first-start screen is open to whoever reaches the app.

## Files

Copy both files from the end of this page.

| File | Goes to | Role |
|---|---|---|
| `mpp.conf` | `/etc/nginx/conf.d/mpp.conf` | HTTP→HTTPS redirect, ACME challenge, TLS, HSTS, rate limit on login, API description hidden, proxy to the frontend |
| `mpp-proxy.inc` | `/etc/nginx/conf.d/mpp-proxy.inc` | Proxy headers (`X-Forwarded-Proto https`, client address); not loaded on its own (`.inc`) |

## Steps

1. Replace `mpp.example.com` with your domain and, in `upstream mpp_frontend`,
   the address of the internal frontend. With Helm it is the ingress controller's
   address, and `ingress.host` must be your domain because nginx forwards that
   host name. With Compose it is `127.0.0.1:8080`; if nginx runs on another
   machine, publish the frontend on the LAN address instead and firewall it from
   everything but the edge.
2. Get the certificate:
   `certbot certonly --webroot -w /var/www/certbot -d mpp.example.com`
   (serve the port-80 block first, without the 443 block, the first time).
   certbot's timer renews it; add `--deploy-hook "systemctl reload nginx"`.
3. `nginx -t && systemctl reload nginx`.
4. Add `https://mpp.example.com` to the Helm value `config.extraTrustedOrigins`
   (or `TRUSTED_SETTINGS_ORIGINS` in Compose's `.env`) so the browser's `Origin`
   is accepted for changes, and keep `TRUSTED_PROXIES` covering the frontend.
5. Check from outside: `https://mpp.example.com` shows Connexion, the session
   cookie is `Secure`, and `https://mpp.example.com/openapi.json` is 404.

## What it enforces

- HTTPS only, HSTS one year (no `preload`, so you can still change your mind).
- 5 requests a minute per address on `login`,
  `invitations` and `totp` (burst 5), on top of the account lockout in the API
  (5 failures in 15 minutes).
- Uploads up to 10 MB (statement imports).
- `X-Forwarded-For` is set to the real client address, never passed through,
  so the address written in the login journal cannot be forged from outside.

The frontend nginx adds the browser security headers (CSP `default-src
'self'`, `frame-ancestors 'none'`, `Referrer-Policy: no-referrer`, `nosniff`)
for internal and external visitors alike.

Validate a change with `nginx -t` before reloading.

## `mpp.conf`

```nginx
# Edge nginx for Mon Pti'Pécule (ADR 0021): the only part reachable from the internet.
# TLS ends here (Let's Encrypt via certbot); the app stays plain HTTP on the private network.
# Replace mpp.example.com and the upstream address, then: nginx -t && systemctl reload nginx.

# Login, invitation and TOTP enrolment: 5 requests a minute per address.
limit_req_zone $binary_remote_addr zone=mpp_auth:10m rate=5r/m;
limit_req_status 429;

upstream mpp_frontend {
    # The internal frontend nginx (Compose publishes it on 127.0.0.1:8080 by default;
    # use the host's LAN address if the edge runs on another machine).
    server 127.0.0.1:8080;
    keepalive 16;
}

server {
    listen 80;
    listen [::]:80;
    server_name mpp.example.com;

    # certbot --webroot -w /var/www/certbot -d mpp.example.com
    location /.well-known/acme-challenge/ {
        root /var/www/certbot;
    }

    location / {
        return 301 https://$host$request_uri;
    }
}

server {
    listen 443 ssl;
    listen [::]:443 ssl;
    http2 on;
    server_name mpp.example.com;

    ssl_certificate /etc/letsencrypt/live/mpp.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/mpp.example.com/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_prefer_server_ciphers off;
    ssl_session_cache shared:mpp_tls:10m;
    ssl_session_timeout 1d;
    ssl_session_tickets off;

    add_header Strict-Transport-Security "max-age=31536000" always;

    client_max_body_size 10m;  # statement imports (ADR 0020)
    server_tokens off;

    # The API description is not published outside.
    location ~ ^/(api/docs|api/redoc|api/openapi\.json|docs|redoc|openapi\.json) {
        return 404;
    }

    location ~ ^/api/auth/(login|invitations|totp) {
        limit_req zone=mpp_auth burst=5 nodelay;
        proxy_pass http://mpp_frontend;
        include /etc/nginx/conf.d/mpp-proxy.inc;
    }

    location / {
        proxy_pass http://mpp_frontend;
        include /etc/nginx/conf.d/mpp-proxy.inc;
    }
}
```

## `mpp-proxy.inc`

```nginx
# Shared proxy settings for mpp.conf. The API trusts these headers from its proxies
# (TRUSTED_PROXIES): set them here, never pass the client's own values through.
proxy_http_version 1.1;
proxy_set_header Connection "";
proxy_set_header Host $host;
proxy_set_header X-Real-IP $remote_addr;
proxy_set_header X-Forwarded-For $remote_addr;
proxy_set_header X-Forwarded-Proto https;
proxy_set_header X-Forwarded-Host $host;
proxy_read_timeout 120s;
```
