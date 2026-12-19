"""Owner setup, invitations, login with TOTP, lockout and user management (ADR 0021)."""

from datetime import datetime, timedelta, timezone

import pyotp
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from auth.service import (
    AuthError,
    accept_invitation,
    authenticate,
    confirm_totp,
    create_admin,
    disable_user,
    invite_user,
    reset_totp,
    set_role,
    start_totp_enrolment,
    verify_recent_totp,
)
from database.init_db import run_migrations
from models.auth import AppUser, AuthEvent, Device, RefreshToken, WebSession

NOW = datetime(2026, 12, 19, 10, 0, tzinfo=timezone.utc)
PASSWORD = "correct horse battery"


@pytest.fixture
def session(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'auth.db'}")
    run_migrations(engine)
    with Session(engine) as db:
        yield db
    engine.dispose()


def _secret(uri: str) -> str:
    return pyotp.parse_uri(uri).secret


def _admin(session):
    uri, codes = create_admin(session, "owner", PASSWORD, now=NOW)
    return session.query(AppUser).filter_by(username="owner").one(), _secret(uri), codes


def _member(session, admin, role="member"):
    token = invite_user(session, admin, "bob", "Bob", role, now=NOW)
    uri = accept_invitation(session, token, "another long password", now=NOW)
    user = session.query(AppUser).filter_by(username="bob").one()
    confirm_totp(session, user, pyotp.TOTP(_secret(uri)).at(NOW), now=NOW)
    return user


def test_login_needs_password_and_totp(session):
    admin, secret, _ = _admin(session)
    code = pyotp.TOTP(secret).at(NOW)
    assert authenticate(session, "owner", PASSWORD, code, "10.0.0.1", now=NOW).id == admin.id
    with pytest.raises(AuthError) as wrong_password:
        authenticate(session, "owner", "nope nope nope", code, "10.0.0.1", now=NOW)
    assert wrong_password.value.code == "invalid"
    with pytest.raises(AuthError) as wrong_code:
        authenticate(session, "owner", PASSWORD, "000000", "10.0.0.1", now=NOW)
    assert wrong_code.value.code == "invalid"
    with pytest.raises(AuthError) as unknown:
        authenticate(session, "nobody", PASSWORD, code, "10.0.0.1", now=NOW)
    assert unknown.value.code == "invalid"


def test_lockout_after_five_failures(session):
    _, secret, _ = _admin(session)
    for minute in range(5):
        with pytest.raises(AuthError):
            authenticate(session, "owner", "wrong password!", "000000", "ip", now=NOW + timedelta(minutes=minute))
    later = NOW + timedelta(minutes=6)
    with pytest.raises(AuthError) as locked:
        authenticate(session, "owner", PASSWORD, pyotp.TOTP(secret).at(later), "ip", now=later)
    assert locked.value.code == "locked"
    after = NOW + timedelta(minutes=20)
    assert authenticate(session, "owner", PASSWORD, pyotp.TOTP(secret).at(after), "ip", now=after)


def test_failures_outside_the_window_do_not_lock(session):
    _, secret, _ = _admin(session)
    for minute in (0, 4, 8, 12, 16):
        with pytest.raises(AuthError):
            authenticate(session, "owner", "wrong password!", "000000", "ip", now=NOW + timedelta(minutes=minute))
    later = NOW + timedelta(minutes=17)
    assert authenticate(session, "owner", PASSWORD, pyotp.TOTP(secret).at(later), "ip", now=later)


def test_recovery_code_works_once(session):
    _, _, codes = _admin(session)
    assert len(codes) == 10 and len(set(codes)) == 10
    assert authenticate(session, "owner", PASSWORD, codes[0], "ip", now=NOW)
    with pytest.raises(AuthError):
        authenticate(session, "owner", PASSWORD, codes[0], "ip", now=NOW)
    assert authenticate(session, "owner", PASSWORD, codes[1].upper(), "ip", now=NOW)


