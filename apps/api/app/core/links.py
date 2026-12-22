"""Links that carry their own permission: signed by the API, valid a few minutes, no session.

``DiskStorage`` signs the link of one file by itself; here, what is made while it is sent."""

import base64
import hashlib
import hmac
import time
from collections.abc import Callable

from app.core.config import get_settings


def _signature(purpose: str, what: str, expires: int) -> str:
    secret = get_settings().app_secret_key.encode()
    mac = hmac.new(secret, f"{purpose}\n{what}\n{expires}".encode(), hashlib.sha256)
    return base64.urlsafe_b64encode(mac.digest()).decode().rstrip("=")


def sign(purpose: str, what: str, ttl_seconds: int) -> tuple[int, str]:
    expires = int(time.time()) + ttl_seconds
    return expires, _signature(purpose, what, expires)


def valid(
    purpose: str, what: str, expires: int, signature: str, now: Callable[[], float] = time.time
) -> bool:
    good = hmac.compare_digest(signature, _signature(purpose, what, expires))
    return good and expires >= now()
