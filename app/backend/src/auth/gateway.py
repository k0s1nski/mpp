"""Which door a request came through (ADR 0031).

The mobile gateway has three listeners and names the one used in ``X-Mpp-Zone``:

- ``console``: the internal web address, the only place where a phone is accepted;
- ``lan`` and ``edge``: the phones' door, mutual TLS, at home and from outside.

Those headers count only with the secret shared by the gateway and the API.
Anything else (the ingress controller, another pod) is the ``web`` zone, which
can neither accept a phone nor use a phone's token.
"""

from __future__ import annotations

import base64
import hashlib
import ipaddress
import secrets
from dataclasses import dataclass
from urllib.parse import unquote, urlparse

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from starlette.requests import HTTPConnection

import config

MOBILE_ZONES = ("lan", "edge")
ZONES = ("console", *MOBILE_ZONES)


@dataclass(frozen=True)
class Door:
    zone: str
    address: str | None
    # SHA-256 of the key in a certificate that nginx verified against the phones' authority, else None.
    key_hash: str | None = None
    certificate_presented: bool = False


def parse_address(value: str | None):
    try:
        address = ipaddress.ip_address((value or "").strip())
    except ValueError:
        return None
    return getattr(address, "ipv4_mapped", None) or address


def in_networks(value: str | None, networks: tuple[str, ...]) -> bool:
    address = parse_address(value)
    if address is None:
        return False
    for network in networks:
        try:
            parsed = ipaddress.ip_network(network, strict=False)
        except ValueError:
            continue  # a mistyped network never widens access
        if address.version == parsed.version and address in parsed:
            return True
    return False


def from_gateway(request: HTTPConnection) -> bool:
    given = request.headers.get("x-mpp-gateway", "")
    return bool(config.GATEWAY_SECRET) and secrets.compare_digest(given.encode(), config.GATEWAY_SECRET.encode())


def key_hash_of(spki: bytes) -> str:
    return hashlib.sha256(spki).hexdigest()


def _certificate_key_hash(escaped_pem: str) -> str | None:
    try:
        certificate = x509.load_pem_x509_certificate(unquote(escaped_pem).encode("ascii"))
        return key_hash_of(certificate.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo))
    except (ValueError, UnicodeEncodeError):
        return None


def door(request: HTTPConnection) -> Door:
    """The zone, client address and verified phone key of ``request``."""
    zone = request.headers.get("x-mpp-zone", "")
    if not from_gateway(request) or zone not in ZONES:
        return Door("web", request.client.host if request.client else None)
    address = parse_address(request.headers.get("x-mpp-client-address"))
    text = str(address) if address else None
    if zone not in MOBILE_ZONES:
        return Door(zone, text)
    verified = request.headers.get("x-mpp-client-verify", "NONE")
    key_hash = _certificate_key_hash(request.headers.get("x-mpp-client-cert", "")) if verified == "SUCCESS" else None
    return Door(zone, text, key_hash, certificate_presented=verified != "NONE")


def console_configured() -> bool:
    return bool(config.GATEWAY_SECRET and config.CONSOLE_HOSTS and config.HOME_NETWORKS)


def console_refusal(request: HTTPConnection) -> str | None:
    """Why ``request`` is not on the internal address; None when it is. Any doubt refuses.

    The host name proves nothing alone: anyone can send it to the public address.
    """
    if not console_configured():
        return "not_configured"
    here = door(request)
    if here.zone != "console":
        return "not_console"
    # What the client itself sent before the gateway rewrote it: a relay adds these, a browser never does.
    if request.headers.get("x-mpp-received-forwarding", ""):
        return "relayed"
    if in_networks(here.address, config.EDGE_ADDRESSES) or not in_networks(here.address, config.HOME_NETWORKS):
        return "not_home"
    host = request.headers.get("host", "").lower()
    if host not in {item.lower() for item in config.CONSOLE_HOSTS}:
        return "wrong_host"
    if request.method not in ("GET", "HEAD") and urlparse(request.headers.get("origin", "")).netloc.lower() != host:
        return "wrong_origin"
    return None


def decode_key(text: str) -> bytes:
    """Base64 SubjectPublicKeyInfo of a P-256 key; ValueError for anything else."""
    from cryptography.hazmat.primitives.asymmetric import ec

    raw = base64.b64decode(text, validate=True)
    key = serialization.load_der_public_key(raw)
    if not isinstance(key, ec.EllipticCurvePublicKey) or not isinstance(key.curve, ec.SECP256R1):
        raise ValueError("P-256 key expected")
    canonical = key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    if canonical != raw:
        raise ValueError("Canonical key encoding expected")
    return raw
