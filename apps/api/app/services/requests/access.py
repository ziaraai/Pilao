"""Who can ask on the public page: everyone once the administration opened it; before, whoever
has the private address the administration shows, to try everything online."""

import hashlib
import hmac

from app.core import runtime
from app.core.config import get_settings
from app.core.crypto import DecryptError, decrypt
from app.core.errors import ApiError
from app.db.models import ClientRequest
from app.platform_settings import REQUESTS, REQUESTS_INDIVIDUALS

PURPOSE = "client-request"
CLOSED = "Les demandes ne sont pas encore ouvertes."


def trial_code() -> str:
    key = get_settings().app_secret_key.encode()
    return hmac.new(key, b"client-requests-trial", hashlib.sha256).hexdigest()[:20]


def is_trial(code: str | None) -> bool:
    return bool(code) and hmac.compare_digest(str(code).encode(), trial_code().encode())


def is_open(code: str | None) -> bool:
    return bool(runtime.effective(REQUESTS)) or is_trial(code)


def check(code: str | None) -> bool:
    """Whether it is a trial; refused when the page is closed."""
    if not is_open(code):
        raise ApiError(403, "requests_closed", CLOSED)
    return is_trial(code)


def individuals_too() -> bool:
    return bool(runtime.effective(REQUESTS_INDIVIDUALS))


def page_url(request: ClientRequest) -> str | None:
    """The address of the client's page, for an e-mail; None when the server's key changed."""
    try:
        token = decrypt(request.secret, PURPOSE)
    except DecryptError:
        return None
    return f"{get_settings().app_base_url}/demande/{token}"
