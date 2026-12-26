"""Attacks on the real gateway: the chart's nginx configuration in front of the real API (ADR 0031)."""

from __future__ import annotations

import datetime
import http.client
import ipaddress
import json
import os
import re
import shutil
import signal
import socket
import ssl
import subprocess
import threading
import time
from pathlib import Path

import pyotp
import pytest
from auth_helpers import PASSWORD, login, make_user
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from phone_helpers import CONSOLE, OUTSIDE, SECRET, Codes, Phone, configure, make_authority

from models.auth import AddressWatch, DevicePairing, Intrusion

FILES = Path(__file__).resolve().parents[3] / "deploy" / "helm" / "files"
NGINX = shutil.which("nginx") or shutil.which("nginx", path="/usr/sbin")

if NGINX is None and os.getenv("CI"):
    raise RuntimeError("The gateway attack tests need nginx in CI.")
pytestmark = pytest.mark.skipif(NGINX is None, reason="nginx is not installed")


def _free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def web_authority(folder, domain: str):
    """What deploy/authority asks of cert-manager: an authority that may sign for one domain only (ADR 0032)."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"Autorité interne {domain}")])
    now = datetime.datetime.now(datetime.timezone.utc)
    certificate = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
                   .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
                   .not_valid_after(now + datetime.timedelta(days=3650))
                   .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
                   .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
                   .add_extension(x509.KeyUsage(key_cert_sign=True, crl_sign=True, digital_signature=False,
                                                content_commitment=False, key_encipherment=False, data_encipherment=False,
                                                key_agreement=False, encipher_only=False, decipher_only=False), critical=True)
                   .add_extension(x509.NameConstraints([x509.DNSName(domain)], [
                       x509.IPAddress(ipaddress.ip_network(every)) for every in ("0.0.0.0/0", "::/0")]), critical=True)
                   .sign(key, hashes.SHA256()))
    (folder / "web.crt").write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    return key, certificate


def web_certificate(folder, authority, name: x509.GeneralName) -> None:
    """The Secret that cert-manager writes for the gateway's internal address."""
    ca_key, ca = authority
    key = ec.generate_private_key(ec.SECP256R1())
    now = datetime.datetime.now(datetime.timezone.utc)
    certificate = (x509.CertificateBuilder().subject_name(x509.Name([])).issuer_name(ca.subject)
                   .public_key(key.public_key()).serial_number(x509.random_serial_number())
                   .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=90))
                   .add_extension(x509.SubjectAlternativeName([name]), critical=True)
                   .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
                   .sign(ca_key, hashes.SHA256()))
    (folder / "tls.crt").write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    (folder / "tls.key").write_bytes(key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))


def _server_certificate(folder, authority):
    ca_key, ca = authority
    key = ec.generate_private_key(ec.SECP256R1())
    now = datetime.datetime.now(datetime.timezone.utc)
    certificate = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "gw")]))
                   .issuer_name(ca.subject).public_key(key.public_key()).serial_number(x509.random_serial_number())
                   .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=30))
                   .add_extension(x509.SubjectAlternativeName([x509.DNSName("gateway.mpp.internal")]), critical=False)
                   .sign(ca_key, hashes.SHA256()))
    pem = serialization.Encoding.PEM
    (folder / "gateway.crt").write_bytes(certificate.public_bytes(pem) + ca.public_bytes(pem))
    (folder / "gateway.key").write_bytes(key.private_bytes(
        pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))


