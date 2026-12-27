"""The company's papers, its people and its settings, by the assistant (ADR-097). Passwords, the
closing of the account and the exports of its data stay on the screen."""

from collections.abc import Callable
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import EmailStr, Field, StringConstraints, ValidationError
from sqlalchemy import select

from app.db.models import (
    ComplianceDocument,
    File,
    KnowledgeDocument,
)
from app.domain.assistant import long_day
from app.domain.numbering import Series, YearStyle
from app.exports.commercial_docx import Template
from app.exports.dc_forms import proof_label
from app.schemas.assistant import ToolOut
from app.schemas.crm_billing import BillingSettingsIn, VatRegime
from app.schemas.document_settings import SERIES_FR, DocumentSettingsIn
from app.schemas.knowledge import DocumentKind
from app.schemas.members import InviteIn, Role
from app.schemas.vault import ConfirmIn
from app.schemas.vault import Kind as PaperKind
from app.services import (
    crm_billing_settings,
    dce_retrieval,
    document_settings,
    knowledge,
    members,
    vault,
)
from app.services.assistant import consent
from app.services.assistant.arguments import Arguments, Day, Figure, Maybe, Text, Words
from app.services.assistant.asker import Asker
from app.services.assistant.clients import misspelled
from app.services.assistant.company_details import PROFILE, write_done
from app.services.assistant.facts import said
from app.services.assistant.records import ask_for, choose, refused

PAPERS = "/coffre-fort"
OLD_MEMOIRS = "/documents"
PEOPLE = f"{PROFILE}?onglet=utilisateurs"
DOCUMENTS = f"{PROFILE}?onglet=facturation"
# ---------- the papers: the vault, the old memoirs --------------------------------------------


class PaperStep(Arguments):
    what: Words = Field(description="Le document : son type (« URSSAF ») ou son nom.")
    step: Literal["confirm", "reread", "kind", "delete"] = Field(
        description="confirm : valider une attestation, avec ses dates ; reread : la relire ; "
        "kind : le type d'un ancien mémoire ; delete."
    )
    paper: PaperKind | None = Field(default=None, description="confirm : son type, s'il est faux.")
    valid_until: Day | None = None
    issued_at: Day | None = None
    issuer: Words | None = Field(default=None, description="Qui l'a délivrée.")
    person: Words | None = Field(
        default=None, description="L'attestation d'une personne (SST, CACES…) : qui."
    )
    training: Words | None = Field(default=None, description="… et sa formation : « SST ».")
    kind: DocumentKind | None = Field(
        default=None,
        description="memoir_template : le plan type ; past_memoir : un ancien mémoire ; "
        "qse_policy ; technical_sheet : une fiche technique ; other.",
    )


KNOWLEDGE = {
    "memoir_template": "plan type",
    "past_memoir": "ancien mémoire",
    "qse_policy": "politique qualité, sécurité, environnement",
    "technical_sheet": "fiche technique",
    "other": "autre document",
}


def _papers(ask: Asker) -> list[tuple[ComplianceDocument | KnowledgeDocument, str]]:
    rows: list[tuple[ComplianceDocument | KnowledgeDocument, str]] = [
        (doc, f"{proof_label(doc)} ({name})")
        for doc, name in ask.db.execute(
            select(ComplianceDocument, File.filename)
            .join(File, File.id == ComplianceDocument.file_id)
            .order_by(ComplianceDocument.created_at)
        )
    ]
    olds = ask.db.scalars(select(KnowledgeDocument).order_by(KnowledgeDocument.created_at))
    rows += [(doc, f"{doc.title} ({KNOWLEDGE.get(doc.kind, doc.kind)})") for doc in olds]
    return rows


