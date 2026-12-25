"""Whose mail server a company's address uses (ADR-091), so that only its password is left to
type: known from the domain of the address, else from the server that receives its mail (MX).
What is proposed is always tried with a real e-mail before it is kept."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

APP_PASSWORD = (
    "Il faut un « mot de passe d'application », pas votre mot de passe habituel : il se crée "
    "dans la sécurité de votre compte, une fois la validation en deux étapes activée."
)
SAME = "L'identifiant est l'adresse entière et le mot de passe est celui de la boîte."
UNKNOWN = (
    "Demandez à votre hébergeur l'adresse de son serveur d'envoi (SMTP), son port et sa sécurité."
)


@dataclass(frozen=True)
class MailProvider:
    key: str
    label: str
    host: str
    port: int
    security: Literal["ssl", "starttls"]
    help: str
    domains: tuple[str, ...] = ()  # its own addresses
    mx: tuple[str, ...] = ()  # the servers that receive the mail of its customers' domains


PROVIDERS: tuple[MailProvider, ...] = (
    MailProvider("ovh", "OVHcloud", "ssl0.ovh.net", 465, "ssl", SAME, mx=("mail.ovh.net",)),
    MailProvider(
        "ionos",
        "IONOS",
        "smtp.ionos.fr",
        465,
        "ssl",
        SAME,
        mx=("ionos.fr", "ionos.com", "kundenserver.de", "1and1.fr"),
    ),
    MailProvider(
        "gandi",
        "Gandi",
        "mail.gandi.net",
        465,
        "ssl",
        SAME,
        mx=("mail.gandi.net",),
    ),
    MailProvider(
        "infomaniak",
        "Infomaniak",
        "mail.infomaniak.com",
        465,
        "ssl",
        SAME,
        mx=("infomaniak.ch", "infomaniak.com"),
    ),
    MailProvider(
        "hostinger",
        "Hostinger",
        "smtp.hostinger.com",
        465,
        "ssl",
        SAME,
        mx=("hostinger.com",),
    ),
    MailProvider(
        "google",
        "Google (Gmail, Workspace)",
        "smtp.gmail.com",
        465,
        "ssl",
        APP_PASSWORD,
        domains=("gmail.com", "googlemail.com"),
        mx=("google.com", "googlemail.com"),
    ),
    MailProvider(
        "microsoft",
        "Microsoft (Outlook, Microsoft 365)",
        "smtp.office365.com",
        587,
        "starttls",
        "Microsoft ferme peu à peu l'envoi par mot de passe : si l'essai est refusé, demandez à "
        "votre administrateur d'activer « SMTP AUTH » pour cette boîte, ou prenez une autre "
        "adresse.",
        domains=("outlook.com", "outlook.fr", "hotmail.com", "hotmail.fr", "live.fr", "msn.com"),
        mx=("mail.protection.outlook.com", "olc.protection.outlook.com"),
    ),
    MailProvider(
        "orange",
        "Orange",
        "smtp.orange.fr",
        465,
        "ssl",
        SAME,
        domains=("orange.fr", "wanadoo.fr"),
    ),
    MailProvider(
        "free",
        "Free",
        "smtp.free.fr",
        465,
        "ssl",
        "Activez d'abord le « SMTP authentifié » dans votre espace Free, puis donnez le mot de "
        "passe de la boîte.",
        domains=("free.fr",),
    ),
    MailProvider(
        "sfr",
        "SFR",
        "smtp.sfr.fr",
        465,
        "ssl",
        SAME,
        domains=("sfr.fr", "neuf.fr", "cegetel.net", "club-internet.fr"),
    ),
    MailProvider(
        "laposte",
        "La Poste",
        "smtp.laposte.net",
        465,
        "ssl",
        SAME,
        domains=("laposte.net",),
    ),
    MailProvider(
        "yahoo",
        "Yahoo",
        "smtp.mail.yahoo.com",
        465,
        "ssl",
        APP_PASSWORD,
        domains=("yahoo.fr", "yahoo.com", "ymail.com"),
        mx=("yahoodns.net",),
    ),
    MailProvider(
        "icloud",
        "iCloud",
        "smtp.mail.me.com",
        587,
        "starttls",
        APP_PASSWORD,
        domains=("icloud.com", "me.com", "mac.com"),
        mx=("mail.icloud.com",),
    ),
)


def domain_of(address: str) -> str:
    return address.rsplit("@", 1)[-1].strip().lower().rstrip(".")


def _within(host: str, names: Sequence[str]) -> bool:
    return any(host == name or host.endswith(f".{name}") for name in names)


def by_domain(address: str) -> MailProvider | None:
    domain = domain_of(address)
    return next((p for p in PROVIDERS if domain in p.domains), None)


def find(address: str, mx: Sequence[str]) -> MailProvider | None:
    """``mx``: the servers that receive the mail of the address's domain."""
    known = by_domain(address)
    if known is not None:
        return known
    for host in (h.lower().rstrip(".") for h in mx):
        for provider in PROVIDERS:
            if _within(host, provider.mx):
                return provider
    return None


def own_host(address: str, mx: Sequence[str]) -> str | None:
    """A server of the company's own domain (« mail.engpro.fr », as Plesk or cPanel sets it)."""
    domain = domain_of(address)
    hosts = [h.lower().rstrip(".") for h in mx]
    return next((h for h in hosts if _within(h, (domain,))), None)