def test_invitation_single_use_and_expires_after_48h(session):
    admin, _, _ = _admin(session)
    token = invite_user(session, admin, "bob", "Bob", "member", now=NOW)
    accept_invitation(session, token, "another long password", now=NOW + timedelta(hours=1))
    with pytest.raises(AuthError):
        accept_invitation(session, token, "another long password", now=NOW + timedelta(hours=2))
    late = invite_user(session, admin, "carol", "Carol", "viewer", now=NOW)
    with pytest.raises(AuthError):
        accept_invitation(session, late, "another long password", now=NOW + timedelta(hours=48, seconds=1))
    with pytest.raises(AuthError) as weak:
        accept_invitation(session, invite_user(session, admin, "dan", "Dan", "viewer", now=NOW), "short", now=NOW)
    assert weak.value.code == "weak_password"


def test_only_admins_invite(session):
    admin, _, _ = _admin(session)
    member = _member(session, admin)
    with pytest.raises(AuthError) as refused:
        invite_user(session, member, "eve", "Eve", "admin", now=NOW)
    assert refused.value.code == "forbidden"


def test_login_refused_until_totp_enrolled(session):
    admin, _, _ = _admin(session)
    token = invite_user(session, admin, "bob", "Bob", "member", now=NOW)
    uri = accept_invitation(session, token, "another long password", now=NOW)
    code = pyotp.TOTP(_secret(uri)).at(NOW)
    with pytest.raises(AuthError) as pending:
        authenticate(session, "bob", "another long password", code, "ip", now=NOW)
    assert pending.value.code == "totp_not_enrolled"
    user = session.query(AppUser).filter_by(username="bob").one()
    with pytest.raises(AuthError):
        confirm_totp(session, user, "000000", now=NOW)
    codes = confirm_totp(session, user, code, now=NOW)
    assert len(codes) == 10
    assert authenticate(session, "bob", "another long password", code, "ip", now=NOW).id == user.id


def test_reset_totp_requires_new_enrolment(session):
    admin, _, _ = _admin(session)
    user = _member(session, admin)
    reset_totp(session, admin, user, now=NOW)
    with pytest.raises(AuthError) as pending:
        authenticate(session, "bob", "another long password", "123456", "ip", now=NOW)
    assert pending.value.code == "totp_not_enrolled"
    uri = start_totp_enrolment(session, user)
    confirm_totp(session, user, pyotp.TOTP(_secret(uri)).at(NOW), now=NOW)
    assert authenticate(session, "bob", "another long password", pyotp.TOTP(_secret(uri)).at(NOW), "ip", now=NOW)


def test_disable_user_revokes_sessions_and_devices(session):
    admin, _, _ = _admin(session)
    user = _member(session, admin)
    session.add(WebSession(id_hash="a" * 64, user_id=user.id, expires_at=NOW + timedelta(hours=12)))
    device = Device(user_id=user.id, name="Pixel")
    session.add(device)
    session.flush()
    session.add(RefreshToken(device_id=device.id, token_hash="b" * 64, family_id="f", expires_at=NOW + timedelta(days=90)))
    session.flush()
    disable_user(session, admin, user, now=NOW)
    assert session.query(WebSession).one().revoked_at is not None
    assert session.query(Device).one().revoked_at is not None
    assert session.query(RefreshToken).one().revoked_at is not None
    with pytest.raises(AuthError) as disabled:
        authenticate(session, "bob", "another long password", "123456", "ip", now=NOW)
    assert disabled.value.code == "disabled"


def test_last_admin_cannot_be_demoted_or_disabled(session):
    admin, _, _ = _admin(session)
    with pytest.raises(AuthError) as demote:
        set_role(session, admin, admin, "member")
    assert demote.value.code == "last_admin"
    with pytest.raises(AuthError):
        disable_user(session, admin, admin, now=NOW)
    second = _member(session, admin, role="admin")
    set_role(session, admin, admin, "member")
    assert admin.role == "member" and second.role == "admin"


