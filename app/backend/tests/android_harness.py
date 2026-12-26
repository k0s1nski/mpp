"""The real gateway and API for the Android tests: not a pytest module, run by `make android-link-test`.

``make android-link-test`` runs :link's RealGatewayTest against it, and CI runs the app on an emulator. A test
talks to the control port, one line per connection, in place of the owner at the internal page:

    qr                  opens a pairing and returns the content of the QR code
    accept <number>     accepts the phone if the page shows the same number
    near_end            makes the certificates look 30 days from their end
    revoke <device>     removes a phone
    finished            the test reached its end; without it this program fails
"""

from __future__ import annotations

import contextlib
import datetime
import json
import os
import socket
import subprocess
import threading
from pathlib import Path

import pytest
from auth_helpers import login, make_user
from phone_helpers import CONSOLE, OUTSIDE, Codes
from test_gateway_nginx import gateway  # noqa: F401  (fixture)

from models.auth import Device
from models.schema import Account, AssetGroup, BalanceSnapshot, CashMovement, Category

ANDROID = Path(__file__).resolve().parents[2] / "android"
# How the phone reaches this computer: 10.0.2.2 from an emulator.
PHONE_HOST = os.getenv("PECULE_PHONE_HOST", "127.0.0.1")
CONTROL_PORT = int(os.getenv("PECULE_CONTROL_PORT", "0"))


def _pump(source: socket.socket, target: socket.socket) -> None:
    with contextlib.suppress(OSError):  # one side hung up, as phones do
        while data := source.recv(65536):
            target.sendall(data)
        target.shutdown(socket.SHUT_WR)


def _edge(port: int) -> int:
    """The owner's internet proxy: forwards encrypted bytes and says who calls, as nginx ``stream`` does."""
    listener = socket.create_server(("127.0.0.1", 0))

    def serve() -> None:
        while True:
            phone, _ = listener.accept()
            cluster = socket.create_connection(("127.0.0.1", port))
            cluster.sendall(f"PROXY TCP4 {OUTSIDE} 127.0.0.1 40000 {port}\r\n".encode())
            for pair in ((phone, cluster), (cluster, phone)):
                threading.Thread(target=_pump, args=pair, daemon=True).start()

    threading.Thread(target=serve, daemon=True).start()
    return listener.getsockname()[1]


def _data(app_db) -> None:
    today = datetime.date.today()
    with app_db() as db:
        account = Account(name="Compte courant", kind="current", broker="Banque", owner_user_id=1,
                          balance_source="manual", manual_balance=1500,
                          asset_group_id=db.query(AssetGroup.id).filter_by(role="cash").first()[0])
        db.add(account)
        db.flush()
        db.add(BalanceSnapshot(account_id=account.id, date=today - datetime.timedelta(days=3), amount=1400, source="manual"))
        db.add(CashMovement(account_id=account.id, booking_date=today, amount=-12, label="Boulangerie", label_hash="b" * 64,
                            kind="card", source="manual", external_id="1", category_id=db.query(Category.id).first()[0]))
        db.commit()


class Owner:
    """The owner in front of the internal page."""

    def __init__(self, gateway, app_db, clock_state):  # noqa: F811
        import main
        from fastapi.testclient import TestClient

        secret = make_user(app_db, "owner", now=clock_state["now"])
        browser = TestClient(main.app)
        login(browser, "owner", secret, at=clock_state["now"])
        self.gateway, self.app_db, self.codes = gateway, app_db, Codes(secret, clock_state)
        self.page = {"Cookie": f"mpp_session={browser.cookies['mpp_session']}", "Host": CONSOLE,
                     "Origin": f"https://{CONSOLE}"}
        self.pairing, self.finished = None, False

    def _console(self, method: str, path: str, body=None):
        headers = {**self.page, **(self.codes() if method != "GET" else {})}
        return self.gateway.request("console", method, path, body, headers=headers)

    def answer(self, command: str, value: str = "") -> str:
        if command == "qr":
            status, opened = self._console("POST", "/api/pairing", {})
            assert status == 201, opened
            self.pairing = opened["id"]
            return opened["qr"]
        if command == "accept":
            shown = self._console("GET", f"/api/pairing/{self.pairing}")[1]
            if shown["code"] != value:
                return f"the page shows another number for {shown['device_name']}"
            status, answer = self._console("POST", f"/api/pairing/{self.pairing}/accept", {"code": value})
            return "ok" if status == 200 else json.dumps(answer)
        if command == "near_end":
            with self.app_db() as db:
                for device in db.query(Device):
                    device.certificate_expires_at = self.codes.frozen["now"] + datetime.timedelta(days=30)
                db.commit()
            return "ok"
        if command == "revoke":
            status, _ = self._console("DELETE", f"/api/auth/devices/{int(value)}")
            return "ok" if status == 204 else str(status)
        if command == "finished":
            self.finished = True
            return "ok"
        return "unknown command"


def _control(owner: Owner) -> int:
    listener = socket.create_server(("127.0.0.1", CONTROL_PORT))

    def serve() -> None:
        while True:
            client, _ = listener.accept()
            with client, client.makefile("rw", encoding="utf-8") as lines:
                try:
                    answer = owner.answer(*lines.readline().split())
                except Exception as error:  # told to the test, which fails with it
                    answer = f"harness error: {error!r}"
                lines.write(answer + "\n")

    threading.Thread(target=serve, daemon=True).start()
    return listener.getsockname()[1]


def test_the_android_side_against_the_real_gateway(gateway, app_db, monkeypatch):  # noqa: F811
    import auth.clock as clock
    import config

    # Each code moves the clock one step, as the owner waits for the next one.
    state = {"now": datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0)}
    monkeypatch.setattr(clock, "now", lambda: state["now"])
    monkeypatch.setattr(config, "MOBILE_URLS", (f"https://{PHONE_HOST}:{gateway.ports['lan']}",
                                                f"https://{PHONE_HOST}:{_edge(gateway.ports['edge'])}"))
    owner = Owner(gateway, app_db, state)
    _data(app_db)
    command = os.environ["PECULE_ANDROID_TEST"].split()
    subprocess.run(command, cwd=ANDROID, check=True,  # the command comes from the Makefile
                   env={**os.environ, "PECULE_HARNESS": f"127.0.0.1:{_control(owner)}"})
    assert owner.finished, "The Android test was skipped or stopped early."


if __name__ == "__main__":
    raise SystemExit(pytest.main(["-c", str(Path(__file__).parents[1] / "pytest.ini"), "-q", "-s", __file__]))
