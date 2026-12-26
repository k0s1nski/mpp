"""The server's own certificate authority for phones (ADR 0031).

It signs one kind of certificate: client authentication for one phone key. The
gateway accepts nothing else, and no public authority can issue one.
"""

from __future__ import annotations

import datetime
import hashlib
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

import config

CERTIFICATE_LIFETIME = datetime.timedelta(days=365)
RENEW_BEFORE = datetime.timedelta(days=60)


class AuthorityError(RuntimeError):
    """The authority's files are missing or unusable. Never contains key material."""


def _read(path: str) -> bytes:
    if not path:
        raise AuthorityError("The device authority is not configured.")
    resolved = Path(path)
    try:
        return (resolved if resolved.is_absolute() else config.REPOSITORY_ROOT / resolved).read_bytes()
    except OSError:
        raise AuthorityError("A device authority file cannot be read.") from None


def _load():
    try:
        certificate = x509.load_pem_x509_certificate(_read(config.DEVICE_CA_CERT_FILE))
        key = serialization.load_pem_private_key(_read(config.DEVICE_CA_KEY_FILE), password=None)
    except ValueError:
        raise AuthorityError("The device authority files are not valid PEM.") from None
    if not isinstance(key, (ec.EllipticCurvePrivateKey, rsa.RSAPrivateKey)):
        raise AuthorityError("The device authority key must be EC or RSA.")
    if key.public_key() != certificate.public_key():
        raise AuthorityError("The device authority key and certificate do not match.")
    return certificate, key


def server_fingerprint() -> str:
    """SHA-256 of the authority that signed the gateway's certificate: the only one the app trusts."""
    try:
        certificate = x509.load_pem_x509_certificate(_read(config.SERVER_CA_CERT_FILE))
    except ValueError:
        raise AuthorityError("The server authority file is not valid PEM.") from None
    return hashlib.sha256(certificate.public_bytes(serialization.Encoding.DER)).hexdigest()


def check() -> None:
    """Raise ``AuthorityError`` unless phones can be paired."""
    _load()
    server_fingerprint()


def sign(transport_key: bytes, device_id: int, now: datetime.datetime) -> tuple[str, datetime.datetime]:
    """A client certificate (PEM) for a phone's connection key, and its end date."""
    issuer, key = _load()
    expires = min(now + CERTIFICATE_LIFETIME, issuer.not_valid_after_utc)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"mpp-device-{device_id}")]))
        .issuer_name(issuer.subject)
        .public_key(serialization.load_der_public_key(transport_key))
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(expires)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=False, key_encipherment=False,
                                     data_encipherment=False, key_agreement=False, key_cert_sign=False,
                                     crl_sign=False, encipher_only=False, decipher_only=False), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CLIENT_AUTH]), critical=True)
        .sign(key, hashes.SHA256())
    )
    return certificate.public_bytes(serialization.Encoding.PEM).decode("ascii"), expires