def test_verify_recent_totp(session):
    admin, secret, _ = _admin(session)
    web_session = WebSession(id_hash="c" * 64, user_id=admin.id, expires_at=NOW + timedelta(hours=12), totp_verified_at=NOW)
    session.add(web_session)
    session.flush()
    verify_recent_totp(web_session, None, now=NOW + timedelta(minutes=4))
    with pytest.raises(AuthError) as stale:
        verify_recent_totp(web_session, None, now=NOW + timedelta(minutes=6))
    assert stale.value.code == "totp_required"
    later = NOW + timedelta(minutes=6)
    verify_recent_totp(web_session, pyotp.TOTP(secret).at(later), now=later)
    assert web_session.totp_verified_at == later


def test_events_recorded(session):
    admin, secret, _ = _admin(session)
    for minute in range(5):
        with pytest.raises(AuthError):
            authenticate(session, "owner", "wrong password!", "000000", "10.0.0.9", now=NOW + timedelta(minutes=minute))
    after = NOW + timedelta(minutes=21)
    authenticate(session, "owner", PASSWORD, pyotp.TOTP(secret).at(after), "10.0.0.9", now=after)
    kinds = [event.kind for event in session.query(AuthEvent).filter_by(user_id=admin.id).order_by(AuthEvent.id)]
    assert kinds[-6:] == ["login_failed"] * 5 + ["login_ok"]
    invite_user(session, admin, "bob", "Bob", "member", now=NOW)
    bob = session.query(AppUser).filter_by(username="bob").one()
    created = session.query(AuthEvent).filter_by(kind="user_created", user_id=bob.id).one()
    assert created.actor_id == admin.id
    assert session.query(AuthEvent).filter_by(kind="login_ok").one().ip == "10.0.0.9"


def test_setup_admin_creates_once_and_resets(tmp_path):
    from sqlalchemy.orm import sessionmaker

    from auth import setup_admin

    engine = create_engine(f"sqlite:///{tmp_path / 'setup.db'}")
    run_migrations(engine)
    factory = sessionmaker(bind=engine)
    printed: list[str] = []

    def read(_prompt):
        uri = next(line for line in printed if line.startswith("otpauth://"))
        return pyotp.TOTP(_secret(uri)).now()

    def run(*argv):
        printed.clear()
        return setup_admin.main(list(argv), session_factory=factory, ask=lambda _p: PASSWORD, read=read,
                                out=printed.append)

    assert run("--username", "owner") == 0
    assert sum(1 for line in printed if line.startswith("  ")) == 10
    assert run("--username", "other") == 1
    assert run("--reset", "owner") == 0
    with factory() as db:
        assert [user.username for user in db.query(AppUser)] == ["owner"]
    engine.dispose()


def test_setup_admin_on_an_empty_database_explains_what_to_do(tmp_path, monkeypatch):
    from auth import setup_admin
    import database.init_db as init_db

    engine = create_engine(f"sqlite:///{tmp_path / 'empty.db'}")
    monkeypatch.setattr(init_db, "engine", engine)
    lines: list[str] = []
    assert setup_admin.main([], ask=lambda _p: PASSWORD, read=lambda _p: "", out=lines.append) == 1
    text = "\n".join(lines)
    assert "empty.db" in text and "make run" in text and "make compose-setup-admin" in text
    assert "collector" not in text


def test_schema_check_names_the_command_and_never_the_password():
    from database.init_db import SchemaNotCurrentError, describe_database, verify_schema_is_current

    engine = create_engine("sqlite://")
    with pytest.raises(SchemaNotCurrentError, match="before running the collector"):
        verify_schema_is_current(engine)
    with pytest.raises(SchemaNotCurrentError, match="before running make setup-admin"):
        verify_schema_is_current(engine, command="make setup-admin")
    assert describe_database("postgresql+psycopg://trading:s3cret@db:5432/trading") == "PostgreSQL trading on db:5432"