class Gateway:
    def __init__(self, folder: Path):
        self.folder = folder
        self.ports = {name: _free_port() for name in ("console", "plain", "lan", "edge", "api")}

    def client_context(self, phone: Phone | None = None, certificate: str | None = None, key=None) -> ssl.SSLContext:
        context = ssl.create_default_context(cafile=str(self.folder / "server.crt"))
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        context.verify_flags &= ~ssl.VERIFY_X509_STRICT
        if phone is not None or certificate:
            own = self.folder / f"client-{time.monotonic_ns()}.pem"
            key = key or phone.transport
            own.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                              serialization.NoEncryption())
                            + (certificate or phone.certificate).encode())
            context.load_cert_chain(own)
        return context

    def browser_context(self) -> ssl.SSLContext:
        """The owner's browser, on a device that trusts the internal authority."""
        context = ssl.create_default_context(cafile=str(self.folder / "web.crt"))
        context.minimum_version = ssl.TLSVersion.TLSv1_2
        return context

    def request(self, zone, method, path, body=None, *, context=None, headers=None, source=OUTSIDE, proxy=True):
        """One request on its own connection; (status, json), or (None, None) when the door is closed on us."""
        raw = socket.create_connection(("127.0.0.1", self.ports[zone]), timeout=10)
        try:
            if zone == "edge" and proxy:
                raw.sendall(f"PROXY TCP4 {source} 127.0.0.1 40000 {self.ports[zone]}\r\n".encode())
            if zone == "console":
                raw = self.browser_context().wrap_socket(raw, server_hostname=CONSOLE)
            elif zone != "plain":
                raw = (context or self.client_context()).wrap_socket(raw, server_hostname="gateway.mpp.internal")
            connection = http.client.HTTPConnection("gateway")
            connection.sock = raw
            payload = json.dumps(body) if body is not None else None
            connection.request(method, path, payload, {"Content-Type": "application/json", **(headers or {})})
            response = connection.getresponse()
            text = response.read()
            return response.status, json.loads(text) if text[:1] in (b"{", b"[") else None
        except (ssl.SSLError, ConnectionError, http.client.RemoteDisconnected):
            return None, None
        finally:
            raw.close()