def _confirm(ask: Asker, doc: ComplianceDocument, name: str, args: PaperStep) -> ToolOut:
    given = said(
        kind=args.paper,
        valid_until=args.valid_until,
        issued_at=args.issued_at,
        issuer=args.issuer,
        person_name=args.person,
        training=args.training,
    )
    kept = {f: getattr(doc, f) for f in ConfirmIn.model_fields}
    try:
        data = ConfirmIn(**kept | given)
    except ValidationError as exc:
        return misspelled(exc)
    if data.valid_until is not None and args.valid_until is None and doc.confirmed_at is None:
        # the date the AI read commits the company: the person says it is the right one
        day = long_day(data.valid_until)
        waits = consent.first(ask, f"« {name} » est valable jusqu'au {day} ?", "paper", doc.id, day)
        if waits is not None:
            return waits
    vault.confirm(ask.db, ask.org, ask.user, doc, data)
    return write_done(f"« {name} » est validé.", PAPERS, jusqu_au=long_day(data.valid_until))


def manage_paper(ask: Asker, args: PaperStep) -> ToolOut:
    found = choose(_papers(ask), args.what, lambda row: row[1], "Quel document ?")
    if isinstance(found, ToolOut):
        return found
    doc, name = found
    proof = isinstance(doc, ComplianceDocument)
    screen = PAPERS if proof else OLD_MEMOIRS
    if args.step == "delete":
        waits = consent.first(ask, f"Je supprime définitivement « {name} » ?", "paper", doc.id)
        if waits is not None:
            return waits
        if isinstance(doc, ComplianceDocument):
            vault.delete_document(ask.db, ask.user, doc, ask.means.storage)
        else:
            knowledge.delete_document(ask.db, ask.user, doc, ask.means.storage)
        return write_done(f"« {name} » est supprimé.", screen)
    if args.step == "reread":
        if isinstance(doc, ComplianceDocument):
            vault.reread(ask.db, doc, ask.queue)
        else:
            knowledge.reindex_document(ask.db, doc, ask.queue)
        return write_done(f"Pilao relit « {name} » : une minute.", screen)
    if args.step == "confirm":
        if not isinstance(doc, ComplianceDocument):
            return ask_for("C'est un document de l'entreprise, pas une attestation : quel type ?")
        return _confirm(ask, doc, name, args)
    if isinstance(doc, ComplianceDocument):
        return ask_for("C'est une attestation : quelles sont ses dates ?")
    if args.kind is None:
        return ask_for("Quel type de document ?", choix=list(KNOWLEDGE.values()))
    knowledge.change_kind(ask.db, ask.user, doc, args.kind)
    return write_done(f"« {doc.title} » est noté : {KNOWLEDGE[args.kind]}.", screen)


# ---------- the people who use Pilao ----------------------------------------------------------


class Members(Arguments):
    step: Literal["list", "invite", "resend", "change", "remove"] = Field(
        description="Les utilisateurs de Pilao dans l'entreprise. resend : renvoyer l'invitation ; "
        "change : le rôle ou « Voit les prix » ; remove : retirer son accès."
    )
    who: Words | None = Field(default=None, description="Son nom ou son adresse e-mail.")
    email: Words | None = Field(default=None, description="invite : son adresse e-mail.")
    name: Words | None = Field(default=None, description="invite : son nom.")
    role: Role | None = Field(
        default=None, description="org_admin : administrateur ; org_member : collaborateur."
    )
    prices: Maybe = Field(default=None, description="Voit les prix, ou non.")


_ROLES = {"org_admin": "administrateur", "org_member": "collaborateur"}
_PRICES = {True: "avec les prix", False: "sans voir les prix"}


def _invite(ask: Asker, args: Members) -> ToolOut:
    email = args.email or (args.who if args.who and "@" in args.who else None)
    if email is None:
        return ask_for("À quelle adresse e-mail envoyer l'invitation ?")
    role: Role = args.role or "org_member"
    prices = args.prices is not False
    try:
        data = InviteIn(email=email, role=role, full_name=args.name, sees_prices=prices)
    except ValidationError as exc:
        return misspelled(exc)
    rights = _ROLES[role] + ("" if role == "org_admin" else f", {_PRICES[prices]}")
    who = f"{args.name}, {data.email}" if args.name else str(data.email)
    question = f"Pilao envoie une invitation à {who} ({rights}) ?"
    waits = consent.first(ask, question, "invite", str(data.email), rights)
    if waits is not None:
        return waits
    members.invite(ask.db, ask.user, ask.org, data, ask.means.mailer)
    return write_done(f"Invitation envoyée à {data.email}.", PEOPLE)


