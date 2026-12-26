#!/usr/bin/env bash
# Creates the key that signs the Android app, once, on the owner's computer (docs/operations/android.md).
# Android installs an update only if the same key signed it: losing the file means uninstalling the app and
# linking the phone again. Nothing secret is printed.
set -euo pipefail
umask 077
folder="${1:?folder to keep the key in, outside the repository}"
keystore="$folder/pecule-signing.p12"
password="$folder/pecule-signing.password"
[ ! -e "$keystore" ] || { echo "$keystore already exists: keep it."; exit 1; }
mkdir -p "$folder"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT

openssl rand -hex 32 > "$password"
openssl req -x509 -newkey rsa:4096 -sha256 -days 10950 -subj "/CN=Mon Pti'Pecule" \
    -noenc -keyout "$work/key.pem" -out "$work/cert.pem" 2>/dev/null
openssl pkcs12 -export -name pecule -inkey "$work/key.pem" -in "$work/cert.pem" \
    -out "$work/keystore.p12" -passout "file:$password"
mv "$work/keystore.p12" "$keystore"
echo "Key and password are in $folder. Copy that folder somewhere safe."
echo "Fingerprint of the certificate, shown again on each release:"
openssl x509 -in "$work/cert.pem" -outform DER | sha256sum | cut -d ' ' -f 1