@pytest.fixture
def gateway(app_db, monkeypatch, tmp_path):
    import config
    import main
    import uvicorn

    configure(monkeypatch, tmp_path)
    # Everything comes from loopback here: it plays the owner's home network and the edge proxy.
    monkeypatch.setattr(config, "HOME_NETWORKS", ("127.0.0.0/8",))
    monkeypatch.setattr(config, "EDGE_ADDRESSES", ("192.0.2.1",))
    gateway = Gateway(tmp_path)
    server_ca = (serialization.load_pem_private_key((tmp_path / "server.key").read_bytes(), None),
                 x509.load_pem_x509_certificate((tmp_path / "server.crt").read_bytes()))
    _server_certificate(tmp_path, server_ca)
    web_certificate(tmp_path, web_authority(tmp_path, "home.lan"), x509.DNSName(CONSOLE))
    (tmp_path / "device-ca.crt").write_bytes((tmp_path / "device.crt").read_bytes())
    (tmp_path / "gateway-secret.inc").write_text(f'proxy_set_header X-Mpp-Gateway "{SECRET}";\n')
    replacements = {"@BACKEND@": f"127.0.0.1:{gateway.ports['api']}", "@FRONTEND@": "127.0.0.1:9",
                    "@GATEWAY_DIR@": str(tmp_path), "@EDGE_ADDRESSES@": "set_real_ip_from 127.0.0.1;",
                    "@CONSOLE_HOST@": CONSOLE, "@CONSOLE_TLS_DIR@": str(tmp_path),
                    "listen 8080": f"listen 127.0.0.1:{gateway.ports['plain']}",
                    "listen 8081": f"listen 127.0.0.1:{gateway.ports['console']}",
                    "listen 8443": f"listen 127.0.0.1:{gateway.ports['lan']}",
                    "listen 8444": f"listen 127.0.0.1:{gateway.ports['edge']}",
                    "8443 lan": f"{gateway.ports['lan']} lan", "8444 edge": f"{gateway.ports['edge']} edge",
                    "/dev/stdout": str(tmp_path / "access.log")}
    for name in ("gateway.conf", "console.inc", "phones.inc", "phones-headers.inc"):
        text = re.sub(r"(?s)#HTTP_BEGIN.*#HTTP_END\n", "", (FILES / name).read_text())
        for old, new in replacements.items():
            text = text.replace(old, new)
        (tmp_path / name).write_text(text)
    temporary = " ".join(f"{kind}_temp_path {tmp_path}/{kind};" for kind in
                         ("client_body", "proxy", "fastcgi", "uwsgi", "scgi"))
    (tmp_path / "nginx.conf").write_text(
        f"daemon off; pid {tmp_path}/nginx.pid; error_log {tmp_path}/error.log; events {{}}\n"
        f"http {{ {temporary} include {tmp_path}/gateway.conf; }}\n")
    server = uvicorn.Server(uvicorn.Config(main.app, port=gateway.ports["api"], log_level="error", lifespan="off"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    process = subprocess.Popen([NGINX, "-p", str(tmp_path), "-c", str(tmp_path / "nginx.conf"),
                                "-e", str(tmp_path / "error.log")])
    try:
        for port in gateway.ports.values():
            for _ in range(100):
                try:
                    socket.create_connection(("127.0.0.1", port), timeout=1).close()
                    break
                except OSError:
                    assert process.poll() is None, (tmp_path / "error.log").read_text()
                    time.sleep(0.05)
        yield gateway
    finally:
        process.terminate()
        process.wait(10)
        server.should_exit = True
        thread.join(10)


@pytest.fixture
def linked(gateway, app_db, monkeypatch):
    """A phone linked through the real gateway, with the admin's console and codes."""
    import auth.clock as clock
    import main
    from fastapi.testclient import TestClient

    frozen = {"now": datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)}
    monkeypatch.setattr(clock, "now", lambda: frozen["now"])
    secret = make_user(app_db, "owner", now=frozen["now"])
    signed_in = TestClient(main.app)
    login(signed_in, "owner", secret, at=frozen["now"])
    codes = Codes(secret, frozen)
    page = {"Cookie": f"mpp_session={signed_in.cookies['mpp_session']}", "Host": CONSOLE, "Origin": f"https://{CONSOLE}"}

    status, opened = gateway.request("console", "POST", "/api/pairing", {}, headers={**page, **codes()})
    assert status == 201, opened
    phone = Phone(main.app)
    phone.scan(opened["qr"])
    assert gateway.request("lan", "POST", "/api/v1/pairing/enrol", phone.enrolment())[0] == 200
    status, _ = gateway.request("console", "POST", f"/api/pairing/{opened['id']}/accept", {"code": phone.code()},
                                headers={**page, **codes()})
    assert status == 200
    from phone_helpers import b64, pack

    proof = b64(phone._mac(pack("mpp-collect-v1", opened["id"].encode())))
    phone.certificate = gateway.request("lan", "POST", "/api/v1/pairing/collect",
                                        {"pairing_id": opened["id"], "proof": proof})[1]["certificate"]
    return phone, page, codes


def _unlock(gateway, phone, zone="edge"):
    context = gateway.client_context(phone)
    _, challenge = gateway.request(zone, "POST", "/api/v1/device/challenge", {}, context=context)
    status, answer = gateway.request(zone, "POST", "/api/v1/device/unlock", phone.answer(challenge), context=context)
    assert status == 200
    return context, {"Authorization": f"Bearer {answer['access_token']}"}


def _kinds(app_db):
    with app_db() as db:
        return {(row.kind, row.zone, row.address): row.count for row in db.query(Intrusion)}


def test_a_linked_phone_reads_through_the_edge(gateway, linked):
    phone, _, _ = linked
    context, bearer = _unlock(gateway, phone)
    assert gateway.request("edge", "GET", "/api/v1/auth/me", context=context, headers=bearer)[1]["username"] == "owner"
    # The same token without the phone's certificate: the door stays shut.
    assert gateway.request("edge", "GET", "/api/v1/auth/me", headers=bearer) == (None, None)


def test_strangers_get_a_closed_connection_and_a_ban(gateway, app_db, monkeypatch):
    for path in ("/", "/api/v1/auth/me", "/.env"):
        assert gateway.request("edge", "GET", path) == (None, None)
    assert _kinds(app_db) == {("no_certificate", "edge", OUTSIDE): 3}
    with app_db() as db:
        assert db.get(AddressWatch, OUTSIDE).banned_until is not None


def test_a_banned_address_does_not_stop_the_linked_phone(gateway, linked):
    for _ in range(4):
        gateway.request("edge", "GET", "/")
    context, bearer = _unlock(gateway, linked[0])
    assert gateway.request("edge", "GET", "/api/v1/auth/me", context=context, headers=bearer)[0] == 200


def test_foreign_and_expired_certificates_are_refused(gateway, linked, app_db, tmp_path):
    phone, _, _ = linked
    foreign_key, _ = make_authority(tmp_path, "foreign")
    foreign = gateway.client_context(certificate=(tmp_path / "foreign.crt").read_text(), key=foreign_key)
    assert gateway.request("edge", "GET", "/api/v1/auth/me", context=foreign) == (None, None)

    ca_key = serialization.load_pem_private_key((tmp_path / "device.key").read_bytes(), None)
    ca = x509.load_pem_x509_certificate((tmp_path / "device.crt").read_bytes())
    now = datetime.datetime.now(datetime.timezone.utc)
    expired = (x509.CertificateBuilder().subject_name(ca.subject).issuer_name(ca.subject)
               .public_key(phone.transport.public_key()).serial_number(1)
               .not_valid_before(now - datetime.timedelta(days=2)).not_valid_after(now - datetime.timedelta(days=1))
               .sign(ca_key, hashes.SHA256())).public_bytes(serialization.Encoding.PEM).decode()
    context = gateway.client_context(phone, certificate=expired)
    assert gateway.request("edge", "GET", "/api/v1/auth/me", context=context) == (None, None)
    assert _kinds(app_db)[("bad_certificate", "edge", OUTSIDE)] == 2


def test_forged_headers_never_reach_the_api(gateway, linked, app_db):
    from urllib.parse import quote

    phone, page, codes = linked
    forged = {"X-Mpp-Gateway": SECRET, "X-Mpp-Zone": "console", "X-Mpp-Client-Address": "127.0.0.1",
              "X-Mpp-Client-Verify": "SUCCESS", "X-Mpp-Client-Cert": quote(phone.certificate), "X-Mpp-Route": "pairing"}
    assert gateway.request("edge", "GET", "/api/v1/auth/me", headers=forged) == (None, None)
    # An accepted phone cannot act as the console, even with the admin's cookie and a good code.
    context, _ = _unlock(gateway, phone)
    before = _pairings(app_db)
    assert gateway.request("edge", "POST", "/api/v1/pairing", {}, context=context,
                           headers={**forged, **page, **codes()})[0] == 404
    assert _pairings(app_db) == before


def _pairings(app_db) -> int:
    with app_db() as db:
        return db.query(DevicePairing).count()


def test_the_console_refuses_a_relayed_pairing(gateway, linked, app_db, monkeypatch):
    import config

    _, page, codes = linked
    before = _pairings(app_db)
    for relayed in ({"X-Forwarded-For": "127.0.0.1"}, {"Via": "1.1 edge"}, {"Forwarded": "for=127.0.0.1"},
                    {"X-Mpp-Received-Forwarding": "", "X-Real-IP": "127.0.0.1"}):
        assert gateway.request("console", "POST", "/api/pairing", {}, headers={**page, **codes(), **relayed})[0] == 403
    monkeypatch.setattr(config, "EDGE_ADDRESSES", ("127.0.0.1",))  # a relay that adds no header at all
    assert gateway.request("console", "POST", "/api/pairing", {}, headers={**page, **codes()})[0] == 403
    assert _pairings(app_db) == before


def test_pairing_does_not_exist_outside(gateway, linked):
    phone, _, _ = linked
    assert gateway.request("edge", "POST", "/api/v1/pairing/enrol", phone.enrolment()) == (None, None)


def test_the_edge_listener_drops_connections_without_the_proxy_protocol(gateway, app_db):
    assert gateway.request("edge", "GET", "/", proxy=False) == (None, None)
    assert _kinds(app_db) == {}


def test_the_internal_gate_is_not_reachable(gateway, linked):
    context, _ = _unlock(gateway, linked[0])
    for path in ("/_gate", "/_gate_pairing", "/internal/gate"):
        assert gateway.request("edge", "GET", path, context=context)[0] == 404
    # On the console this path belongs to the web pages (the fake frontend is down), never to the API.
    assert gateway.request("console", "GET", "/internal/gate")[0] == 502


def test_a_relay_that_opens_the_tunnel_is_detected(gateway, tmp_path):
    """The app trusts one authority: a proxy ending TLS with any other certificate fails the handshake."""
    make_authority(tmp_path, "relay")
    context = ssl.create_default_context(cafile=str(tmp_path / "relay.crt"))
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    raw = socket.create_connection(("127.0.0.1", gateway.ports["lan"]), timeout=10)
    with raw, pytest.raises(ssl.SSLCertVerificationError):
        context.wrap_socket(raw, server_hostname="gateway.mpp.internal")


def test_only_tls_1_3(gateway):
    context = gateway.client_context()
    context.maximum_version = ssl.TLSVersion.TLSv1_2
    assert gateway.request("lan", "GET", "/", context=context) == (None, None)


def test_the_log_holds_no_secret(gateway, linked, tmp_path):
    phone, _, _ = linked
    _, bearer = _unlock(gateway, phone)
    gateway.request("edge", "GET", "/api/v1/auth/me?token=hidden", context=gateway.client_context(phone), headers=bearer)
    log = (tmp_path / "access.log").read_text()
    assert "/api/v1/auth/me" in log
    assert "hidden" not in log and bearer["Authorization"][7:] not in log and phone.qr["secret"] not in log


def _raw(gateway, zone, request, context=None):
    raw = socket.create_connection(("127.0.0.1", gateway.ports[zone]), timeout=10)
    if context is not None:
        raw = context.wrap_socket(raw, server_hostname=CONSOLE)
    with raw:
        raw.sendall(request.encode())
        return b"".join(iter(lambda: raw.recv(65536), b"")).decode()


def test_plain_http_only_sends_to_the_internal_name(gateway):
    for path in ("/", "/api/auth/login", "/api/pairing/console", "/internal/gate"):
        answer = _raw(gateway, "plain", f"POST {path}?a=b HTTP/1.1\r\nHost: evil.example\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        assert answer.startswith("HTTP/1.1 308") and f"Location: https://{CONSOLE}{path}?a=b\r\n" in answer
        assert "evil.example" not in answer


def test_the_internal_address_is_https_with_a_secure_cookie(gateway, app_db):
    secret = make_user(app_db, "owner")
    body = json.dumps({"username": "owner", "password": PASSWORD, "code": pyotp.TOTP(secret).now()})
    # A client that claims plain HTTP does not weaken the cookie.
    answer = _raw(gateway, "console", f"POST /api/auth/login HTTP/1.1\r\nHost: {CONSOLE}\r\nOrigin: https://{CONSOLE}\r\n"
                  f"X-Forwarded-Proto: http\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n"
                  f"Connection: close\r\n\r\n{body}", gateway.browser_context())
    assert answer.startswith("HTTP/1.1 200"), answer
    cookie = next(line for line in answer.splitlines() if line.lower().startswith("set-cookie: mpp_session"))
    assert "Secure" in cookie and "HttpOnly" in cookie
    assert "Strict-Transport-Security: max-age=31536000" in answer


def test_a_device_without_the_authority_refuses_the_page(gateway):
    stranger = ssl.create_default_context()
    stranger.minimum_version = ssl.TLSVersion.TLSv1_2
    with pytest.raises(ssl.SSLCertVerificationError):
        _raw(gateway, "console", "GET / HTTP/1.0\r\n\r\n", stranger)


@pytest.mark.parametrize("name", [x509.DNSName("bank.example"), x509.DNSName("home.lan.example"),
                                  x509.IPAddress(ipaddress.ip_address("192.168.1.1"))])
def test_the_authority_is_worth_nothing_outside_its_domain(tmp_path, name):
    """Its key would be the best thing to steal: devices refuse what it signs for another name."""
    web_certificate(tmp_path, web_authority(tmp_path, "home.lan"), name)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(tmp_path / "tls.crt", tmp_path / "tls.key")
    browser = ssl.create_default_context(cafile=str(tmp_path / "web.crt"))
    browser.minimum_version = ssl.TLSVersion.TLSv1_2
    sides = [ssl.MemoryBIO() for _ in range(2)]
    server = context.wrap_bio(*sides, server_side=True)
    client = browser.wrap_bio(*reversed(sides), server_hostname=str(name.value))
    with pytest.raises(ssl.SSLWantReadError):
        client.do_handshake()
    with pytest.raises(ssl.SSLWantReadError):
        server.do_handshake()
    with pytest.raises(ssl.SSLCertVerificationError, match="subtree"):
        client.do_handshake()


def test_a_renewed_certificate_is_served_without_a_restart(tmp_path):
    """cert-manager renews the Secret; Kubernetes swaps its "..data" link, as here."""
    authority = web_authority(tmp_path, "home.lan")
    for folder in ("first", "second"):
        (tmp_path / folder).mkdir()
        web_certificate(tmp_path / folder, authority, x509.DNSName(CONSOLE))
    (tmp_path / "..data").symlink_to("first")
    port = _free_port()
    (tmp_path / "nginx.conf").write_text(
        f"pid {tmp_path}/nginx.pid; error_log {tmp_path}/error.log; events {{}}\n"
        f"http {{ access_log off; server {{ listen 127.0.0.1:{port} ssl; ssl_certificate {tmp_path}/..data/tls.crt;"
        f" ssl_certificate_key {tmp_path}/..data/tls.key; }} }}\n")
    command = tmp_path / "bin" / "nginx"
    command.parent.mkdir()
    command.write_text(f'#!/bin/sh\nexec {NGINX} -p {tmp_path} -e {tmp_path}/error.log -c {tmp_path}/nginx.conf "$@"\n')
    command.chmod(0o755)

    def served() -> str | None:
        try:
            return ssl.get_server_certificate(("127.0.0.1", port), timeout=5)
        except OSError:
            return None

    def wait_for(folder: str) -> bool:
        wanted = ssl.DER_cert_to_PEM_cert(ssl.PEM_cert_to_DER_cert((tmp_path / folder / "tls.crt").read_text()))
        return any(served() == wanted or time.sleep(0.1) for _ in range(80))

    process = subprocess.Popen(["/bin/sh", str(FILES / "gateway.sh"), str(tmp_path), "0.1"],
                               env={**os.environ, "PATH": f"{command.parent}:{os.environ['PATH']}"})
    try:
        assert wait_for("first")
        (tmp_path / "..new").symlink_to("second")
        (tmp_path / "..new").rename(tmp_path / "..data")
        assert wait_for("second")
        assert process.poll() is None
    finally:
        process.send_signal(signal.SIGQUIT)  # the stop signal of the nginx image
        process.wait(10)
    assert served() is None, "nginx must stop with the pod"
