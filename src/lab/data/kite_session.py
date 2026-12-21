"""Kite login and the cached daily access token. Never prints keys or tokens."""
from __future__ import annotations

import json
import os
from datetime import datetime, time, timedelta
from pathlib import Path
import re
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

from lab.errors import LabError

IST = ZoneInfo("Asia/Kolkata")
_EXPIRY = time(6, 0)
_TOKEN = re.compile(r"[A-Za-z0-9]{1,64}")   # Kite request tokens are letters and digits


def parse_request_token(redirect_url: str) -> str:
    """Accept the full address Kite redirected to, or the bare request token from it."""
    text = redirect_url.strip()
    if _TOKEN.fullmatch(text):
        return text
    token = (parse_qs(urlparse(text).query).get("request_token") or [""])[0]
    if not _TOKEN.fullmatch(token):
        raise LabError("That is not the address Kite sent you to. Open the login link in your browser, log in, "
                       "then copy the whole address from the browser's address bar (it contains request_token=) "
                       "and paste it here.")
    return token


def _expiry_after(saved_at: datetime) -> datetime:
    local = saved_at.astimezone(IST)
    candidate = datetime.combine(local.date(), _EXPIRY, tzinfo=IST)
    if candidate <= local:
        candidate += timedelta(days=1)
    return candidate


def save_session(path: Path, access_token: str, now: datetime) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump({"access_token": access_token, "saved_at": now.isoformat()}, fh)
    os.chmod(path, 0o600)   # owner-only on macOS/Linux; on Windows the user-profile folder's permissions apply


def load_session(path: Path, now: datetime) -> str | None:
    path = Path(path)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text())
        saved_at = datetime.fromisoformat(data["saved_at"])
        token = data["access_token"]
    except (ValueError, KeyError, TypeError):
        return None
    return token if now < _expiry_after(saved_at) else None


def login(client, api_secret: str, redirect_url: str, path: Path, now: datetime) -> str:
    token = parse_request_token(redirect_url)
    access_token = client.generate_session(token, api_secret=api_secret)["access_token"]
    save_session(path, access_token, now)
    return access_token
