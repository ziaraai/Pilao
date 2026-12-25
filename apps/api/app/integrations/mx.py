"""The servers that receive the mail of a domain (DNS, MX records), to tell which provider a
company's address belongs to (ADR-091)."""

from collections.abc import Callable

import dns.exception
import dns.resolver

MxLookup = Callable[[str], list[str]]


def mail_hosts(domain: str) -> list[str]:
    """Best first; none when the domain says nothing in a few seconds."""
    try:
        answer = dns.resolver.resolve(domain, "MX", lifetime=4)
    except (dns.exception.DNSException, UnicodeError, OSError):
        return []
    found = sorted((int(r.preference), str(r.exchange).rstrip(".").lower()) for r in answer)
    return [host for _, host in found if host]


def get_mx_lookup() -> MxLookup:
    return mail_hosts
