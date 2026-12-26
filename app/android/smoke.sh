#!/usr/bin/env bash
# Starts the release APK on the connected virtual phone: shrinking can break what the debug build does well.
set -euo pipefail
cd "$(dirname "$0")"
package=io.github.k0s1nski.pecule
tools=$(find "$ANDROID_HOME/build-tools" -mindepth 1 -maxdepth 1 | sort -V | tail -1)
folder=$(mktemp -d)
trap 'rm -rf "$folder"' EXIT

./gradlew --console=plain :app:assembleRelease
# A key for this run only; the real one is used by .github/workflows/android.yml.
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -noenc -days 2 -subj /CN=smoke \
    -keyout "$folder/key.pem" -out "$folder/cert.pem" 2>/dev/null
openssl pkcs8 -topk8 -nocrypt -in "$folder/key.pem" -outform DER -out "$folder/key.pk8"
"$tools/apksigner" sign --key "$folder/key.pk8" --cert "$folder/cert.pem" --out "$folder/app.apk" \
    app/build/outputs/apk/release/app-release-unsigned.apk

adb logcat -b crash -c
adb install -r "$folder/app.apk"
adb shell am start -W -n "$package/.MainActivity"
sleep 10
adb logcat -b crash -d
adb shell pidof "$package" || { echo "The release build does not stay open."; exit 1; }
adb uninstall "$package"
