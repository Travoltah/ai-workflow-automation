"""Named logins for a hosted install: one line per person in a users file, `name bcrypt-hash`, the same format Caddy's
basic_auth reads, so the proxy and the console check the same list.

The console re-reads the file when it changes, so adding or removing someone needs no restart (Caddy needs a reload:
scripts/manage-users.sh does both). Without a users file the console keeps its single CONSOLE_USER / CONSOLE_PASSWORD login.

    python users.py hash < password.txt     # prints a bcrypt hash for the users file
"""
from __future__ import annotations

import hashlib
import os
import re
import sys
import threading
from pathlib import Path

import bcrypt

NAME = re.compile(r"^[A-Za-z0-9._@-]{1,64}$")
MIN_PASSWORD = 12


class UsersFile:
    def __init__(self, path: str | os.PathLike | None):
        self.path = Path(path) if path else None
        self._lock = threading.Lock()
        self._mtime: float | None = None
        self._users: dict[str, bytes] = {}
        self._ok: set[str] = set()           # digests of name+password+hash already verified (bcrypt is slow on purpose)

    @property
    def enabled(self) -> bool:
        return self.path is not None

    def users(self) -> dict[str, bytes]:
        if self.path is None:
            return {}
        with self._lock:
            try:
                mtime = self.path.stat().st_mtime
            except OSError:
                self._users, self._mtime, self._ok = {}, None, set()
                return {}
            if mtime != self._mtime:
                self._users = parse(self.path.read_text(encoding="utf-8"))
                self._mtime, self._ok = mtime, set()
            return dict(self._users)

    def check(self, name: str, password: str) -> bool:
        stored = self.users().get(name)
        if stored is None or not password:
            return False
        key = hashlib.sha256(b"\0".join([name.encode(), password.encode(), stored])).hexdigest()
        if key in self._ok:
            return True
        try:
            ok = bcrypt.checkpw(password.encode("utf-8"), stored)
        except ValueError:
            ok = False
        if ok:
            with self._lock:
                self._ok.add(key)
        return ok


def parse(text: str) -> dict[str, bytes]:
    out: dict[str, bytes] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) == 2 and NAME.match(parts[0]) and parts[1].startswith("$2"):
            out[parts[0]] = parts[1].encode()
    return out


def hash_password(password: str) -> str:
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"Use a password of at least {MIN_PASSWORD} characters.")
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode()


if __name__ == "__main__":
    if sys.argv[1:] != ["hash"]:
        sys.exit("usage: python users.py hash < password")
    try:
        print(hash_password(sys.stdin.readline().rstrip("\r\n")))
    except ValueError as e:
        sys.exit(str(e))
