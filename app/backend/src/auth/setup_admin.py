"""Create the first admin from the host: ``make setup-admin`` (ADR 0021).

Prompts for the password, prints the otpauth URI (to type or paste into an
authenticator app) and the 10 recovery codes once. Refuses when an active
admin already exists, unless ``--reset <username>`` is given, which sets a new
password and TOTP for that admin and revokes every session and device.
"""

from __future__ import annotations

import argparse
import datetime
import getpass
import sys

from auth import service, totp


def _ask_password(ask) -> str:
    first = ask("Mot de passe (12 caractères minimum) : ")
    if first != ask("Confirmer le mot de passe : "):
        raise service.AuthError("password_mismatch")
    return first


def main(argv=None, *, session_factory=None, ask=getpass.getpass, read=input, out=print) -> int:
    parser = argparse.ArgumentParser(prog="python -m auth.setup_admin")
    parser.add_argument("--username", default="admin")
    parser.add_argument("--reset", metavar="USERNAME", help="reset the password and TOTP of an existing admin")
    args = parser.parse_args(argv)

    if session_factory is None:
        import database.init_db as init_db

        try:
            # The API migrates; this command never does.
            init_db.verify_schema_is_current(init_db.engine, command="make setup-admin")
        except init_db.SchemaNotCurrentError:
            out(f"Base utilisée : {init_db.describe_database(init_db.engine.url)} (DATABASE_URL du fichier .env).")
            out("Ses tables n'existent pas encore ou ne sont pas à jour.")
            out("- Application lancée sur la machine : démarrez d'abord l'API avec `make run` (elle crée")
            out("  les tables dans cette base), puis relancez `make setup-admin`.")
            out("- Application lancée avec Docker Compose : la base est dans le conteneur PostgreSQL ;")
            out("  après `make compose-up`, lancez `make compose-setup-admin`.")
            return 1
        session_factory = init_db.SessionLocal

    with session_factory() as session:
        try:
            if args.reset:
                password = _ask_password(ask)
                uri, codes = service.reset_admin(session, args.reset, password)
                username = args.reset
            else:
                if service.active_admin_exists(session):
                    out("Un administrateur actif existe déjà. Utilisez --reset <utilisateur>.")
                    return 1
                password = _ask_password(ask)
                uri, codes = service.create_admin(session, args.username, password)
                username = args.username
        except service.AuthError as error:
            out(f"Refusé : {error.code}")
            return 1

    out("Ajoutez ce compte dans votre application d'authentification :")
    out(uri)
    out("Codes de secours (utilisables une seule fois, affichés une seule fois) :")
    for code in codes:
        out(f"  {code}")
    secret = uri.split("secret=", 1)[1].split("&", 1)[0]
    for _ in range(3):
        if totp.verify_code(secret, read("Code à 6 chiffres affiché par l'application : "),
                            datetime.datetime.now(datetime.timezone.utc)):
            out(f"Compte {username} prêt.")
            return 0
        out("Code incorrect.")
    out(f"Code non vérifié : relancez avec --reset {username}.")
    return 2


if __name__ == "__main__":
    sys.exit(main())
