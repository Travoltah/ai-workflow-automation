import os
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import users  # noqa: E402


def test_parse_skips_comments_and_bad_lines():
    h = users.hash_password("correct horse battery")
    text = f"# people\nalice {h}\n\nbad name {h}\nbob notahash\ncarol {h} extra\n"
    assert list(users.parse(text)) == ["alice"]


def test_check_and_reload(tmp_path):
    f = tmp_path / "users.txt"
    f.write_text(f"alice {users.hash_password('correct horse battery')}\n", encoding="utf-8")
    u = users.UsersFile(f)
    assert u.enabled
    assert u.check("alice", "correct horse battery")
    assert u.check("alice", "correct horse battery")          # second time from the cache
    assert not u.check("alice", "wrong password here")
    assert not u.check("bob", "correct horse battery")
    assert not u.check("alice", "")

    f.write_text(f"bob {users.hash_password('another long one')}\n", encoding="utf-8")
    later = time.time() + 5
    os.utime(f, (later, later))
    assert not u.check("alice", "correct horse battery")      # removed: the cached sign-in no longer counts
    assert u.check("bob", "another long one")

    f.unlink()
    assert u.users() == {}


def test_disabled_and_short_password():
    assert not users.UsersFile(None).enabled
    with pytest.raises(ValueError):
        users.hash_password("short")


def test_caddy_style_2a_hash_is_accepted(tmp_path):
    # Caddy's hash-password writes $2a$ hashes; a users file made with it must work in the console too.
    h = users.hash_password("correct horse battery").replace("$2b$", "$2a$", 1)
    f = tmp_path / "users.txt"
    f.write_text(f"alice {h}\n", encoding="utf-8")
    assert users.UsersFile(f).check("alice", "correct horse battery")
