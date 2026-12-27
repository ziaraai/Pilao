"""Two cleaning companies near Saint-Étienne for the clients' requests of the journey (ADR-095):
one that already works for a school, one new and cheaper. Prints their e-mails and the trial
address of the public page, as JSON. Local database only.

    python e2e/companies.py [--admin]   (--admin: a session of the administration as well)
"""
import json
import sys
import time
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "api"))
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.legal import TERMS_VERSION
from app.core.security import hash_password, hash_token, new_token
from app.db.models import (
    ClientRequest, CompanyProfile, CrmClient, Organization, PlatformAdmin, PlatformAdminSession, PriceService,
    PricingRates, ProductivityRate, Quote, User,
)
from app.db.session import get_engine
from app.services import credits
from app.services.requests.access import trial_code

if get_settings().environment != "local":
    sys.exit("local database only")
n = int(time.time()) % 10_000_000
now = datetime.now(UTC)


def company(db: Session, k: int, name: str, town: tuple[str, str], hourly: int, windows: int) -> str:
    siret = f"8{k}{n:07d}00011"
    org = Organization(
        siren=siret[:9], siret=siret, name=name, legal_form="SARL", address_line="3 rue des Ateliers",
        postal_code=town[0], city=town[1], department=town[0][:2], phone="04 77 00 00 00",
        contact_email=f"demande{k}-{n}@example.fr", signatory_name="Sam Exemple", signatory_role="Gérance",
    )
    db.add(org)
    db.flush()
    credits.assign_plan(db, org, credits.default_plan(db))
    org.modules = ["veille", "reponse", "crm", "demandes"]
    email = f"demande{k}-{n}@example.fr"
    db.add_all([
        User(org_id=org.id, email=email, full_name="Sam Exemple", role="org_admin", email_verified_at=now,
             password_hash=hash_password("correct-horse-battery"), terms_accepted_at=now, terms_version=TERMS_VERSION),
        CompanyProfile(org_id=org.id, trades=["nettoyage_locaux", "vitrerie"]),
        PricingRates(org_id=org.id, hourly_rate_cents=hourly),
        ProductivityRate(org_id=org.id, name="Salles de classe", m2_per_hour=Decimal(300)),
    ])
    if windows:
        db.add(PriceService(org_id=org.id, name="Vitrerie", unit="passage", price_cents=windows))
    return email


with Session(get_engine()) as db:
    # what an earlier play left
    db.execute(delete(ClientRequest))
    db.execute(delete(Organization).where(Organization.contact_email.like("demande%-%@example.fr")))
    school = company(db, 1, "Net Loire", ("42230", "Roche-la-Molière"), 2600, 32000)
    cheap = company(db, 2, "Éclat Forez", ("42000", "Saint-Étienne"), 2300, 0)
    org = db.query(Organization).filter_by(contact_email=school).one()
    client = CrmClient(org_id=org.id, name="École Marcel-Pagnol", kind="public", city="Firminy")
    db.add(client)
    db.flush()
    db.add(Quote(
        org_id=org.id, client_id=client.id, title="Entretien de l'école", stage="accepted", status="ready",
        year=now.year, seq=1, custom_number=f"D-{now.year}-0001", total_ht_cents=1_140_000,
        sent_at=now - timedelta(days=60), decided_at=now - timedelta(days=50), issued_on=date.today() - timedelta(days=60),
    ))
    out = {"school": school, "cheap": cheap, "url": f"{get_settings().app_base_url}/demande?essai={trial_code()}"}
    if "--admin" in sys.argv:
        admin = PlatformAdmin(email=f"essai-{n}@pilao.fr", full_name="Essai", totp_confirmed_at=now, recovery_codes=[])
        db.add(admin)
        db.flush()
        out["admin"] = new_token()
        out["cookie"] = get_settings().admin_session_cookie_name
        db.add(PlatformAdminSession(admin_id=admin.id, token_hash=hash_token(out["admin"]), expires_at=now + timedelta(hours=2)))
    db.commit()
print(json.dumps(out))