def manage_members(ask: Asker, args: Members) -> ToolOut:
    people = members.list_members(ask.db, ask.user)
    if args.step == "list":
        told = [
            said(
                nom=m.full_name,
                e_mail=m.email,
                role=_ROLES.get(m.role, m.role),
                voit_les_prix="oui" if m.sees_prices else "non",
                etat="invité, pas encore venu" if m.last_login_at is None else None,
            )
            for m in people
        ]
        return ToolOut(ok=True, facts={"utilisateurs": told}, open=PEOPLE)
    if ask.user.role != "org_admin":
        return refused("Seul un administrateur de l'entreprise gère les utilisateurs.")
    if args.step == "invite":
        return _invite(ask, args)
    one = choose(people, args.who, lambda m: f"{m.full_name or ''} {m.email}".strip(), "Qui ?")
    if isinstance(one, ToolOut):
        return one
    who = one.full_name or one.email
    if args.step == "resend":
        waits = consent.first(ask, f"Je renvoie l'invitation à {one.email} ?", "resend", one.id)
        if waits is not None:
            return waits
        members.resend(ask.db, ask.user, ask.org, one.id, ask.means.mailer)
        return write_done(f"Invitation renvoyée à {one.email}.", PEOPLE)
    if args.step == "remove":
        question = f"Je retire l'accès de {who} à Pilao ?"
        waits = consent.first(ask, question, "remove_member", one.id)
        if waits is not None:
            return waits
        members.remove(ask.db, ask.user, one.id)
        return write_done(f"{who} n'a plus accès à Pilao.", PEOPLE)
    if args.role is None and args.prices is None:
        return ask_for(f"Que faut-il changer pour {who} : son rôle, ou « Voit les prix » ?")
    prices = args.prices
    if (args.role or one.role) == "org_admin" and prices is not None:
        if not prices:
            return refused("Un administrateur voit toujours les prix.")
        prices = None  # they come with the role
        if args.role is None:
            return refused(f"{who} est administrateur : les prix sont déjà visibles.")
    parts = [_ROLES[args.role]] if args.role else []
    parts += [_PRICES[prices]] if prices is not None else []
    text = ", ".join(parts)
    waits = consent.first(ask, f"{who} devient : {text} ?", "member", one.id, text)
    if waits is not None:
        return waits
    if args.role is not None:
        members.change_role(ask.db, ask.user, one.id, args.role)
    if prices is not None:
        members.set_sees_prices(ask.db, ask.user, one.id, prices)
    return write_done(f"C'est fait : {who}, {text}.", PEOPLE)


# ---------- the settings ----------------------------------------------------------------------


class DocumentSettingsStep(Arguments):
    step: Literal["show", "change"]
    template: Template | None = Field(default=None, description="Le modèle des documents.")
    series: Series | None = Field(default=None, description="De quels numéros on parle.")
    prefix: Words | None = Field(default=None, description="Le début de ces numéros : « EG ».")
    next_number: int | None = Field(default=None, ge=1, le=9_999_999, description="Le prochain.")
    year: YearStyle | None = Field(default=None, description="L'année dans les numéros.")
    digits: int | None = Field(default=None, ge=3, le=8, description="Le nombre de chiffres.")
    line_numbers: Maybe = Field(default=None, description="Numéroter les lignes.")
    section_totals: Maybe = Field(default=None, description="Sous-total par partie.")
    validity_days: int | None = Field(default=None, ge=1, le=365, description="D'un devis.")
    vat_percent: Figure | None = Field(default=None, ge=0, le=100, description="D'un devis.")
    deposit_percent: Figure | None = Field(default=None, ge=0, le=100, description="L'acompte.")
    terms: Text | None = Field(default=None, description="La mention du bas des devis.")
    payment_methods: Text | None = Field(default=None, description="« Virement, chèque ».")


def _percent(value: Decimal | None) -> int | None:
    return None if value is None else round(value * 100)


