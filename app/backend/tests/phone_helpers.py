"""A fake phone and a fake gateway for the pairing tests (ADR 0031)."""

from __future__ import annotations

import base64
import datetime
import hashlib
import hmac
import json
from urllib.parse import quote

import pyotp
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from fastapi.testclient import TestClient

SECRET = "gateway-secret-for-tests"
CONSOLE = "mpp.home.lan"
HOME = "192.168.1.50"
EDGE = "192.168.1.9"
OUTSIDE = "203.0.113.7"


def make_authority(folder, name: str):
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now = datetime.datetime.now(datetime.timezone.utc)
    certificate = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key())
                   .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
                   .not_valid_after(now + datetime.timedelta(days=3650))
                   .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
                   .sign(key, hashes.SHA256()))
    (folder / f"{name}.crt").write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    (folder / f"{name}.key").write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    return key, certificate


def configure(monkeypatch, folder):
    import config

    make_authority(folder, "device")
    make_authority(folder, "server")
    for name, value in {
        "GATEWAY_SECRET": SECRET, "CONSOLE_HOSTS": (CONSOLE,), "HOME_NETWORKS": ("192.168.1.0/24",),
        "EDGE_ADDRESSES": (EDGE,), "MOBILE_URLS": ("https://192.168.1.242:8443",),
        "DEVICE_CA_CERT_FILE": str(folder / "device.crt"), "DEVICE_CA_KEY_FILE": str(folder / "device.key"),
        "SERVER_CA_CERT_FILE": str(folder / "server.crt"),
    }.items():
        monkeypatch.setattr(config, name, value)
    import api.settings

    monkeypatch.setattr(api.settings, "TRUSTED_SETTINGS_ORIGINS", (f"http://{CONSOLE}", f"https://{CONSOLE}", "http://testserver"))


def through(zone: str, address: str, **extra) -> dict[str, str]:
    return {"X-Mpp-Gateway": SECRET, "X-Mpp-Zone": zone, "X-Mpp-Client-Address": address, **extra}


def console(app, address: str = HOME, host: str = CONSOLE, **extra) -> TestClient:
    return TestClient(app, base_url=f"http://{host}", headers={
        **through("console", address), "Origin": f"http://{host}", **extra})


def pack(label: str, *parts: bytes) -> bytes:
    return b"".join(len(part).to_bytes(4, "big") + part for part in (label.encode(), *parts))


def b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode()


class Phone:
    def __init__(self, app, name: str = "Pixel 9"):
        self.app, self.name = app, name
        self.transport = ec.generate_private_key(ec.SECP256R1())
        self.unlocker = ec.generate_private_key(ec.SECP256R1())
        self.certificate: str | None = None
        self.token: str | None = None

    @staticmethod
    def spki(key) -> bytes:
        return key.public_key().public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)

    @staticmethod
    def sign(key, message: bytes) -> str:
        return b64(key.sign(message, ec.ECDSA(hashes.SHA256())))

    def client(self, zone: str = "lan", address: str = HOME, certificate: str | None = None, verify: str = "SUCCESS"):
        certificate = certificate or self.certificate
        headers = through(zone, address)
        headers |= ({"X-Mpp-Client-Verify": verify, "X-Mpp-Client-Cert": quote(certificate)} if certificate
                    else {"X-Mpp-Client-Verify": "NONE"})
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return TestClient(self.app, headers=headers)

    def scan(self, qr: str) -> None:
        self.qr = json.loads(qr)
        self.secret = base64.urlsafe_b64decode(self.qr["secret"])

    def _mac(self, message: bytes) -> bytes:
        return hmac.new(self.secret, message, hashlib.sha256).digest()

    def transcript(self) -> bytes:
        return pack("mpp-enrol-v1", self.qr["id"].encode(), self.name.encode(), self.spki(self.transport),
                    self.spki(self.unlocker))

    def enrolment(self) -> dict:
        message = self.transcript()
        return {"pairing_id": self.qr["id"], "device_name": self.name, "transport_key": b64(self.spki(self.transport)),
                "unlock_key": b64(self.spki(self.unlocker)), "proof": b64(self._mac(message)),
                "transport_signature": self.sign(self.transport, message),
                "unlock_signature": self.sign(self.unlocker, message)}

    def code(self) -> str:
        digest = self._mac(pack("mpp-compare-v1", self.transcript()))
        return f"{int.from_bytes(digest[:8], 'big') % 1_000_000:06d}"

    def enrol(self, **changes):
        return self.client().post("/api/v1/pairing/enrol", json={**self.enrolment(), **changes})

    def collect(self):
        proof = b64(self._mac(pack("mpp-collect-v1", self.qr["id"].encode())))
        response = self.client().post("/api/v1/pairing/collect", json={"pairing_id": self.qr["id"], "proof": proof})
        if response.status_code == 200:
            self.certificate = response.json()["certificate"]
        return response

    def answer(self, challenge: dict, key=None) -> dict:
        message = pack("mpp-unlock-v1", str(challenge["device_id"]).encode(), challenge["challenge"].encode())
        return {"challenge": challenge["challenge"], "signature": self.sign(key or self.unlocker, message)}

    def unlock(self, zone: str = "lan", address: str = HOME):
        client = self.client(zone, address)
        response = client.post("/api/v1/device/unlock", json=self.answer(client.post("/api/v1/device/challenge").json()))
        if response.status_code == 200:
            self.token = response.json()["access_token"]
        return response


class Codes:
    """Fresh TOTP codes: each call moves the frozen clock one step, as the owner waits for the next one."""

    def __init__(self, secret: str, frozen: dict):
        self.totp, self.frozen = pyotp.TOTP(secret), frozen

    def __call__(self) -> dict[str, str]:
        self.frozen["now"] += datetime.timedelta(seconds=30)
        return {"X-TOTP-Code": self.totp.at(self.frozen["now"])}


def pair(app, web: TestClient, codes: Codes, name: str = "Pixel 9") -> Phone:
    """The whole pairing, as the owner does it."""
    opened = web.post("/api/pairing", headers=codes())
    assert opened.status_code == 201, opened.text
    phone = Phone(app, name)
    phone.scan(opened.json()["qr"])
    assert phone.enrol().status_code == 200
    shown = web.get(f"/api/pairing/{phone.qr['id']}").json()
    assert shown["code"] == phone.code() and shown["device_name"] == name
    accepted = web.post(f"/api/pairing/{phone.qr['id']}/accept", json={"code": shown["code"]}, headers=codes())
    assert accepted.status_code == 200, accepted.text
    phone.device_id = accepted.json()["device_id"]
    assert phone.collect().json()["state"] == "accepted"
    return phone
