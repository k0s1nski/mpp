# HTTPS on the internal network

ADR 0032. cert-manager makes the certificates, an authority of your own signs them, and
your devices trust that authority. Replace `home.lan` with your internal domain.

## 1. Install cert-manager

Once per cluster, as its own release:

```sh
helm list -A --all | grep cert-manager      # nothing must be left of an earlier attempt
helm install cert-manager oci://quay.io/jetstack/charts/cert-manager --version v1.22.0 \
  -n cert-manager --create-namespace --set crds.enabled=true --wait
```

## 2. Create the authority

```sh
helm install internal-authority deploy/authority -n cert-manager --set domain=home.lan
kubectl get clusterissuer internal-authority      # READY=True
```

It can only sign names of that domain: devices refuse anything else.
Do not change `domain` later: it would be a different authority for your devices.

Keep a copy of its key somewhere safe and offline. Losing it means step 4 again on every device:

```sh
umask 077; kubectl -n cert-manager get secret internal-authority -o yaml > authority-backup.yaml
```

## 3. Turn HTTPS on

With the gateway of the Android app ([android.md](android.md)) there is nothing to do:
`mobile.tls` is on by default. With an ingress:

```sh
helm upgrade mpp deploy/helm -n mpp --reset-then-reuse-values \
  --set ingress.tls.enabled=true --set ingress.tls.clusterIssuer=internal-authority
kubectl -n mpp get certificate      # READY=True
```

The application then accepts changes only from the `https://` address. Plain HTTP redirects to
it and only gives the authority's certificate. The pages rely on the `X-Forwarded-Proto` header,
which Traefik and ingress-nginx set themselves.

## 4. Trust the authority on your devices

Read its fingerprint **from the cluster**, not from the page:

```sh
kubectl -n cert-manager get secret internal-authority -o jsonpath='{.data.tls\.crt}' \
  | base64 -d | openssl x509 -noout -fingerprint -sha256
```

On each device, open `http://mpp.home.lan/autorite.crt`, check that the certificate shows the
**same SHA-256 fingerprint**, then install it. If they differ, do not install it: someone
replaced the file on the way.

| Device | Where |
|---|---|
| Android | Settings › Security › Encryption & credentials › Install a certificate › **CA certificate** |
| iPhone, iPad | Open the file in Safari, Settings › General › VPN & Device Management › install; then General › About › **Certificate Trust Settings** › turn it on |
| macOS | Keychain Access › System › import; open it › Trust › Always Trust |
| Windows | Open the file › Install Certificate › Local Machine › **Trusted Root Certification Authorities** |
| Debian, Ubuntu | `sudo cp autorite.crt /usr/local/share/ca-certificates/ && sudo update-ca-certificates` |
| Fedora, Arch | `sudo trust anchor autorite.crt` |
| Firefox | Settings › Privacy & Security › View Certificates › Authorities › Import, if it does not follow the system |
| Chrome on Linux | `chrome://certificate-manager` › Custom › Trusted certificates › Import |

Android then says that the network may be monitored: that is its message for any authority
you add. The Mon Pti'Pécule app does not need this certificate, it brings its own.

Never install it on a device that is not yours, and never send anyone `tls.key`.

## Renewal

Nothing to do. cert-manager renews the certificates, and the gateway takes the new one within
minutes without a restart. The authority lasts ten years and keeps its key.