def _changed(
    ask: Asker, title: str, told: dict[str, Any], deed: str, save: Callable[[], object]
) -> ToolOut:
    """A setting changes every document to come: said back first, then written."""
    text = ", ".join(f"{k} : {v}" for k, v in told.items())
    waits = consent.first(ask, f"Je change {title} ({text}) ?", deed, text)
    if waits is not None:
        return waits
    save()
    return write_done(f"C'est enregistré dans {title}.", DOCUMENTS, **told)


def change_document_settings(ask: Asker, args: DocumentSettingsStep) -> ToolOut:
    now = document_settings.get_settings(ask.db, ask.org)
    if args.step == "show":
        facts = said(
            modele=now.template,
            prochains_numeros={
                name: getattr(now, key).next_number for key, name in SERIES_FR.items()
            },
            validite_des_devis=f"{now.quote_validity_days} jours",
            tva_des_devis=f"{Decimal(now.quote_vat_bp) / 100:g} %",
            acompte=f"{Decimal(now.quote_deposit_bp) / 100:g} %" if now.quote_deposit_bp else None,
            mention=now.quote_terms,
            paiement=now.payment_methods,
        )
        return ToolOut(ok=True, facts=facts, open=DOCUMENTS)
    if (args.prefix or args.next_number) and args.series is None:
        return ask_for("Les numéros de quoi ?", choix=list(SERIES_FR.values()))
    given = said(
        template=args.template,
        number_year=args.year,
        number_digits=args.digits,
        line_numbers=args.line_numbers,
        section_totals=args.section_totals,
        quote_validity_days=args.validity_days,
        quote_vat_bp=_percent(args.vat_percent),
        quote_deposit_bp=_percent(args.deposit_percent),
        quote_terms=args.terms,
        payment_methods=args.payment_methods,
    )
    kept = {f: getattr(now, f) for f in DocumentSettingsIn.model_fields if f not in SERIES_FR}
    lists: dict[str, Any] = {name: {"prefix": getattr(now, name).prefix} for name in SERIES_FR}
    if args.series is not None:
        lists[args.series] |= said(prefix=args.prefix, next=args.next_number)
    try:
        data = DocumentSettingsIn(**kept | lists | given)
    except ValidationError as exc:
        return misspelled(exc)
    told = said(
        modèle=args.template,
        **{f"numéros des {SERIES_FR[args.series]}": _number(args)} if args.series else {},
        année=args.year,
        chiffres=args.digits,
        validité=f"{args.validity_days} jours" if args.validity_days else None,
        TVA=f"{args.vat_percent:g} %" if args.vat_percent is not None else None,
        acompte=f"{args.deposit_percent:g} %" if args.deposit_percent is not None else None,
        mention=args.terms,
        paiement=args.payment_methods,
    )
    if args.line_numbers is not None:
        told["lignes numérotées"] = "oui" if args.line_numbers else "non"
    if args.section_totals is not None:
        told["sous-totaux"] = "oui" if args.section_totals else "non"
    if not told:
        return ask_for("Que faut-il changer dans les devis et factures ?")
    save = lambda: document_settings.save_settings(ask.db, ask.user, ask.org, data, ask.queue)
    return _changed(ask, "les réglages des devis et factures", told, "documents", save)


def _number(args: DocumentSettingsStep) -> str | None:
    parts = [args.prefix, f"à partir de {args.next_number}" if args.next_number else None]
    return " ".join(p for p in parts if p) or None


class BillingSettingsStep(Arguments):
    step: Literal["show", "change"]
    iban: Words | None = None
    bic: Words | None = None
    vat_number: Words | None = Field(default=None, description="Numéro de TVA.")
    capital: Words | None = None
    registry: Words | None = Field(default=None, description="« RCS Lyon 732 829 320 ».")
    payment_days: int | None = Field(default=None, ge=0, le=60, description="Le délai.")
    vat_regime: VatRegime | None = Field(
        default=None, description="franchise : la TVA n'est pas facturée."
    )
    insurer: Words | None = Field(default=None, description="L'assurance professionnelle.")
    mediator: Text | None = Field(default=None, description="Le médiateur de la consommation.")
    penalties: Words | None = Field(default=None, description="Les pénalités de retard.")
    footer: Text | None = Field(default=None, description="Le bas des factures.")
    products_markup_percent: Figure | None = Field(default=None, ge=0, le=1000)


