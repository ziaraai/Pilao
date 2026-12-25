"""Whose mail server an address uses (ADR-091): from its domain, else from the server that
receives its mail."""

import pytest

from app.domain.mail_providers import PROVIDERS, find


@pytest.mark.parametrize(
    ("address", "mx", "key"),
    [
        ("faycal@gmail.com", [], "google"),
        ("contact@orange.fr", [], "orange"),
        ("contact@wanadoo.fr", [], "orange"),
        ("contact@eng-pro.example", ["mx1.mail.ovh.net", "mx2.mail.ovh.net"], "ovh"),
        ("contact@eng-pro.example", ["MX00.IONOS.FR."], "ionos"),
        ("contact@eng-pro.example", ["aspmx.l.google.com"], "google"),
        ("contact@eng-pro.example", ["engpro-example.mail.protection.outlook.com"], "microsoft"),
        ("contact@eng-pro.example", ["spool.mail.gandi.net"], "gandi"),
        ("contact@eng-pro.example", ["mta-gw.infomaniak.ch"], "infomaniak"),
        ("contact@eng-pro.example", ["mail.eng-pro.example"], None),
        ("contact@eng-pro.example", ["notovh.net", "mail.ovh.net.example"], None),
        ("contact@eng-pro.example", [], None),
    ],
)
def test_the_provider_of_an_address(address: str, mx: list[str], key: str | None) -> None:
    found = find(address, mx)
    assert (found.key if found else None) == key


def test_every_provider_is_reached_encrypted() -> None:
    assert len({p.key for p in PROVIDERS}) == len(PROVIDERS)
    for provider in PROVIDERS:
        assert (provider.port, provider.security) in {(465, "ssl"), (587, "starttls")}
        assert provider.help.endswith(".")
