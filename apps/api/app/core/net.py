"""The client's address, as the API sees it (behind nginx: run uvicorn with --proxy-headers)."""

import ipaddress
from typing import Annotated

from fastapi import Depends, Request

from app.core.config import get_settings


def client_ip(request: Request) -> str | None:
    """Client IP if it is a valid address."""
    host = request.client.host if request.client else None
    try:
        return str(ipaddress.ip_address(host)) if host else None
    except ValueError:
        return None


def api_base(request: Request) -> str:
    """How a browser reaches this API: said by the settings behind nginx, else as it was called."""
    return (get_settings().api_public_url or str(request.base_url)).rstrip("/")


ApiBase = Annotated[str, Depends(api_base)]