def change_billing_settings(ask: Asker, args: BillingSettingsStep) -> ToolOut:
    now = crm_billing_settings.get_settings(ask.db, ask.user)
    if args.step == "show":
        facts = said(
            iban=now.iban,
            bic=now.bic,
            numero_de_tva=now.vat_number,
            immatriculation=now.registry,
            capital=now.capital,
            delai_de_paiement=f"{now.payment_days} jours",
            tva="non facturée (franchise)" if now.vat_regime == "franchise" else "facturée",
            assurance=now.insurer,
            mediateur=now.mediator,
            prochain_numero=now.next_number,
        )
        return ToolOut(ok=True, facts=facts, open=DOCUMENTS)
    given = said(
        iban=args.iban,
        bic=args.bic,
        vat_number=args.vat_number,
        capital=args.capital,
        registry=args.registry,
        payment_days=args.payment_days,
        vat_regime=args.vat_regime,
        insurer=args.insurer,
        mediator=args.mediator,
        penalty_text=args.penalties,
        footer=args.footer,
        products_markup_bp=_percent(args.products_markup_percent),
    )
    if not given:
        return ask_for("Que faut-il changer dans la facturation ?")
    kept = {f: getattr(now, f) for f in BillingSettingsIn.model_fields}
    try:
        data = BillingSettingsIn(**kept | given)
    except ValidationError as exc:
        return misspelled(exc)
    told = said(
        IBAN=data.iban if args.iban else None,
        BIC=data.bic if args.bic else None,
        TVA=data.vat_number if args.vat_number else None,
        capital=args.capital,
        immatriculation=args.registry,
        délai=f"{args.payment_days} jours" if args.payment_days is not None else None,
        régime={"normal": "TVA facturée", "franchise": "TVA non facturée"}.get(
            args.vat_regime or ""
        ),
        assurance=args.insurer,
        médiateur=args.mediator,
        pénalités=args.penalties,
        pied=args.footer,
        marge=(
            f"{args.products_markup_percent:g} % sur les produits"
            if args.products_markup_percent is not None
            else None
        ),
    )
    save = lambda: crm_billing_settings.save_settings(ask.db, ask.user, data)
    return _changed(ask, "les réglages de la facturation", told, "billing", save)


class RobotStep(Arguments):
    step: Literal["show", "change"]
    mode: Literal["identified", "anonymous"] | None = Field(
        default=None,
        description="identified : au nom de l'entreprise, elle est prévenue des modifications ; "
        "anonymous.",
    )
    first_name: Words | None = Field(default=None, description="Le contact donné à l'acheteur.")
    last_name: Words | None = None
    email: Annotated[EmailStr, StringConstraints(max_length=200)] | None = None


def dce_robot(ask: Asker, args: RobotStep) -> ToolOut:
    mode, contact = dce_retrieval.settings_for(ask.org)
    names = {"identified": "au nom de l'entreprise", "anonymous": "anonymement"}
    if args.step == "show":
        who = " ".join(x for x in (contact.first_name, contact.last_name) if x)
        facts = said(
            recuperation=names.get(mode or "", "pas encore choisie"),
            contact=who or None,
            e_mail=contact.email,
        )
        return ToolOut(ok=True, facts=facts, open=PROFILE)
    mode = args.mode or mode
    new = dce_retrieval.Contact(
        args.first_name or contact.first_name,
        args.last_name or contact.last_name,
        args.email or contact.email,
    )
    told = said(
        récupération=names[args.mode] if args.mode else None,
        contact=" ".join(x for x in (args.first_name, args.last_name) if x) or None,
        adresse=args.email,
    )
    if not told:
        return ask_for("Récupérer les DCE au nom de l'entreprise, ou anonymement ?")
    save = lambda: dce_retrieval.save_settings(ask.db, ask.user, ask.org, mode, new)
    out = _changed(ask, "la récupération des DCE", told, "robot", save)
    return out.model_copy(update={"open": PROFILE}) if out.ok else out
