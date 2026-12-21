from datetime import datetime
import json
import os
import stat
import pytest
from lab.data.kite_session import IST, parse_request_token, save_session, load_session, login
from lab.errors import LabError


def at(d, h, m=0):
    return datetime(2024, 1, d, h, m, tzinfo=IST)


def test_parse_request_token():
    url = "https://127.0.0.1/?action=login&type=login&status=success&request_token=abc123"
    assert parse_request_token(url) == "abc123"
    assert parse_request_token("abc123") == "abc123"
    with pytest.raises(LabError):
        parse_request_token("https://127.0.0.1/?status=success")


def test_token_valid_until_next_6am_ist(tmp_path):
    p = tmp_path / "s.json"
    save_session(p, "tok", at(2, 9))
    if os.name == "posix":                      # Windows has no Unix permission bits; the profile folder's ACLs apply
        assert stat.S_IMODE(p.stat().st_mode) == 0o600
    assert load_session(p, at(3, 5, 59)) == "tok"
    assert load_session(p, at(3, 6)) is None
    save_session(p, "tok", at(2, 3))
    assert load_session(p, at(2, 6)) is None
    assert load_session(tmp_path / "none.json", at(2, 9)) is None


def test_login_saves_access_token(tmp_path):
    class Client:
        def generate_session(self, token, api_secret):
            return {"access_token": f"{token}-{api_secret}"}
    assert login(Client(), "sec", "x?request_token=rt", tmp_path / "s.json", at(2, 9)) == "rt-sec"
    assert json.loads((tmp_path / "s.json").read_text())["access_token"] == "rt-sec"


def test_text_that_is_not_a_token_is_refused_before_calling_kite():
    for typed in ("lab data update", "https://127.0.0.1/?status=success", ""):
        with pytest.raises(LabError, match="address"):
            parse_request_token(typed)
