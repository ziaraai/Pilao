"""Around the dossiers, for the assistant (ADR-075): the notices of the watch, the company's
papers and their dates, its profile."""

from typing import Any
from urllib.parse import urlencode

from sqlalchemy import select

from app.db.models import CompanyPerson, CompanyReference
from app.domain.assistant import euros, long_day
from app.domain.headcount import notice
from app.exports.dc_forms import proof_label
from app.schemas.assistant import CardOut, ToolOut
from app.services import company_data, company_facts, credits, dce_share, tenders
from app.services import profile as profile_svc
from app.services import vault as vault_svc
from app.services.assistant import arguments as arg
from app.services.assistant.asker import Asker
from app.services.assistant.facts import moment, said
from app.services.headcount import team_of

ROWS = 10
FEW = 3  # as many notices or fewer: each one is told in full
TEXT = 700
_STATES = {
    "valid": "valide",
    "expiring": "expire bientôt",
    "expired": "expiré",
    "mismatch": "au nom d'une autre entreprise",
    "pending_review": "à confirmer",
}


def _status(status: str) -> dict[str, str]:
    return {} if status == "new" else {"statut": status}


def notices(ask: Asker, args: arg.Notices) -> ToolOut:
    found, _ = tenders.list_matches(
        ask.db,
        tenders.MatchFilter(status=args.state or "new", q=args.words, deadline_before=args.end),
    )
    shown = found[:ROWS]
    kept = dce_share.available(ask.db, [t.id for _, t in shown])
    full = len(found) <= FEW
    rows = [
        said(
            objet=t.title,
            acheteur=t.buyer_name,
            date_limite=moment(t.deadline_at),
            departements=t.departments,
            montant_estime_ht=euros(t.estimated_amount_cents),
            note=f"{m.score}/100" if m.score is not None else None,
            pourquoi=m.explanation,
            dce_disponible_dans_pilao=True if t.id in kept else None,
            dossier_ouvert=True if m.bid_id else None,
            description=(t.description or "")[:TEXT] if full else None,
            lots=[str(lot.get("title") or "") for lot in t.lots or []][:ROWS] if full else None,
        )
        for m, t in shown
    ]
    asked = {"q": args.words, "statut": args.state if args.state != "new" else None}
    query = urlencode({k: v for k, v in asked.items() if v})
    return ToolOut(
        ok=True,
        facts={"nombre": len(found), "annonces": rows},
        open=f"/annonces?{query}" if query else "/annonces",
        cards=[
            CardOut(
                kind="notice",
                id=t.id,
                title=t.title,
                detail=" · ".join(x for x in (t.buyer_name, moment(t.deadline_at)) if x),
                href="/annonces?" + urlencode({"q": t.title[:80]} | _status(m.status)),
            )
            for m, t in shown[:5]
        ],
    )


def company(ask: Asker, args: arg.Company) -> ToolOut:
    if args.part == "papers":
        return ToolOut(ok=True, facts=_papers(ask), open="/coffre-fort")
    return ToolOut(ok=True, facts=_profile(ask), open="/profil")


def _papers(ask: Asker) -> dict[str, Any]:
    summary = vault_svc.summary(ask.db, ask.org, ask.today)
    documents = vault_svc.documents(ask.db, ask.org, ask.today)
    return said(il_manque=[m.label for m in summary.missing]) | {
        "documents": [
            said(
                document=proof_label(d),
                etat=_STATES.get(d.status, d.status),
                valable_jusqu_au=long_day(d.valid_until),
                jours_restants=d.days_left,
            )
            for d in documents
        ]
    }


def _leader(who: CompanyPerson) -> str:
    accord = "" if who.agreed else " (accord pour être nommé non noté)"
    return f"{company_data.PERSON_ROLES[who.role]} : {who.name}{accord}"


def _profile(ask: Asker) -> dict[str, Any]:
    data = company_data.company_data(ask.db, ask.org)
    own = profile_svc.get_or_create_profile(ask.db, ask.org)
    filled = profile_svc.compute_completeness(ask.db, ask.org, own)
    balance = credits.org_balance(ask.db, ask.org)
    revenues = [euros(round(r * 100)) for r in data["revenue_last_3_years_eur"] if r is not None]
    references = ask.db.scalars(
        select(CompanyReference).order_by(CompanyReference.year.desc().nulls_last())
    ).all()
    return said(
        nom=data["identity"]["name"],
        siret=data["identity"]["siret"],
        forme=data["identity"]["legal_form"],
        adresse=data["identity"]["address"],
        metiers=data["trades"],
        departements=data["departments"],
        chiffre_affaires_des_3_dernieres_annees=revenues if ask.prices else None,
        equipe=[f"{h['qualification']} : {h['count']}" for h in data["human_resources"]],
        effectif_total=ask.org.headcount,
        a_verifier=notice(team_of(ask.db, ask.org)),
        materiel=[
            f"{e['name']} : {e['quantity']}" if e.get("quantity") else e["name"]
            for e in data["equipment"]
        ][:20],
        encadrement=[_leader(p) for p in company_data.people(ask.db)],
        formations=[f"{t['training']} : {t['people']}" for t in data["trainings"]],
        produits=[
            f"{p['name']} ({p['brand']})" if p.get("brand") else p["name"] for p in data["products"]
        ][:20],
        engagements=[f"{f['label']} : {f['value']}" for f in data["commitments"]],
        autres_informations=[f"{f['label']} : {f['value']}" for f in data["other_facts"]],
        certifications=[c["name"] for c in data["certifications"]],
        references=[
            said(client=r.client_name, objet=r.title, annee=r.year) for r in references[:ROWS]
        ],
        nombre_de_references=len(references),
        profil_rempli=f"{filled.pct} %",
        il_manque_au_profil=filled.missing,
        il_manque_pour_les_appels_d_offres=[
            f"{e.label} ({e.detail})" if e.detail else e.label
            for e in company_facts.essentials_of(ask.db, ask.org, ask.today).items
            if not e.done
        ],
        credits_restants=balance.total,
    )
