#!/usr/local/bin/python

from __future__ import annotations

import os
from pathlib import Path
import pwd
import sys

SECRET_MOUNT = Path("/run/secrets")
RUNTIME_SECRET_DIRECTORY = Path("/run/trading-back-secrets")


def main() -> None:
    app_user = pwd.getpwnam("app")
    if RUNTIME_SECRET_DIRECTORY.is_symlink():
        raise RuntimeError("The runtime secret directory must not be a symbolic link.")
    RUNTIME_SECRET_DIRECTORY.mkdir(mode=0o700, exist_ok=True)
    os.chown(RUNTIME_SECRET_DIRECTORY, 0, 0)
    os.chmod(RUNTIME_SECRET_DIRECTORY, 0o711)

    for name, value in tuple(os.environ.items()):
        if not name.endswith("_FILE"):
            continue
        source = Path(value)
        if source.parent != SECRET_MOUNT:
            continue
        target = RUNTIME_SECRET_DIRECTORY / source.name
        descriptor = os.open(
            target,
            os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW,
            0o600,
        )
        with os.fdopen(descriptor, "wb") as target_file:
            target_file.write(source.read_bytes())
        os.chown(target, app_user.pw_uid, app_user.pw_gid)
        os.chmod(target, 0o400)
        os.environ[name] = str(target)

    if len(sys.argv) < 2:
        raise RuntimeError("The backend container command is missing.")
    os.setgroups([])
    os.setgid(app_user.pw_gid)
    os.setuid(app_user.pw_uid)
    os.execvp(sys.argv[1], sys.argv[1:])


if __name__ == "__main__":
    main()
