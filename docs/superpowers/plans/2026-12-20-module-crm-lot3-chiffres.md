# Module CRM, lot 3 (Chiffres) — plan

> **Pour l'exécution :** utiliser superpowers:subagent-driven-development ou superpowers:executing-plans,
> tâche par tâche. Les cases `- [ ]` servent au suivi.

**But :** facturer depuis le CRM (contrat chaque mois, devis par acompte, situation et solde, chantier au temps
passé, facture libre, avoir), en Factur-X, encaisser et relancer en un clic, puis voir le chiffre d'affaires, la
marge réelle et les heures pour la paie.

**Architecture :** nouvelles tables `crm_invoices`, `crm_invoice_payments`, `crm_invoice_reminders`,
`org_billing_settings` sous `org_id` (migration `0040`). Règles pures dans `app/domain/crm_billing.py`
(montants, TVA par taux, périodes, numéros, états, mentions) et `app/domain/crm_payroll.py` (nuit, dimanche,
fériés). Services : `crm_billing_settings`, `crm_invoices` (brouillons, émission, paiements, avoir, copie),
`crm_invoice_sources` (contrat, devis, chantier), `crm_invoice_files` (Word → PDF/A-3 + XML Factur-X, dans le
worker), `crm_invoice_mail` (envoi, relances), `crm_invoice_exports`, `crm_stats`, `crm_payroll`. Routes
`/crm/...` gardées par `require_module("crm")`. Une tâche de nuit prépare les brouillons des contrats. Côté
écran : `app/(app)/crm/factures`, `app/(app)/crm/statistiques`, onglet « Facturation » du Profil, onglet
« Heures » de l'Équipe, vue « Mois » du Planning, cartes sur devis, contrat, chantier, client et tableau de bord.

**Technique :** FastAPI, SQLAlchemy 2, Alembic, Pydantic v2, RQ (cron), PostgreSQL ; `factur-x` (XML validé
par le schéma XSD EN 16931, PDF/A-3 avec pièce jointe), `python-stdnum` (IBAN, n° de TVA) ; LibreOffice en
PDF/A-3 ; `openpyxl` ; Next.js (App Router), Tailwind, vitest ; Playwright pour le parcours.

**Conception :** `docs/superpowers/specs/2026-12-20-module-crm-lot3-chiffres-design.md`

## Règles communes (valent pour chaque tâche)

- Code, tables et API en anglais ; textes de l'écran, messages d'erreur et documentation en français.
- Toute table porte `org_id` (`OrgScoped`) ; toute requête passe par `ScopedDb`. Chaque route a un test qui
  prouve qu'une autre entreprise ne voit rien (404 ou liste vide) et un test `module_disabled` sans le CRM.
- Montants en centimes (`BigInteger` pour les totaux), HT sauf mention ; dates en UTC, jours en heure de Paris
  (`app.services.documents.PARIS`). Arrondi au centime « demi vers l'extérieur » (`ROUND_HALF_UP` de `Decimal`,
  `-0,5 → -1`), le même côté écran.
- Valeurs fixées : délai de paiement **30** jours par défaut (0 à 60) ; pénalités « trois fois le taux d'intérêt
  légal » par défaut ; indemnité de **40 €** (client entreprise ou public) ; taux de TVA permis **20 ; 10 ; 5,5 ;
  2,1 ; 0 %** (`VAT_RATES = (2000, 1000, 550, 210, 0)`) ; numéros `{préfixe}-{AAAA}-{NNNN}` (préfixe `F` par
  défaut, 1 à 10 lettres ou chiffres, jamais `AV`), avoirs `AV-{AAAA}-{NNNN}` ; **100** lignes au plus par
  facture ; brouillons de contrat pour les périodes dues depuis **31** jours au plus ; relance proposée à
  échéance **+7** puis **+21** jours ; nuit de **21 h à 6 h** (heure de Paris).
- Une facture émise ne change plus : le service refuse toute modification (409 `invoice_issued` « Une facture
  émise ne se modifie plus : annulez-la par un avoir. »). Seul un brouillon se supprime.
- Aucun e-mail sans un clic de l'utilisateur ; aucune route `/agent/...` ne touche aux factures ; aucun prix
  dans les réponses de l'agent (inchangé).
- Une mention obligatoire manquante n'est jamais inventée : elle bloque l'émission (règle 1 du projet).
- Une seule migration : `0040` (`down_revision = "0039"`). Aucun appel d'IA, aucun crédit dépensé.
- Python : `ruff`, `black`, `mypy` strict sur `app/`. Front : `eslint`, `prettier`, `strict`.
- Rien n'est poussé sans le « go » de l'utilisateur : un envoi met app.pilao.pro à jour.
- Commandes : `cd apps/api && uv run pytest <fichier> -q` ; `cd apps/web && pnpm test`.

## Points de vigilance (à tester, la conception ne les nomme pas)

1. **Brouillon de contrat supprimé.** La nuit suivante ne le recrée pas (`invoiced_through` ne recule jamais) ;
   l'utilisateur peut le refaire à la main — tâche 7.
2. **Avoir sur une facture déjà payée en partie.** Refusé tant que des paiements existent (pas d'avoir partiel
   dans ce lot), avec un message qui dit quoi faire — tâche 9.
3. **Ligne négative et Factur-X.** Une ligne de déduction (solde d'un devis, remise) s'écrit dans le XML en
   quantité négative et prix positif (EN 16931 interdit un prix net négatif) ; un avoir s'écrit en type 381
   avec des montants positifs — tâche 6.
4. **Pointage à cheval sur minuit, sur un dimanche ou au changement d'heure.** Les minutes de nuit, de dimanche
   et de jour férié se lisent en heure de Paris, minute par minute ; la durée totale est le temps réellement
   écoulé — tâche 13.
5. **Numéro réglé plus bas que le dernier émis.** Refusé (422) ; deux émissions simultanées ne prennent jamais
   le même numéro — tâches 3 et 5.

## Aides de test (dans `apps/api/tests/api/crm_helpers.py`, écrites par la tâche qui les utilise la première)

- `BILLING` (tâche 3, ci-dessous) ; `billing_ready(c)` : `PUT /profile/company` `{"name": "Entreprise 1",
  "legal_form": "SAS", "address_line": "12 rue des Lilas", "postal_code": "69003", "city": "Lyon"}` puis
  `PUT /crm/billing-settings` `BILLING` ; `invoice_client(c, name="Résidence Les Tilleuls", **fields) -> str` :
  entreprise, SIRET `73282932000074`, « 1 place Bellecour, 69002 Lyon » (tâche 3).
- `LINES`, `new_invoice(c, client_id, lines=LINES, **fields) -> str` (tâche 4) ; `issued(c, invoice_id) -> dict`
  (tâche 5) ; `ArchiveFake(error=None)` : `convert_archive` rend un vrai PDF d'une page (`pypdf.PdfWriter`,
  `add_blank_page(595, 842)`) ou lève `error` ; `downloaded_invoice(c, storage, invoice_id, fmt) -> tuple[bytes,
  str]` (contenu et `name=` de l'adresse signée) ; `ready_invoice(c, queue) -> dict` : émise puis
  `queue.drain_invoice_files(ArchiveFake())`, relue (tâche 6).
- `accepted_quote(c, queue, converter, client_id, lines=None) -> str` : devis du CRM (par défaut une ligne
  « Remise en état », forfait, 1 000 000), fichiers faits, étape `sent` puis `accepted` ; `sent_quote` existe
  déjà (`tests/api/test_crm_dashboard.py`) ; `project_from_quote(c, queue, converter, hour_price, hour_cost=None,
  hours="10") -> str` : client `invoice_client`, devis avec une ligne `heure`, accepté, chantier par
  `POST /crm/quotes/{id}/project` ; `bare_project(c) -> str` : chantier sans devis ; `clocked_visit(c, db, project,
  minutes, products=(), hourly_cost_cents=None, day="2027-01-10")` : un agent, un passage du chantier ce jour-là
  à 08:00, pointé `minutes` minutes, produits `(nom, coût, prix de vente | None, quantité)` utilisés (tâche 8).
- `contract_with_clocked_hours(c, db, minutes, hourly_cost_cents) -> str` : client `invoice_client`, contrat
  commencé le 1er janvier de l'année, passage pointé aujourd'hui (tâche 12) ; `clocked(c, db, agent_id, arrived,
  left | None) -> str` : un passage (contrat créé à la demande) pointé à ces instants (tâche 13).
- Lot 1 : `new_contract(c, client, **fields)` rend le **JSON** du contrat (on lit `["id"]`) ; `contract_body`.

---

### Task 1: les tables du lot 3, la migration 0040 et le menu

**Fichiers :**
- Créer : `apps/api/app/db/models/crm_billing.py` (exporté dans `app/db/models/__init__.py`)
- Modifier : `apps/api/app/db/models/crm.py`, `apps/api/app/db/models/crm_execution.py`, `apps/api/app/modules.py`,
  `apps/api/pyproject.toml` (+ `uv.lock`)
- Créer : `apps/api/alembic/versions/0040_crm_billing.py`
- Tests : `apps/api/tests/domain/test_modules.py`, `apps/api/tests/db/test_migrations.py` (existant)

**Interfaces :**
- Produit : modèles `OrgBillingSettings`, `CrmInvoice`, `CrmInvoicePayment`, `CrmInvoiceReminder` ; constantes
  `INVOICE_KINDS = ("contract", "quote", "project", "free", "credit")`, `INVOICE_STATUSES = ("draft", "issued",
  "cancelled")`, `PAYMENT_METHODS = ("transfer", "cheque", "cash", "card", "direct_debit")` ;
  `CrmContract.billing_timing`, `.engagement_number`, `.service_code`, `.vat_bp`, `.invoiced_through` ;
  `CrmProduct.price_cents` ; `CrmClient.vat_number` ; `BY_KEY["crm"].nav` (ci-dessous).

- [ ] **Étape 1 : écrire le test qui échoue**

```python
def test_the_crm_menu_has_the_figures() -> None:
    assert BY_KEY["crm"].nav == (
        "Tableau de bord", "Planning", "Clients", "Devis", "Contrats", "Chantiers",
        "Factures", "Statistiques", "Équipe",
    )
```

- [ ] **Étape 2 : le lancer, il échoue** — `uv run pytest tests/domain/test_modules.py -q` ; attendu : échec sur
  `nav`.

- [ ] **Étape 3 : dépendances, modèles, migration, menu**

- `uv add "factur-x>=7.10" "python-stdnum>=1.20"` ; `facturx` et `stdnum` rejoignent la liste `module = [...]`
  sans types de `[[tool.mypy.overrides]]` si mypy le demande.
- `modules.py` : `nav` ci-dessus ; `contents` reçoit « les factures (Factur-X), les paiements et les relances » et
  « les statistiques et les heures pour la paie » ; la description devient « Clients, devis, contrats,
  planning, chantiers et factures : la gestion de tous les jours. ».
- `org_billing_settings` (`IdMixin, TimestampMixin, OrgScoped`, unique `org_id`) : `vat_number`, `capital`,
  `registry`, `iban`, `bic`, `mediator`, `insurer`, `footer` text ; `payment_days` int not null défaut 30,
  contrainte 0–60 ; `penalty_text` text not null défaut « trois fois le taux d'intérêt légal » ; `vat_regime`
  text not null défaut `normal`, contrainte `normal`/`franchise` ; `vat_on_debits` bool défaut false ;
  `products_markup_bp` int not null défaut 0, contrainte 0–100 000 ; `invoice_prefix` text not null défaut `F` ;
  `start_year` int ; `start_seq` int, contrainte `≥ 1`.
- `crm_invoices` : `kind` (contrainte `INVOICE_KINDS`) ; `status` défaut `draft` (contrainte
  `INVOICE_STATUSES`) ; `series` text not null défaut `invoice`, contrainte `invoice`/`credit` ; `year`, `seq`
  int ; `number` text ; index uniques partiels (`org_id`, `series`, `year`, `seq`) et (`org_id`, `number`) quand
  non nuls ; `client_id` → `crm_clients` `RESTRICT` (index) ; `site_id` `SET NULL` ; `contract_id`, `quote_id`
  (→ `quotes`), `project_id` `SET NULL` (index chacun) ; `credited_invoice_id` → `crm_invoices` `RESTRICT`,
  unique quand non nul ; `quote_part` text, contrainte null ou `advance`/`progress`/`balance` ; `title` not null ;
  `period_start`, `period_end`, `issued_on`, `due_on` date ; `lines` JSONB not null défaut `[]` ; `note` text ;
  `total_ht_cents`, `total_vat_cents`, `total_ttc_cents` bigint not null défaut 0 ; `mentions` JSONB ;
  `engagement_number`, `service_code` text ; `reverse_charge` bool défaut false ; `file_status` text défaut
  `none`, contrainte `none`/`making`/`ready`/`error` ; `file_error` text ; `pdf_file_id`, `docx_file_id` →
  `files` `SET NULL` ; `sent_at` timestamptz, `sent_to` text, `sent_how` text (null ou
  `email`/`manual`/`chorus`) ; `created_by`, `issued_by` → `users` `SET NULL` ; index unique partiel
  (`contract_id`, `period_start`) quand `kind = 'contract' and status <> 'cancelled'`.
- `crm_invoice_payments` : `invoice_id` `CASCADE` (index) ; `paid_on` date not null ; `amount_cents` bigint,
  contrainte `> 0` ; `method` (contrainte `PAYMENT_METHODS`) ; `note` text ; `created_by`.
- `crm_invoice_reminders` : `invoice_id` `CASCADE` (index) ; `sent_at` timestamptz not null ; `sent_to` text not
  null ; `level` int not null, contrainte `≥ 1`.
- Colonnes : `crm_contracts.billing_timing` text not null défaut `end` (contrainte `end`/`start`),
  `engagement_number`, `service_code` text, `vat_bp` int not null défaut 2000 (0–10 000), `invoiced_through`
  date ; `crm_products.price_cents` int (contrainte null ou `≥ 0`) ; `crm_clients.vat_number` text.
- `downgrade` retire le tout dans l'ordre inverse.

- [ ] **Étape 4 : relancer** — `uv run pytest tests/domain/test_modules.py tests/db/test_migrations.py tests/api/test_crm_module.py -q` ; attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : tables de la facturation et migration 0040"`.

---

### Task 2: les règles de la facturation (fonctions pures)

**Fichiers :**
- Créer : `apps/api/app/domain/crm_billing.py`
- Test : `apps/api/tests/domain/test_crm_billing.py`

**Interfaces :**
- Produit :
  - `VAT_RATES: tuple[int, ...]` ; `round_cents(value: Decimal) -> int` (demi vers l'extérieur) ;
  - `line_total_cents(quantity: str | Decimal, price_cents: int) -> int` ;
  - `vat_breakdown(lines: Sequence[Mapping[str, Any]]) -> list[tuple[int, int, int]]` (taux, base, TVA ; taux
    décroissants ; une ligne porte `quantity`, `price_cents`, `vat_bp`) ;
  - `totals(lines) -> tuple[int, int, int]` (HT, TVA, TTC) ;
  - `Period = tuple[date, date]` ; `billing_period(day: date, billing: str) -> Period` (mois, trimestre ou année
    civils) ;
  - `period_amount(annual_price_cents: int, billing: str, period: Period, starts_on: date, last_day: date |
    None) -> tuple[int, int, int]` (montant, jours facturés, jours de la période) ;
  - `due_periods(*, starts_on: date, last_day: date | None, billing: str, timing: str, after: date | None,
    today: date, lookback_days: int = 31) -> list[Period]` ;
  - `quote_part_amount(part: str, *, agreed_cents: int, invoiced_cents: int, percent_bp: int | None,
    amount_cents: int | None) -> int` ;
  - `format_number(prefix: str, year: int, seq: int) -> str` ; `next_seq(last_seq: int | None, start_year:
    int | None, start_seq: int | None, year: int) -> int` ;
  - `InvoiceState = Literal["draft", "issued", "sent", "partly_paid", "paid", "cancelled"]` ;
    `invoice_state(status: str, sent_at: datetime | None, total_ttc_cents: int, paid_cents: int) ->
    InvoiceState` ; `is_late(state: InvoiceState, due_on: date | None, today: date) -> bool` ;
  - `reminder_due(due_on: date, today: date, sent: int) -> int | None` ;
  - `needs_capital(legal_form: str | None) -> bool` ;
  - `@dataclass(frozen=True) Missing(key: str, label: str)` ; `missing_mentions(seller: Mapping[str, Any],
    settings: Mapping[str, Any], buyer: Mapping[str, Any]) -> list[Missing]`.

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
def test_line_totals_round_half_away_from_zero() -> None:
    assert line_total_cents("2.5", 1999) == 4998
    assert line_total_cents("0.5", -1001) == -501
    assert line_total_cents(Decimal("3"), 1500) == 4500

def test_vat_is_counted_per_rate() -> None:
    lines = [
        {"quantity": "1", "price_cents": 10_000, "vat_bp": 2000},
        {"quantity": "2", "price_cents": 2_500, "vat_bp": 1000},
        {"quantity": "1", "price_cents": -1_000, "vat_bp": 2000},
    ]
    assert vat_breakdown(lines) == [(2000, 9_000, 1_800), (1000, 5_000, 500)]
    assert totals(lines) == (14_000, 2_300, 16_300)

def test_billing_periods() -> None:
    assert billing_period(date(2027, 2, 14), "monthly") == (date(2027, 2, 1), date(2027, 2, 28))
    assert billing_period(date(2027, 2, 14), "quarterly") == (date(2027, 1, 1), date(2027, 3, 31))
    assert billing_period(date(2027, 2, 14), "yearly") == (date(2027, 1, 1), date(2027, 12, 31))

def test_a_started_period_is_prorated_by_days() -> None:
    jan = (date(2027, 1, 1), date(2027, 1, 31))
    assert period_amount(1_200_000, "monthly", jan, date(2027, 1, 1), None) == (100_000, 31, 31)
    assert period_amount(1_200_000, "monthly", jan, date(2027, 1, 15), None) == (54_839, 17, 31)
    mar = (date(2027, 3, 1), date(2027, 3, 31))
    assert period_amount(1_200_000, "monthly", mar, date(2026, 1, 1), date(2027, 3, 10)) == (32_258, 10, 31)
    q1 = (date(2027, 1, 1), date(2027, 3, 31))
    assert period_amount(1_200_000, "quarterly", q1, date(2026, 1, 1), None) == (300_000, 90, 90)

def test_due_periods_at_the_end_or_the_start() -> None:
    kw = dict(starts_on=date(2027, 1, 15), last_day=None, billing="monthly", after=None)
    jan, feb = (date(2027, 1, 1), date(2027, 1, 31)), (date(2027, 2, 1), date(2027, 2, 28))
    assert due_periods(**kw, timing="end", today=date(2027, 1, 31)) == []
    assert due_periods(**kw, timing="end", today=date(2027, 2, 1)) == [jan]
    assert due_periods(**kw, timing="start", today=date(2027, 1, 15)) == [jan]
    assert due_periods(**kw, timing="start", today=date(2027, 2, 1)) == [jan, feb]
    assert due_periods(**{**kw, "after": date(2027, 1, 31)}, timing="start", today=date(2027, 2, 1)) == [feb]

def test_due_periods_stop_at_the_end_and_look_back_31_days() -> None:
    ended = due_periods(starts_on=date(2026, 1, 1), last_day=date(2027, 3, 10), billing="monthly",
                        timing="end", after=None, today=date(2027, 3, 11))
    assert ended == [(date(2027, 3, 1), date(2027, 3, 31))]
    old = due_periods(starts_on=date(2025, 1, 1), last_day=None, billing="monthly",
                      timing="end", after=None, today=date(2027, 6, 1))
    assert old == [(date(2027, 5, 1), date(2027, 5, 31))]

def test_quote_parts() -> None:
    kw = dict(agreed_cents=1_000_000, amount_cents=None)
    assert quote_part_amount("advance", invoiced_cents=0, percent_bp=3000, **kw) == 300_000
    assert quote_part_amount("progress", invoiced_cents=300_000, percent_bp=6000, **kw) == 300_000
    assert quote_part_amount("balance", invoiced_cents=600_000, percent_bp=None, **kw) == 400_000
    assert quote_part_amount("advance", agreed_cents=1_000_000, invoiced_cents=0, percent_bp=None,
                             amount_cents=250_000) == 250_000

def test_numbers() -> None:
    assert format_number("F", 2027, 1) == "F-2027-0001"
    assert next_seq(None, None, None, 2027) == 1
    assert next_seq(41, None, None, 2027) == 42
    assert next_seq(None, 2027, 118, 2027) == 118
    assert next_seq(130, 2027, 118, 2027) == 131
    assert next_seq(None, 2026, 118, 2027) == 1

def test_states_late_and_reminders() -> None:
    t = datetime(2027, 1, 12, 9, tzinfo=UTC)
    assert invoice_state("draft", None, 1000, 0) == "draft"
    assert invoice_state("issued", None, 1000, 0) == "issued"
    assert invoice_state("issued", t, 1000, 0) == "sent"
    assert invoice_state("issued", t, 1000, 400) == "partly_paid"
    assert invoice_state("issued", None, 1000, 1000) == "paid"
    assert invoice_state("cancelled", t, 1000, 0) == "cancelled"
    assert is_late("sent", date(2027, 2, 10), date(2027, 2, 11)) is True
    assert is_late("sent", date(2027, 2, 10), date(2027, 2, 10)) is False
    assert is_late("paid", date(2027, 2, 10), date(2027, 3, 1)) is False
    due = date(2027, 2, 10)
    assert reminder_due(due, date(2027, 2, 16), 0) is None
    assert reminder_due(due, date(2027, 2, 17), 0) == 1
    assert reminder_due(due, date(2027, 3, 2), 1) is None
    assert reminder_due(due, date(2027, 3, 3), 1) == 2
    assert reminder_due(due, date(2027, 4, 1), 2) is None

def test_mentions() -> None:
    seller = {"name": "Net Pro", "legal_form": "SAS", "address_line": "12 rue des Lilas",
              "postal_code": "69003", "city": "Lyon"}
    settings = {"vat_number": "FR44732829320", "capital": "10 000 €", "registry": "RCS Lyon",
                "vat_regime": "normal", "mediator": None}
    buyer = {"kind": "company", "address_line": "1 place Bellecour", "postal_code": "69002",
             "city": "Lyon", "siret": "73282932000074"}
    assert missing_mentions(seller, settings, buyer) == []
    keys = [m.key for m in missing_mentions({**seller, "legal_form": None},
                                            {**settings, "vat_number": None, "capital": None},
                                            {**buyer, "siret": None})]
    assert keys == ["legal_form", "vat_number", "client_siren"]
    franchise = {**settings, "vat_regime": "franchise", "vat_number": None}
    person = {**buyer, "kind": "individual", "siret": None}
    assert [m.key for m in missing_mentions(seller, franchise, person)] == ["mediator"]
    assert needs_capital("SAS") and needs_capital("sarl") and needs_capital("SASU")
    assert not needs_capital("EI") and not needs_capital(None)
    assert not needs_capital("Entreprise individuelle")
```

- [ ] **Étape 2 : les lancer, ils échouent** — `uv run pytest tests/domain/test_crm_billing.py -q` ; attendu :
  `ModuleNotFoundError`.

- [ ] **Étape 3 : écrire `app/domain/crm_billing.py`**

- `period_amount` : `plein = annuel ÷ {monthly: 12, quarterly: 4, yearly: 1}` ; jours facturés = jours de
  `[max(début, starts_on), min(fin, last_day)]` ; montant = `round_cents(plein × facturés ÷ jours de la période)`.
- `due_periods` : les périodes civiles qui touchent `[starts_on, last_day]` et commencent après `after` ; date due
  = lendemain de `min(fin, last_day)` (`end`) ou `max(début, starts_on)` (`start`) ; gardée si
  `today − lookback < due ≤ today`.
- `quote_part_amount` : acompte = `round_cents(convenu × %)` ou le montant donné ; situation =
  `round_cents(convenu × %) − déjà facturé` ; solde = `convenu − déjà facturé`. Le service vérifie
  `0 < montant ≤ reste`.
- `invoice_state` : `cancelled`/`draft` d'après `status` ; payé si `paid ≥ ttc > 0` ; en partie si `paid > 0` ;
  sinon `sent` si `sent_at`, sinon `issued`. `is_late` : `issued`/`sent`/`partly_paid` et `due_on < today`.
- `reminder_due` : 1 si `sent == 0` et `today ≥ due + 7` ; 2 si `sent == 1` et `today ≥ due + 21` ; sinon None.
- `needs_capital` : forme normalisée (majuscules, sans points) qui commence par `SARL`, `EURL`, `SAS`, `SA`,
  `SCI`, `SNC`, `SELARL`, `SCOP`, `SCA` ; « EI », « EIRL », « Entreprise individuelle », « micro » : non.
- `missing_mentions`, dans cet ordre et avec ces libellés : `company_address` « adresse de l'entreprise »,
  `legal_form` « forme juridique », `capital` « capital social » (si `needs_capital`), `registry` « RCS ou RM
  et ville », `vat_number` « n° de TVA intracommunautaire » (sauf franchise), `mediator` « médiateur de la
  consommation » (client particulier), `client_address` « adresse du client », `client_siren` « SIRET du
  client » (entreprise ou acheteur public).

- [ ] **Étape 4 : relancer** — attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : règles de la facturation"`.

---

### Task 3: les réglages de facturation et les nouveaux champs (API)

**Fichiers :**
- Créer : `apps/api/app/schemas/crm_billing.py` (partie réglages), `apps/api/app/services/crm_billing_settings.py`,
  `apps/api/app/routers/crm_invoices.py` (routes des réglages) ; modifier `apps/api/app/main.py`
- Modifier : `apps/api/app/schemas/crm.py` (client, contrat), `apps/api/app/schemas/crm_execution.py` (produit),
  `apps/api/app/services/crm_clients.py`, `crm_contracts.py`, `crm_team.py`
- Tests : `apps/api/tests/api/test_crm_billing_settings.py` ; aides dans `apps/api/tests/api/crm_helpers.py`

**Interfaces :**
- Produit :
  - `BillingSettingsIn(vat_number, capital, registry, iban, bic, payment_days: int = 30, penalty_text: str,
    vat_regime: Literal["normal", "franchise"] = "normal", vat_on_debits: bool = False, products_markup_bp: int = 0,
    mediator, insurer, invoice_prefix: str = "F", start_seq: int | None = None, footer)` ;
    `BillingSettingsOut(**champs, last_number: str | None, next_number: str)` ;
  - routes : `GET /crm/billing-settings`, `PUT /crm/billing-settings` ;
  - service : `settings_row(db, org_id) -> OrgBillingSettings` (les valeurs par défaut si aucune ligne, sans
    l'écrire) ; `last_seq(db, org_id, series: str, year: int) -> int | None` ;
  - `ClientIn/ClientOut.vat_number` ; `ProductIn/ProductOut.price_cents: int | None` ;
    `ContractIn/ContractOut.billing_timing: Literal["end", "start"] = "end"`, `engagement_number`,
    `service_code`, `vat_bp: int = 2000` (dans `VAT_RATES`) ;
  - aides de test : `BILLING` (dict valide ci-dessous), `billing_ready(c) -> None` (identité + réglages),
    `invoice_client(c, name="Résidence Les Tilleuls", **fields) -> str` (entreprise avec SIRET
    `73282932000074` et adresse).

```python
BILLING = {"vat_number": "FR44732829320", "capital": "10 000 €", "registry": "RCS Lyon",
           "iban": "FR7630006000011234567890189", "bic": "AGRIFRPP",
           "penalty_text": "trois fois le taux d'intérêt légal"}
```

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
def test_billing_settings_have_defaults(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    s = c.get("/crm/billing-settings").json()
    assert s["payment_days"] == 30 and s["vat_regime"] == "normal"
    assert s["penalty_text"] == "trois fois le taux d'intérêt légal"
    assert s["last_number"] is None and s["next_number"] == f"F-{paris_today().year}-0001"

def test_billing_settings_are_saved_and_cleaned(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    res = c.put("/crm/billing-settings", json={**BILLING, "iban": "fr76 3000 6000 0112 3456 7890 189",
                                                "vat_number": "fr 44 732829320", "invoice_prefix": "FA"})
    assert res.status_code == 200
    body = res.json()
    assert body["iban"] == "FR76 3000 6000 0112 3456 7890 189"
    assert body["vat_number"] == "FR44732829320"
    assert body["next_number"] == f"FA-{paris_today().year}-0001"

@pytest.mark.parametrize("field,value", [("iban", "FR7630006000011234567890188"),
    ("vat_number", "FR12345"), ("invoice_prefix", "AV"), ("invoice_prefix", "F/X"),
    ("payment_days", 61), ("bic", "AGRI")])
def test_bad_billing_values_are_refused(make_client, outbox, db, field, value) -> None:
    c = crm_company(make_client, outbox, db)
    assert c.put("/crm/billing-settings", json={**BILLING, field: value}).status_code == 422

def test_new_fields_of_clients_products_and_contracts(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    cl = new_client(c, "Résidence Les Tilleuls", vat_number="FR44732829320")
    assert c.get(f"/crm/clients/{cl}").json()["vat_number"] == "FR44732829320"
    p = c.post("/crm/products", json={"name": "Détergent", "unit": "litre", "cost_cents": 400,
                                      "price_cents": 650}).json()
    assert p["price_cents"] == 650
    k = c.post("/crm/contracts", json={**contract_body(cl), "billing_timing": "start",
                                        "engagement_number": "EJ-42", "service_code": "SERV1",
                                        "vat_bp": 1000}).json()
    assert (k["billing_timing"], k["engagement_number"], k["vat_bp"]) == ("start", "EJ-42", 1000)
    assert c.post("/crm/contracts", json={**contract_body(cl), "vat_bp": 1900}).status_code == 422

def test_billing_settings_stay_in_their_company(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    c.put("/crm/billing-settings", json=BILLING)
    c2 = crm_company(make_client, outbox, db, n=2)
    assert c2.get("/crm/billing-settings").json()["vat_number"] is None

def test_billing_settings_need_the_crm(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db, modules=("veille",))
    assert c.get("/crm/billing-settings").json()["error"]["code"] == "module_disabled"
```

- [ ] **Étape 2 : les lancer, ils échouent** — `uv run pytest tests/api/test_crm_billing_settings.py -q` ;
  attendu : 404 sur les routes, champs absents.

- [ ] **Étape 3 : écrire schémas, service et routes**

- IBAN : `stdnum.iban.validate` sur la forme compacte, rendu par groupes de 4 (`stdnum.iban.format`) ; BIC
  8 ou 11 caractères `[A-Z0-9]` ; n° de TVA : `stdnum.eu.vat.validate` (compact, majuscules), pour l'entreprise
  et le client ; préfixe : majuscules, `^[A-Z0-9]{1,10}$`, jamais `AV` ; textes vides → `None`, 1 000 caractères
  au plus (`footer`, `mediator`), 200 pour les autres.
- `start_seq` : enregistré avec `start_year = année de Paris` ; refusé (422 `number_passed` « La facture
  {dernier numéro} est déjà émise : choisissez un numéro plus grand. ») s'il n'est pas au-dessus du dernier
  `seq` émis cette année (le test de ce refus est à la tâche 5, faute de facture émise ici).
- `next_number` = `format_number(préfixe, année, next_seq(last_seq, start_year, start_seq, année))`.
- `vat_bp` d'un contrat refusé hors `VAT_RATES` (422). Le journal d'audit garde `crm.billing_settings`.

- [ ] **Étape 4 : relancer** — attendu : tout passe, ainsi que `tests/api/test_crm_clients.py
  tests/api/test_crm_contracts.py tests/api/test_crm_team.py`.

- [ ] **Étape 5 : commit** — `git commit -m "crm : réglages de facturation, TVA du client, prix de vente"`.

---

### Task 4: les brouillons de facture et la liste (API)

**Fichiers :**
- Créer : `apps/api/app/services/crm_invoices.py` ; compléter `apps/api/app/schemas/crm_billing.py` et
  `apps/api/app/routers/crm_invoices.py`
- Test : `apps/api/tests/api/test_crm_invoices.py` ; aides `new_invoice`, `LINES` dans `crm_helpers.py`

**Interfaces :**
- Consomme : `totals`, `vat_breakdown`, `invoice_state`, `is_late`, `reminder_due`, `missing_mentions` (tâche 2) ;
  `settings_row` (tâche 3).
- Produit :
  - `InvoiceLineIn(label: str (1–300), unit: str (dans PRICE_UNITS), quantity: Decimal (> 0, 3 décimales),
    price_cents: int (−10¹¹…10¹¹), vat_bp: int (VAT_RATES))` ; stockée
    `{label, unit, quantity: str, price_cents, vat_bp, origin, flag}` (`origin` : `free`, `contract`, `quote`,
    `deduction`, `hours`, `product`, `credit` ; `flag` : `None` ou `no_price`) ;
  - `InvoiceIn(client_id, site_id: UUID | None, title (1–300), period_start, period_end: date | None,
    lines: list[InvoiceLineIn] (1–100), note: str | None (≤ 2000), engagement_number, service_code (≤ 100),
    reverse_charge: bool = False)` ;
  - `InvoiceOut(id, kind, status, state, late: bool, number, title, client_id, client_name, client_kind, site_id,
    contract_id, quote_id, project_id, credited_invoice_id, credit_note_id, credited_number, quote_part,
    period_start, period_end, issued_on, due_on, lines: list[InvoiceLineOut], vat: list[VatRowOut(vat_bp,
    base_cents, vat_cents)], total_ht_cents, total_vat_cents, total_ttc_cents, paid_cents, remaining_cents, note,
    engagement_number, service_code, reverse_charge, file_status, file_error, sent_at, sent_to, sent_how,
    missing: list[MissingOut(key, label, href)], payments: list[PaymentOut], reminders: list[ReminderOut],
    reminder_due: int | None, created_at)` ;
  - `InvoiceItemOut(id, kind, state, late, number, title, client_id, client_name, issued_on, due_on,
    total_ht_cents, total_ttc_cents, remaining_cents, created_at)` ;
    `InvoicesOut(stats: InvoiceStatsOut(draft_count, draft_ht_cents, to_collect_ttc_cents, late_count,
    late_ttc_cents, collected_month_cents), items)` ;
  - routes : `GET /crm/invoices` (`filter` : `draft`, `to_collect`, `late`, `paid`, `all` ; `q` ; `client_id`,
    `contract_id`, `quote_id`, `project_id`), `POST /crm/invoices` (facture libre, 201), `GET/PUT/DELETE
    /crm/invoices/{id}` ;
  - service : `get_invoice(db, id) -> CrmInvoice` ; `invoice_out(db, invoice, today) -> InvoiceOut` ;
    `one_invoice(db, id) -> InvoiceOut` ; `new_draft(db, user, client, *, kind, title, lines, **links) ->
    CrmInvoice` (recompte les totaux, applique franchise et autoliquidation) ; `recount(invoice, regime) -> None` ;
    `ISSUED = "Une facture émise ne se modifie plus : annulez-la par un avoir."` ;
  - aides de test : `LINES` (deux lignes ci-dessous), `new_invoice(c, client_id, lines=LINES, **fields) -> str`.

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
LINES = [{"label": "Nettoyage des vitres", "unit": "forfait", "quantity": "1", "price_cents": 10_000,
          "vat_bp": 2000},
         {"label": "Produits", "unit": "u", "quantity": "2", "price_cents": 2_500, "vat_bp": 1000}]

def test_a_free_invoice_is_a_draft_with_its_totals(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    inv = c.get(f"/crm/invoices/{new_invoice(c, invoice_client(c), title='Remise en état')}").json()
    assert (inv["kind"], inv["state"], inv["number"]) == ("free", "draft", None)
    assert inv["vat"] == [{"vat_bp": 2000, "base_cents": 10_000, "vat_cents": 2_000},
                          {"vat_bp": 1000, "base_cents": 5_000, "vat_cents": 500}]
    assert (inv["total_ht_cents"], inv["total_ttc_cents"]) == (15_000, 17_500)
    assert inv["missing"] == []

def test_missing_mentions_lead_to_where_they_are_typed(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    cl = new_client(c, "Résidence Les Tilleuls")
    missing = c.get(f"/crm/invoices/{new_invoice(c, cl)}").json()["missing"]
    assert {m["key"]: m["href"] for m in missing}["vat_number"] == "/profil?onglet=facturation"
    assert {m["key"]: m["href"] for m in missing}["client_siren"] == f"/crm/clients/{cl}"

def test_a_draft_changes_and_is_deleted(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    cl = invoice_client(c)
    i = new_invoice(c, cl)
    res = c.put(f"/crm/invoices/{i}", json={"client_id": cl, "title": "Vitres", "lines": LINES[:1]})
    assert res.json()["total_ttc_cents"] == 12_000
    assert c.delete(f"/crm/invoices/{i}").status_code == 204
    assert c.get(f"/crm/invoices/{i}").status_code == 404

def test_an_issued_invoice_never_changes(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    cl = invoice_client(c)
    i = new_invoice(c, cl)
    db.execute(update(CrmInvoice).where(CrmInvoice.id == uuid.UUID(i)).values(status="issued"))
    res = c.put(f"/crm/invoices/{i}", json={"client_id": cl, "title": "X", "lines": LINES})
    assert res.status_code == 409 and res.json()["error"]["code"] == "invoice_issued"
    assert c.delete(f"/crm/invoices/{i}").status_code == 409

def test_franchise_and_reverse_charge_put_lines_at_zero(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    c.put("/crm/billing-settings", json={**BILLING, "vat_regime": "franchise"})
    assert c.get(f"/crm/invoices/{new_invoice(c, invoice_client(c))}").json()["total_vat_cents"] == 0
    c.put("/crm/billing-settings", json=BILLING)
    i = new_invoice(c, invoice_client(c, "Autre", siret=None), reverse_charge=True)
    assert c.get(f"/crm/invoices/{i}").json()["total_vat_cents"] == 0

def test_the_list_counts_and_filters(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    cl = invoice_client(c)
    new_invoice(c, cl, title="Vitres")
    new_invoice(c, cl, title="Moquette")
    out = c.get("/crm/invoices", params={"filter": "draft"}).json()
    assert out["stats"]["draft_count"] == 2 and out["stats"]["draft_ht_cents"] == 30_000
    assert [i["title"] for i in c.get("/crm/invoices", params={"q": "moq"}).json()["items"]] == ["Moquette"]
    assert c.get("/crm/invoices", params={"filter": "paid"}).json()["items"] == []

def test_invoices_stay_in_their_company(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    i = new_invoice(c, invoice_client(c))
    c2 = crm_company(make_client, outbox, db, n=2)
    assert c2.get("/crm/invoices").json()["items"] == []
    assert c2.get(f"/crm/invoices/{i}").status_code == 404
    assert c2.delete(f"/crm/invoices/{i}").status_code == 404

def test_invoices_need_the_crm(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db, modules=("veille",))
    assert c.get("/crm/invoices").json()["error"]["code"] == "module_disabled"
```

- [ ] **Étape 2 : les lancer, ils échouent** — `uv run pytest tests/api/test_crm_invoices.py -q` ; attendu : 404.

- [ ] **Étape 3 : écrire le service et les routes**

- Un client archivé est refusé pour un nouveau brouillon (409 `client_archived`) ; l'adresse d'intervention doit
  être celle du client (422 `bad_site`) ; `period_end ≥ period_start` (422).
- À chaque enregistrement d'un brouillon : régime `franchise` ou `reverse_charge` → `vat_bp = 0` sur chaque
  ligne ; totaux recalculés (`totals`).
- `href` des manques : `/profil?onglet=identite` (adresse, forme juridique), `/profil?onglet=facturation`
  (capital, RCS, TVA, médiateur), `/crm/clients/{id}` (adresse et SIRET du client). Un brouillon lit le Profil
  et la fiche client du moment ; une facture émise ne lit que `mentions` (son `client_name` y est pris).
- `state`, `late`, `reminder_due` : tâche 2, avec la date de Paris. Liste : `to_collect` = émise non payée non
  annulée hors avoirs ; `late` = `is_late` ; `paid` = payée ; tri par `created_at` décroissant ; `q` cherche dans
  le numéro, le titre et le nom du client (`normalize_name`).
- `collected_month_cents` : somme des paiements dont `paid_on` est dans le mois de Paris en cours.
- Journal d'audit : `crm.invoice_created`, `crm.invoice_updated`, `crm.invoice_deleted`.

- [ ] **Étape 4 : relancer** — attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : brouillons de facture et liste"`.

---

### Task 5: émettre — numéro, mentions figées

**Fichiers :**
- Modifier : `apps/api/app/services/crm_invoices.py`, `apps/api/app/routers/crm_invoices.py`,
  `apps/api/app/workers/queue.py` (`enqueue_invoice_file`), `apps/api/tests/conftest.py` (`FakeQueue`)
- Tests : `apps/api/tests/api/test_crm_invoice_issue.py`, `apps/api/tests/api/test_crm_invoice_race.py`

**Interfaces :**
- Consomme : `missing_mentions`, `format_number`, `next_seq` (tâche 2) ; `settings_row`, `last_seq` (tâche 3) ;
  `get_invoice`, `invoice_out` (tâche 4) ; `credits.lock_org`.
- Produit :
  - route `POST /crm/invoices/{id}/issue` → `InvoiceOut` ;
  - service : `issue(db, user, invoice_id, queue) -> InvoiceOut` ; `take_number(db, org_id, series, prefix,
    settings, year) -> tuple[int, str]` ; `snapshot(db, invoice, org, settings) -> dict[str, Any]`
    (`{"seller": {...}, "buyer": {...}, "terms": {...}, "credited": None}`) ;
  - file d'attente : `JobQueue.enqueue_invoice_file(invoice_id: uuid.UUID) -> None` ;
    `FakeQueue.pending_invoice_files`, `FakeQueue.drain_invoice_files(converter)` (tâche 6 l'utilise) ;
  - aide de test : `issued(c, invoice_id) -> dict` (émet, vérifie 200, renvoie le JSON).

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
def test_issuing_numbers_and_freezes_the_invoice(make_client, outbox, db, queue) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    cl = invoice_client(c)
    year, today = paris_today().year, paris_today()
    first = issued(c, new_invoice(c, cl))
    assert first["number"] == f"F-{year}-0001" and first["state"] == "issued"
    assert first["issued_on"] == today.isoformat()
    assert first["due_on"] == (today + timedelta(days=30)).isoformat()
    assert first["file_status"] == "making" and len(queue.pending_invoice_files) == 1
    assert issued(c, new_invoice(c, cl))["number"] == f"F-{year}-0002"
    c.put(f"/crm/clients/{cl}", json={"kind": "company", "name": "Nouveau nom", "siret": "73282932000074"})
    assert c.get(f"/crm/invoices/{first['id']}").json()["client_name"] == "Résidence Les Tilleuls"
    assert c.post(f"/crm/invoices/{first['id']}/issue").status_code == 409

def test_issuing_is_refused_while_a_mention_is_missing(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    i = new_invoice(c, invoice_client(c))
    res = c.post(f"/crm/invoices/{i}/issue")
    assert res.status_code == 409 and res.json()["error"]["code"] == "mentions_missing"
    assert "n° de TVA intracommunautaire" in res.json()["error"]["message"]
    assert c.get(f"/crm/invoices/{i}").json()["number"] is None

def test_a_zero_invoice_is_not_issued(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    zero = [{**LINES[0], "price_cents": 0}]
    res = c.post(f"/crm/invoices/{new_invoice(c, invoice_client(c), lines=zero)}/issue")
    assert res.status_code == 422 and res.json()["error"]["code"] == "empty_invoice"

def test_the_number_starts_where_the_company_says(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    year = paris_today().year
    c.put("/crm/billing-settings", json={**BILLING, "start_seq": 118})
    assert issued(c, new_invoice(c, invoice_client(c)))["number"] == f"F-{year}-0118"
    res = c.put("/crm/billing-settings", json={**BILLING, "start_seq": 100})
    assert res.status_code == 422 and res.json()["error"]["code"] == "number_passed"
    c.put("/crm/billing-settings", json={**BILLING, "invoice_prefix": "FA"})
    assert issued(c, new_invoice(c, invoice_client(c, "Autre")))["number"] == f"FA-{year}-0119"
```

```python
# tests/api/test_crm_invoice_race.py (modèle : test_credits_race.py, vraies validations sur deux connexions)
def test_two_issues_at_once_take_two_numbers(engine, company_with_two_drafts) -> None:
    numbers = run_in_two_threads(lambda db, draft: crm_invoices.issue(db, user, draft, NullQueue()).number)
    assert sorted(numbers) == [f"F-{year}-0001", f"F-{year}-0002"]
```

- [ ] **Étape 2 : les lancer, ils échouent** — `uv run pytest tests/api/test_crm_invoice_issue.py tests/api/test_crm_invoice_race.py -q` ; attendu : 404 sur `/issue`.

- [ ] **Étape 3 : écrire l'émission**

- Ordre : `credits.lock_org` ; brouillon seulement (409 `invoice_issued`) ; `total_ht_cents == 0` → 422
  `empty_invoice` « La facture est à 0 € : ajoutez une ligne avec un prix. » ; manques → 409 `mentions_missing`
  « À compléter avant d'émettre : {libellés séparés par « , »}. » ; numéro (`take_number` : `max(seq)` de la
  série et de l'année sous le verrou, puis `next_seq`) ; `issued_on` = jour de Paris, `due_on = issued_on +
  payment_days` ; `mentions = snapshot(...)` ; `status = "issued"`, `issued_by`, `file_status = "making"` ;
  journal `crm.invoice_issued` ; commit ; puis `queue.enqueue_invoice_file`. File indisponible →
  `file_status = "error"`, `file_error` « File d'attente indisponible : refaites le fichier. » (la facture reste
  émise).
- `snapshot` : `seller` = nom, forme, capital, adresse, SIRET, RCS, n° de TVA, téléphone, e-mail, IBAN, BIC,
  assureur ; `buyer` = genre, nom, adresse, `siren` (9 premiers chiffres du SIRET), n° de TVA, adresse
  d'intervention (`site`) ; `terms` = délai, pénalités, régime, débits, médiateur, pied de page.
- Le refus `number_passed` de la tâche 3 est vérifié par le dernier test ci-dessus.

- [ ] **Étape 4 : relancer** — attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : émission des factures (numéro, mentions figées)"`.

---

### Task 6: le fichier — Word, PDF/A-3 et XML Factur-X

**Fichiers :**
- Créer : `apps/api/app/exports/invoice_docx.py`, `apps/api/app/exports/facturx_xml.py`,
  `apps/api/app/services/crm_invoice_files.py`
- Modifier : `apps/api/app/exports/pdf.py`, `apps/api/app/documents/convert.py`, `apps/api/app/workers/jobs.py`,
  `apps/api/app/workers/queue.py`, `apps/api/app/routers/crm_invoices.py`, `apps/api/tests/conftest.py`
- Tests : `apps/api/tests/exports/test_facturx_xml.py`, `apps/api/tests/exports/test_invoice_docx.py`,
  `apps/api/tests/api/test_crm_invoice_file.py`

**Interfaces :**
- Consomme : `money`, `quantity`, `vat_label` (`app/exports/quote_docx.py`) ; `DocBuilder` ; `store_generated` ;
  `load_logo` ; facture émise (tâche 5).
- Produit :
  - `@dataclass(frozen=True) InvoiceDocData(number, credit: bool, issued: date, due: date | None, period:
    tuple[date, date] | None, title, seller: Mapping, buyer: Mapping, terms: Mapping, credited: Mapping | None,
    lines: list[Mapping], vat: list[tuple[int, int, int]], total_ht_cents, total_vat_cents, total_ttc_cents, note,
    engagement_number, service_code, reverse_charge: bool, brand_color, logo)` ;
  - `build_invoice(d: InvoiceDocData) -> DocBuilder` ; `invoice_xml(d: InvoiceDocData) -> bytes` ;
  - `ArchiveConverter` (Protocol, `convert_archive(docx: bytes) -> bytes`) ;
    `LibreOfficeConverter.convert_archive` ; `get_archive_converter() -> ArchiveConverter` ;
  - service : `doc_data(db, invoice, org, storage) -> InvoiceDocData` ; `run_invoice_file(db, invoice_id,
    storage, converter) -> None` ; `remake(db, user, invoice_id, queue) -> InvoiceOut` ; `download(db,
    invoice_id, fmt: Literal["pdf", "docx"], storage) -> DownloadUrlOut` ;
  - routes : `POST /crm/invoices/{id}/file` (refaire), `POST /crm/invoices/{id}/download` (`{format}`) ;
  - tâche : `invoice_file_job(invoice_id: str)`.

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
# tests/exports/test_facturx_xml.py — sample() : 2 taux, une ligne négative, client entreprise, IBAN
def test_the_xml_is_valid_en16931_and_carries_the_totals() -> None:
    xml = invoice_xml(sample())
    assert xml_check_xsd(xml, flavor="factur-x", level="en16931")
    root = etree.fromstring(xml)
    assert find(root, "rsm:ExchangedDocument/ram:ID") == "F-2027-0001"
    assert find(root, "rsm:ExchangedDocument/ram:TypeCode") == "380"
    assert find(root, ".//ram:GrandTotalAmount") == "163.00"
    assert find(root, ".//ram:SellerTradeParty/ram:SpecifiedTaxRegistration/ram:ID") == "FR44732829320"
    assert find(root, ".//ram:BuyerTradeParty/ram:SpecifiedLegalOrganization/ram:ID") == "732829320"

def test_a_negative_line_has_a_negative_quantity_and_a_positive_price() -> None:
    line = etree.fromstring(invoice_xml(sample())).findall(".//ram:IncludedSupplyChainTradeLineItem", NS)[2]
    assert find(line, ".//ram:BilledQuantity") == "-1.000"
    assert find(line, ".//ram:ChargeAmount") == "10.00"

def test_a_credit_note_is_381_with_positive_amounts() -> None:
    xml = invoice_xml(sample_credit())  # lignes négatives de la facture annulée
    root = etree.fromstring(xml)
    assert xml_check_xsd(xml, flavor="factur-x", level="en16931")
    assert find(root, "rsm:ExchangedDocument/ram:TypeCode") == "381"
    assert find(root, ".//ram:GrandTotalAmount") == "163.00"
    assert find(root, ".//ram:InvoiceReferencedDocument/ram:IssuerAssignedID") == "F-2027-0001"

def test_franchise_and_reverse_charge_categories() -> None:
    assert categories(invoice_xml(sample(regime="franchise"))) == {("E", "TVA non applicable, art. 293 B du CGI")}
    assert categories(invoice_xml(sample(reverse_charge=True))) == {("AE", "Autoliquidation")}
```

```python
# tests/exports/test_invoice_docx.py
def test_the_invoice_carries_the_mentions() -> None:
    text = docx_text(build_invoice(sample()).to_bytes())
    for part in ("Facture n° F-2027-0001", "SIRET 732 829 320 00074", "RCS Lyon", "FR44732829320",
                 "Prestation de services", "Pas d'escompte pour paiement anticipé",
                 "Indemnité forfaitaire pour frais de recouvrement : 40 €",
                 "Pénalités de retard : trois fois le taux d'intérêt légal",
                 "FR76 3000 6000 0112 3456 7890 189"):
        assert part in text

def test_special_mentions() -> None:
    assert "TVA non applicable, art. 293 B du CGI" in docx_text(build_invoice(sample(regime="franchise")).to_bytes())
    assert "Autoliquidation" in docx_text(build_invoice(sample(reverse_charge=True)).to_bytes())
    person = docx_text(build_invoice(sample(buyer_kind="individual")).to_bytes())
    assert "Médiateur de la consommation : CM2C" in person and "40 €" not in person
    assert "TVA acquittée sur les débits" in docx_text(build_invoice(sample(debits=True)).to_bytes())
    credit = docx_text(build_invoice(sample_credit()).to_bytes())
    assert "Avoir n° AV-2027-0001" in credit and "Annule la facture F-2027-0001" in credit
```

```python
# tests/api/test_crm_invoice_file.py — ArchiveFake rend un vrai PDF d'une page (pypdf.PdfWriter)
def test_the_issued_invoice_gets_its_factur_x(make_client, outbox, db, queue, storage) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    inv = issued(c, new_invoice(c, invoice_client(c)))
    queue.drain_invoice_files(ArchiveFake())
    assert c.get(f"/crm/invoices/{inv['id']}").json()["file_status"] == "ready"
    pdf, name = downloaded_invoice(c, storage, inv["id"], "pdf")
    assert name == f"Facture {inv['number']} - Résidence Les Tilleuls.pdf"
    _, xml = get_xml_from_pdf(pdf, check_xsd=True)
    assert etree.fromstring(xml).findtext(".//ram:GrandTotalAmount", namespaces=NS) == "175.00"

def test_a_failed_pdf_is_said_and_made_again(make_client, outbox, db, queue) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    inv = issued(c, new_invoice(c, invoice_client(c)))
    queue.drain_invoice_files(ArchiveFake(error=PdfUnavailable("LibreOffice n'est pas installé sur le serveur.")))
    out = c.get(f"/crm/invoices/{inv['id']}").json()
    assert out["file_status"] == "error" and "LibreOffice" in out["file_error"]
    assert c.post(f"/crm/invoices/{inv['id']}/file").json()["file_status"] == "making"
    queue.drain_invoice_files(ArchiveFake())
    assert c.get(f"/crm/invoices/{inv['id']}").json()["file_status"] == "ready"

def test_a_draft_has_no_file(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    i = new_invoice(c, invoice_client(c))
    assert c.post(f"/crm/invoices/{i}/download", json={"format": "pdf"}).status_code == 409
```

- [ ] **Étape 2 : les lancer, ils échouent** — `uv run pytest tests/exports/test_facturx_xml.py tests/exports/test_invoice_docx.py tests/api/test_crm_invoice_file.py -q` ; attendu : `ModuleNotFoundError`.

- [ ] **Étape 3 : écrire le Word, le XML, la conversion et la tâche**

- `convert.py` : cible `pdfa` = `pdf:writer_pdf_Export:{"SelectPdfVersion":{"type":"long","value":"3"}}`,
  fichier produit `document.pdf`, en-tête `%PDF` (vérifié à la main : LibreOffice 24.2 écrit `pdfaid:part 3`).
- XML : CII D16B, `GuidelineSpecifiedDocumentContextParameter/ID = urn:cen.eu:en16931:2017` ; dates
  `format="102"` ; montants à 2 décimales, quantités à 3 ; `unitCode` : heure `HUR`, jour `DAY`, mois `MON`,
  m² `MTK`, ml `MTR`, m³ `MTQ`, les autres `C62` ; catégories : `S` (taux > 0), `Z` (0 %), `E` + motif
  « TVA non applicable, art. 293 B du CGI » (franchise), `AE` + « Autoliquidation » ; vendeur et acheteur :
  SIREN `schemeID="0002"`, n° de TVA `schemeID="VA"`, adresse avec `CountryID` FR ; `BuyerReference` = code
  service, `BuyerOrderReferencedDocument` = n° d'engagement ; IBAN → `PaymentMeans` `TypeCode 58` ; période →
  `BillingSpecifiedPeriod` ; échéance → `SpecifiedTradePaymentTerms` ; avoir : `TypeCode 381`, montants
  positifs, `InvoiceReferencedDocument`. L'ordre des éléments suit le XSD (le test le prouve).
- Word (dans le style du devis) : titre « Facture n° … » ou « Avoir n° … » ; blocs Entreprise et Client
  (SIREN, TVA, « Adresse d'intervention » si elle diffère) ; date, « Prestation de services », période
  (« du … au … ») ; n° d'engagement et code service ; tableau Désignation · Unité · Quantité · Prix unitaire HT
  · TVA · Total HT ; tableau des taux ; Total HT, TVA, Total TTC ; note ; « Échéance : … » ; « Paiement par
  virement : IBAN … BIC … » ; « Pénalités de retard : {texte} » ; « Pas d'escompte pour paiement anticipé » ;
  l'indemnité de 40 € (entreprise ou public) ; selon le cas « TVA acquittée sur les débits », « TVA non
  applicable, art. 293 B du CGI », « Autoliquidation », « Médiateur de la consommation : {texte} » (particulier) ;
  pied de page libre. Tout vient de `mentions` : rien n'est relu dans le Profil.
- `run_invoice_file` : `scope_session` ; Word → `convert_archive` → `facturx.generate_from_binary(pdf,
  invoice_xml(d), flavor="factur-x", level="en16931", check_xsd=True, lang="fr-FR")` ; Word et PDF gardés
  (`store_generated`, nom `Facture {numéro} - {client}`) ; `file_status = "ready"`. `PdfUnavailable` →
  `error` avec son message (le Word est gardé) ; toute autre erreur → « Le fichier n'a pas pu être fait :
  réessayez. ». Une facture `making` depuis plus de 15 minutes se lit `error` « La préparation du fichier a été
  interrompue : réessayez. ».
- `remake` : seulement `error` (ou `making` interrompu) ; `download` : 409 `not_ready` « Le fichier de la
  facture n'est pas prêt. » tant qu'il manque. Les fichiers des factures émises ne sont jamais effacés.

- [ ] **Étape 4 : relancer** — attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : fichier de la facture en Factur-X"`.

---

### Task 7: les factures des contrats (à la main et chaque nuit)

**Fichiers :**
- Créer : `apps/api/app/services/crm_invoice_sources.py` (partie contrats)
- Modifier : `apps/api/app/routers/crm_invoices.py`, `apps/api/app/workers/jobs.py`, `apps/api/app/workers/cron.py`
- Test : `apps/api/tests/api/test_crm_contract_invoices.py`

**Interfaces :**
- Consomme : `billing_period`, `period_amount`, `due_periods` (tâche 2) ; `last_planned_day` ; `new_draft`
  (tâche 4) ; `new_contract`, `contract_body` du lot 1 ; `visit_state`.
- Produit :
  - route `POST /crm/contracts/{id}/invoices` (`ContractInvoiceIn(day: date)`, la période qui contient ce jour)
    → `InvoiceOut` (201) ;
  - service : `contract_draft(db, user: User | None, contract, period: Period) -> CrmInvoice` ;
    `prepare_contracts(db, today: date) -> int` (brouillons créés, toutes les entreprises qui ont le CRM, session
    non cloisonnée, une entreprise à la fois sous `lock_org`, un échec n'arrête pas les autres) ;
  - tâche : `prepare_invoices_job()` à `50 0 * * *`.

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
def test_the_night_prepares_last_month(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    k = new_contract(c, new_client(c, "Résidence"), starts_on="2027-01-15", annual_price_cents=1_200_000)["id"]
    assert crm_invoice_sources.prepare_contracts(db, date(2027, 2, 1)) == 1
    inv = c.get("/crm/invoices", params={"contract_id": k}).json()["items"][0]
    out = c.get(f"/crm/invoices/{inv['id']}").json()
    assert (out["kind"], out["period_start"], out["period_end"]) == ("contract", "2027-01-15", "2027-01-31")
    assert out["lines"][0]["price_cents"] == 54_839 and out["lines"][0]["vat_bp"] == 2000
    assert "17 jours sur 31" in out["lines"][0]["label"]
    assert out["note"] == "0 passage fait du 15/01/2027 au 31/01/2027"

def test_never_twice_even_after_a_deleted_draft(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    k = new_contract(c, new_client(c, "Résidence"), starts_on="2027-01-01")["id"]
    crm_invoice_sources.prepare_contracts(db, date(2027, 2, 1))
    assert crm_invoice_sources.prepare_contracts(db, date(2027, 2, 2)) == 0
    i = c.get("/crm/invoices", params={"contract_id": k}).json()["items"][0]["id"]
    c.delete(f"/crm/invoices/{i}")
    assert crm_invoice_sources.prepare_contracts(db, date(2027, 2, 3)) == 0
    assert c.post(f"/crm/contracts/{k}/invoices", json={"day": "2027-01-10"}).status_code == 201
    res = c.post(f"/crm/contracts/{k}/invoices", json={"day": "2027-01-20"})
    assert res.status_code == 409 and res.json()["error"]["code"] == "period_billed"

def test_start_timing_quarterly(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    k = new_contract(c, new_client(c, "Résidence"), starts_on="2027-01-01", billing="quarterly",
                     billing_timing="start", annual_price_cents=1_200_000)["id"]
    crm_invoice_sources.prepare_contracts(db, date(2027, 1, 1))
    out = c.get("/crm/invoices", params={"contract_id": k}).json()["items"]
    assert len(out) == 1 and out[0]["total_ht_cents"] == 300_000

def test_paused_stopped_and_ended_contracts_get_nothing(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    cl = new_client(c, "Résidence")
    new_contract(c, cl, starts_on="2027-01-01", status="paused")
    new_contract(c, cl, starts_on="2027-01-01", status="stopped")
    new_contract(c, cl, starts_on="2026-01-01", ends_on="2026-12-31", tacit_renewal=False)
    assert crm_invoice_sources.prepare_contracts(db, date(2027, 2, 1)) == 0

def test_a_day_out_of_the_contract_is_refused(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    k = new_contract(c, new_client(c, "Résidence"), starts_on="2027-03-01")["id"]
    res = c.post(f"/crm/contracts/{k}/invoices", json={"day": "2027-01-10"})
    assert res.status_code == 422 and res.json()["error"]["code"] == "out_of_contract"

def test_contract_invoices_stay_in_their_company(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    k = new_contract(c, new_client(c, "Résidence"), starts_on="2027-01-01")["id"]
    c2 = crm_company(make_client, outbox, db, n=2)
    assert c2.post(f"/crm/contracts/{k}/invoices", json={"day": "2027-01-10"}).status_code == 404
```

- [ ] **Étape 2 : les lancer, ils échouent** — `uv run pytest tests/api/test_crm_contract_invoices.py -q` ;
  attendu : `ImportError`.

- [ ] **Étape 3 : écrire les brouillons des contrats**

- Ligne : `{label: "{titre du contrat} — contrat {numéro} — {période}", unit: "forfait", quantity: "1",
  price_cents: montant, vat_bp: contrat.vat_bp, origin: "contract"}` ; période : « janvier 2027 », « 1er
  trimestre 2027 », « année 2027 » ; période entamée : « (du 15/01 au 31/01, 17 jours sur 31) ».
- Titre de la facture : le titre du contrat ; `period_start/end` = la part facturée ; `engagement_number`,
  `service_code` repris du contrat ; adresse d'intervention = celle du contrat.
- Note : « {n} passage(s) fait(s) du … au … » (`end`) ou « {n} passage(s) prévu(s) du … au … » (`start`),
  passages non annulés du contrat dans la période (faits : `visit_state == "done"`).
- `contract.invoiced_through = max(ancien, fin de la période)` ; la nuit ne considère que les périodes après
  lui (`after`). Contrat `active` seulement pour la nuit (à la main : aussi en pause, jamais arrêté → 409
  `contract_stopped`). Doublon (index unique) → 409 `period_billed` « La période du … au … a déjà sa
  facture. ». Jour hors du contrat → 422 `out_of_contract`.
- Journal `crm.invoice_created` (auteur `None` la nuit).

- [ ] **Étape 4 : relancer** — attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : factures des contrats, préparées chaque nuit"`.

---

### Task 8: les factures d'un devis accepté et d'un chantier au temps passé

**Fichiers :**
- Modifier : `apps/api/app/services/crm_invoice_sources.py`, `apps/api/app/routers/crm_invoices.py`,
  `apps/api/app/schemas/crm_billing.py`
- Test : `apps/api/tests/api/test_crm_quote_invoices.py`

**Interfaces :**
- Consomme : `quote_part_amount` (tâche 2) ; `quotes.table_of` (lignes du devis, options à part) ;
  `crm_quotes.quote_total` ; `issued` (tâche 5) ; heures et produits des passages (lot 2) ; `settings_row`.
- Produit :
  - `QuotePartIn(part: Literal["advance", "progress", "balance"], percent_bp: int | None (1–10 000),
    amount_cents: int | None (> 0))` (acompte : l'un ou l'autre ; situation : `percent_bp` ; solde : rien) ;
  - `QuoteBillingOut(agreed_cents, invoiced_cents, drafts_cents, remaining_cents, invoices: list[InvoiceItemOut])` ;
  - `ProjectTimeIn(start: date, end: date)` ; `ProjectTimeOut(start, end, minutes, rate_cents | None,
    products: list[...])` (aperçu) ;
  - routes : `GET /crm/quotes/{id}/billing`, `POST /crm/quotes/{id}/invoices` (`QuotePartIn`, 201),
    `GET /crm/projects/{id}/time` (`?start&end`, aperçu, défaut ci-dessous), `POST /crm/projects/{id}/invoices`
    (`ProjectTimeIn`, 201) ;
  - service : `quote_billing(db, quote) -> QuoteBillingOut` ; `quote_draft(db, user, quote, data) -> CrmInvoice` ;
    `project_draft(db, user, project, start, end) -> CrmInvoice` ; `sale_price(product, markup_bp) -> int | None`.

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
def test_advance_progress_and_balance_add_up_to_the_quote(make_client, outbox, db, queue, converter) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    q = accepted_quote(c, queue, converter, invoice_client(c), lines=[
        {"label": "Remise en état", "unit": "forfait", "quantity": "1", "price_cents": 1_000_000},
        {"label": "Option vitres", "unit": "forfait", "quantity": "1", "price_cents": 50_000, "option": True}])
    a = c.post(f"/crm/quotes/{q}/invoices", json={"part": "advance", "percent_bp": 3000}).json()
    assert a["lines"][0]["label"].startswith("Acompte de 30 % du devis D-")
    assert a["total_ht_cents"] == 300_000
    first = issued(c, a["id"])
    s = c.post(f"/crm/quotes/{q}/invoices", json={"part": "progress", "percent_bp": 6000}).json()
    assert s["total_ht_cents"] == 300_000
    issued(c, s["id"])
    b = c.post(f"/crm/quotes/{q}/invoices", json={"part": "balance"}).json()
    assert [l["price_cents"] for l in b["lines"]] == [1_000_000, -300_000, -300_000]
    assert b["lines"][1]["label"] == f"Déjà facturé : facture {first['number']} du {date.fromisoformat(first['issued_on']):%d/%m/%Y}"
    issued(c, b["id"])
    billing = c.get(f"/crm/quotes/{q}/billing").json()
    assert (billing["agreed_cents"], billing["invoiced_cents"], billing["remaining_cents"]) == (1_000_000, 1_000_000, 0)
    res = c.post(f"/crm/quotes/{q}/invoices", json={"part": "balance"})
    assert res.status_code == 409 and res.json()["error"]["code"] == "nothing_left"

def test_quote_parts_are_checked(make_client, outbox, db, queue, converter) -> None:
    c = crm_company(make_client, outbox, db)
    q = accepted_quote(c, queue, converter, invoice_client(c))  # 1 000 000 HT
    assert c.post(f"/crm/quotes/{q}/invoices", json={"part": "advance", "amount_cents": 1_000_001}).json()["error"]["code"] == "too_much"
    assert c.post(f"/crm/quotes/{q}/invoices", json={"part": "progress"}).status_code == 422
    sent = sent_quote(c, queue, converter, invoice_client(c, "Autre"))  # envoyé, pas accepté
    assert c.post(f"/crm/quotes/{sent}/invoices", json={"part": "balance"}).json()["error"]["code"] == "not_accepted"

def test_a_project_is_invoiced_for_its_clocked_time(make_client, outbox, db, queue, converter) -> None:
    c = crm_company(make_client, outbox, db)
    c.put("/crm/billing-settings", json={**BILLING, "products_markup_bp": 2500})
    project = project_from_quote(c, queue, converter, hour_price=3_000)   # devis : ligne « heure » à 30 €
    clocked_visit(c, db, project, minutes=150, products=[("Détergent", 400, None, "3"), ("Sacs", 200, 350, "2")])
    out = c.post(f"/crm/projects/{project}/invoices", json={"start": "2027-01-01", "end": "2027-01-31"}).json()
    assert [(l["unit"], l["quantity"], l["price_cents"]) for l in out["lines"]] == [
        ("heure", "2.5", 3_000), ("litre", "3", 500), ("u", "2", 350)]
    assert out["kind"] == "project" and out["lines"][0]["label"].startswith("Main-d'œuvre")

def test_no_rate_at_all_is_flagged_not_invented(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    project = bare_project(c)  # sans devis, Profil sans taux horaire
    clocked_visit(c, db, project, minutes=60)
    out = c.post(f"/crm/projects/{project}/invoices", json={"start": "2027-01-01", "end": "2027-01-31"}).json()
    assert out["lines"][0]["price_cents"] == 0 and out["lines"][0]["flag"] == "no_price"
```

- [ ] **Étape 2 : les lancer, ils échouent** — `uv run pytest tests/api/test_crm_quote_invoices.py -q` ;
  attendu : 404 sur les routes.

- [ ] **Étape 3 : écrire les factures des devis et des chantiers**

- Convenu = total HT du devis sans les options ; un devis sans total (prix unitaires seulement) → 409 `no_total`
  « Ce devis n'a pas de montant total : faites une facture libre. » ; devis non accepté → 409 `not_accepted`.
- Déjà facturé = HT des factures émises du devis, non annulées (avoirs exclus) ; brouillons à part
  (`drafts_cents`). `0 < montant ≤ reste` sinon 422 `too_much` « Le montant dépasse le reste à facturer
  ({reste}). » ; reste nul → 409 `nothing_left` « Tout le devis est déjà facturé. ».
- Libellés : « Acompte de 30 % du devis D-2027-0004 », « Acompte du devis D-2027-0004 » (montant),
  « Situation à 60 % du devis D-2027-0004 » ; une seule ligne `forfait`, `vat_bp` du devis, `origin: "quote"`.
  Solde : les lignes du devis (`table_of`, sans options, sans rubriques sans prix), puis par facture émise et par
  taux une ligne `deduction` « Déjà facturé : facture {numéro} du {jj/mm/aaaa} » au montant négatif.
- `kind = "quote"`, `quote_part`, `quote_id` ; `project_id` si le devis a un chantier ; titre = objet du devis.
- Temps passé : minutes pointées des passages du chantier entre `start` et `end` (jour de Paris) ; taux = prix
  de la première ligne `heure` non optionnelle du devis, sinon `hourly_rate_cents` du Profil, sinon 0 et
  `flag: "no_price"` ; ligne « Main-d'œuvre du {jj/mm} au {jj/mm} » en heures (quantité = minutes ÷ 60, 3
  décimales au plus) ; une ligne par produit (quantités cumulées) au `sale_price` : prix de vente du produit,
  sinon `round_cents(coût × (1 + majoration))`, sinon 0 avec `no_price` si le coût est 0. Début par défaut :
  lendemain de la fin de la dernière facture au temps passé du chantier, sinon son premier passage ; fin : aujourd'hui.
  `kind = "project"`, TVA 20 % par défaut.

- [ ] **Étape 4 : relancer** — attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : acompte, situation, solde et temps passé"`.

---

### Task 9: paiements, avoir et copie

**Fichiers :**
- Modifier : `apps/api/app/services/crm_invoices.py`, `apps/api/app/routers/crm_invoices.py`,
  `apps/api/app/schemas/crm_billing.py`
- Test : `apps/api/tests/api/test_crm_invoice_payments.py`

**Interfaces :**
- Consomme : `issue`, `take_number`, `snapshot` (tâche 5) ; `enqueue_invoice_file` (tâche 6).
- Produit :
  - `PaymentIn(paid_on: date (≤ aujourd'hui), amount_cents: int (1…10¹³), method: PaymentMethod, note ≤ 500)` ;
    `PaymentOut(id, paid_on, amount_cents, method, note, created_at)` ;
  - routes : `POST /crm/invoices/{id}/payments` (201, `InvoiceOut`), `DELETE /crm/invoices/{id}/payments/{pid}`
    (204), `POST /crm/invoices/{id}/cancel` (201, l'avoir en `InvoiceOut`), `POST /crm/invoices/{id}/copy`
    (201, le nouveau brouillon) ;
  - service : `add_payment`, `delete_payment`, `cancel(db, user, id, queue) -> InvoiceOut`, `copy(db, user, id)
    -> InvoiceOut`.

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
def test_partial_then_full_payment(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    inv = issued(c, new_invoice(c, invoice_client(c)))  # 175,00 € TTC
    pay = {"paid_on": paris_today().isoformat(), "method": "transfer"}
    out = c.post(f"/crm/invoices/{inv['id']}/payments", json={**pay, "amount_cents": 7_500}).json()
    assert (out["state"], out["remaining_cents"]) == ("partly_paid", 10_000)
    res = c.post(f"/crm/invoices/{inv['id']}/payments", json={**pay, "amount_cents": 10_001})
    assert res.status_code == 422 and res.json()["error"]["code"] == "overpaid"
    out = c.post(f"/crm/invoices/{inv['id']}/payments", json={**pay, "amount_cents": 10_000}).json()
    assert out["state"] == "paid"
    assert c.get("/crm/invoices").json()["stats"]["collected_month_cents"] == 17_500
    c.delete(f"/crm/invoices/{inv['id']}/payments/{out['payments'][1]['id']}")
    assert c.get(f"/crm/invoices/{inv['id']}").json()["state"] == "partly_paid"

def test_a_draft_is_not_paid(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    i = new_invoice(c, invoice_client(c))
    res = c.post(f"/crm/invoices/{i}/payments", json={"paid_on": "2027-01-10", "amount_cents": 100, "method": "cash"})
    assert res.status_code == 409 and res.json()["error"]["code"] == "not_payable"

def test_an_avoir_cancels_the_invoice_then_a_copy_corrects_it(make_client, outbox, db, queue) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    inv = issued(c, new_invoice(c, invoice_client(c)))
    credit = c.post(f"/crm/invoices/{inv['id']}/cancel").json()
    assert credit["kind"] == "credit" and credit["number"] == f"AV-{paris_today().year}-0001"
    assert credit["total_ttc_cents"] == -17_500 and credit["credited_number"] == inv["number"]
    again = c.get(f"/crm/invoices/{inv['id']}").json()
    assert again["state"] == "cancelled" and again["credit_note_id"] == credit["id"]
    assert c.post(f"/crm/invoices/{inv['id']}/cancel").status_code == 409
    copy = c.post(f"/crm/invoices/{inv['id']}/copy").json()
    assert copy["state"] == "draft" and copy["lines"] == inv["lines"]
    assert c.post(f"/crm/invoices/{credit['id']}/copy").status_code == 409

def test_a_paid_invoice_is_not_cancelled_before_its_payments(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    inv = issued(c, new_invoice(c, invoice_client(c)))
    c.post(f"/crm/invoices/{inv['id']}/payments", json={"paid_on": "2027-01-10", "amount_cents": 100, "method": "cash"})
    res = c.post(f"/crm/invoices/{inv['id']}/cancel")
    assert res.status_code == 409 and res.json()["error"]["code"] == "has_payments"

def test_payments_stay_in_their_company(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    inv = issued(c, new_invoice(c, invoice_client(c)))
    c2 = crm_company(make_client, outbox, db, n=2)
    assert c2.post(f"/crm/invoices/{inv['id']}/payments", json={"paid_on": "2027-01-10", "amount_cents": 1, "method": "cash"}).status_code == 404
    assert c2.post(f"/crm/invoices/{inv['id']}/cancel").status_code == 404
```

- [ ] **Étape 2 : les lancer, ils échouent** — `uv run pytest tests/api/test_crm_invoice_payments.py -q` ;
  attendu : 404 sur les routes.

- [ ] **Étape 3 : écrire paiements, avoir et copie**

- Paiement : facture émise non annulée, hors avoir (409 `not_payable` « Seule une facture émise
  s'encaisse. ») ; montant ≤ reste (422 `overpaid` « Le paiement dépasse le reste à payer ({reste}). ») ;
  suppression journalisée (`crm.payment_deleted`, montant et date dans `meta`).
- Avoir : facture émise, pas un avoir, pas déjà annulée (409 `invoice_cancelled`) ; paiements présents → 409
  `has_payments` « Cette facture a des paiements : supprimez-les d'abord (remboursés, ou reportés sur la
  facture qui la remplace). » ; sous `lock_org` : série `credit`, préfixe `AV`, lignes négées
  (`origin: "credit"`), titre « Avoir sur la facture {numéro} », `mentions` = celles de la facture +
  `credited = {number, issued_on}`, émis le jour même, sans échéance ; facture `cancelled` ; fichier préparé
  (tâche 6). `invoiced_through` d'un contrat ne bouge pas.
- Copie : avoir → 409 `credit_note` « Un avoir ne se copie pas. » ; même genre, liens, période, lignes et note ;
  période d'un contrat déjà facturée (index unique) → 409 `period_billed`.

- [ ] **Étape 4 : relancer** — attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : paiements, avoir et copie"`.

---

### Task 10: envoyer et relancer par e-mail

**Fichiers :**
- Modifier : `apps/api/app/core/email.py`
- Créer : `apps/api/app/services/crm_invoice_mail.py` ; modifier `apps/api/app/routers/crm_invoices.py`,
  `apps/api/app/schemas/crm_billing.py`
- Tests : `apps/api/tests/api/test_email.py` (complété), `apps/api/tests/api/test_crm_invoice_mail.py`

**Interfaces :**
- Produit :
  - `@dataclass(frozen=True) Attachment(filename: str, content: bytes, mime: str)` ;
    `Email(to, subject, body, attachments: tuple[Attachment, ...] = (), reply_to: str | None = None,
    bcc: str | None = None, sender_name: str | None = None)` ;
  - `EmailDraftOut(to: str | None, recipients: list[RecipientOut(name, email)], subject, message, level: int |
    None)` ; `InvoiceMailIn(to: EmailStr, subject (1–200), message (1–5000))` ; `MarkSentIn(how:
    Literal["manual", "chorus"])` ;
  - routes : `GET /crm/invoices/{id}/email?purpose=send|reminder`, `POST /crm/invoices/{id}/send`,
    `POST /crm/invoices/{id}/reminders` (201), `POST /crm/invoices/{id}/mark-sent` ;
  - service : `draft_email(db, org, user, invoice, purpose) -> EmailDraftOut` ; `send(db, user, id, data,
    mailer, storage)` ; `remind(...)` ; `mark_sent(...)`.

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
# tests/api/test_email.py — smtplib.SMTP remplacé par un enregistreur (monkeypatch) qui garde (msg, to_addrs)
def test_smtp_sends_the_attachment_the_reply_to_and_a_hidden_copy(monkeypatch) -> None:
    sent = record_smtp(monkeypatch)
    SmtpMailer("smtp.test", 587, "Pilao <factures@pilao.pro>").send(Email(
        to="client@example.fr", subject="Facture", body="Bonjour",
        attachments=(Attachment("Facture F-2027-0001.pdf", b"%PDF-1.7", "application/pdf"),),
        reply_to="contact@netpro.fr", bcc="contact@netpro.fr", sender_name="Net Pro via Pilao"))
    msg, to_addrs = sent[0]
    assert msg["From"] == "Net Pro via Pilao <factures@pilao.pro>"
    assert msg["Reply-To"] == "contact@netpro.fr" and msg["Bcc"] is None
    assert "contact@netpro.fr" in to_addrs
    assert [p.get_filename() for p in msg.iter_attachments()] == ["Facture F-2027-0001.pdf"]
```

```python
def test_sending_attaches_the_pdf_and_marks_the_invoice(make_client, outbox, db, queue, storage) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    inv = ready_invoice(c, queue)  # émise, fichier prêt
    draft = c.get(f"/crm/invoices/{inv['id']}/email", params={"purpose": "send"}).json()
    assert draft["subject"] == f"Facture {inv['number']} — Entreprise 1"
    assert "d'un montant de 175,00 € TTC" in draft["message"]
    before = len(outbox.sent)
    res = c.post(f"/crm/invoices/{inv['id']}/send", json={"to": "compta@tilleuls.fr",
                                                          "subject": draft["subject"], "message": draft["message"]})
    assert res.json()["state"] == "sent" and res.json()["sent_to"] == "compta@tilleuls.fr"
    mail = outbox.sent[before]
    assert mail.attachments[0].filename == f"Facture {inv['number']} - Résidence Les Tilleuls.pdf"
    assert mail.sender_name == "Entreprise 1 via Pilao" and mail.reply_to == "user1@example.fr"

def test_nothing_is_sent_without_a_ready_file(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    inv = issued(c, new_invoice(c, invoice_client(c)))
    res = c.post(f"/crm/invoices/{inv['id']}/send", json={"to": "a@b.fr", "subject": "x", "message": "y"})
    assert res.status_code == 409 and res.json()["error"]["code"] == "not_ready"

def test_reminders_go_up_a_level_and_are_kept(make_client, outbox, db, queue) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    inv = ready_invoice(c, queue)
    one = c.get(f"/crm/invoices/{inv['id']}/email", params={"purpose": "reminder"}).json()
    assert one["level"] == 1 and one["subject"].startswith("Rappel : facture")
    c.post(f"/crm/invoices/{inv['id']}/reminders", json={"to": "a@b.fr", "subject": one["subject"], "message": one["message"]})
    two = c.get(f"/crm/invoices/{inv['id']}/email", params={"purpose": "reminder"}).json()
    assert two["level"] == 2 and "40 €" in two["message"]
    assert len(c.get(f"/crm/invoices/{inv['id']}").json()["reminders"]) == 1

def test_marked_as_sent_on_chorus_pro(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    inv = issued(c, new_invoice(c, invoice_client(c)))
    out = c.post(f"/crm/invoices/{inv['id']}/mark-sent", json={"how": "chorus"}).json()
    assert (out["state"], out["sent_how"]) == ("sent", "chorus")
```

- [ ] **Étape 2 : les lancer, ils échouent** — `uv run pytest tests/api/test_email.py tests/api/test_crm_invoice_mail.py -q` ; attendu : `TypeError` sur `Email`, 404 sur les routes.

- [ ] **Étape 3 : écrire l'envoi**

- `SmtpMailer.send` : `From = formataddr((sender_name, adresse de SMTP_FROM))` si `sender_name` ; `Reply-To` ;
  jamais d'en-tête `Bcc` : la copie est ajoutée aux destinataires (`send_message(msg, to_addrs=[to, bcc])`) ; pièces jointes par `add_attachment`.
  `ConsoleMailer` journalise les noms des pièces jointes.
- Destinataires proposés : l'e-mail du client puis ceux de ses contacts ; `to` par défaut le premier.
  Expéditeur affiché « {nom de l'entreprise} via Pilao » ; « répondre à » et copie cachée : l'e-mail de
  l'entreprise (`contact_email`), sinon celui de l'utilisateur.
- Textes proposés (l'utilisateur les relit et les change) :
  - envoi : objet « Facture {numéro} — {entreprise} » ; « Bonjour,\n\nVeuillez trouver ci-joint notre facture
    {numéro} du {date}, d'un montant de {TTC} TTC, à régler avant le {échéance}.\n\nCordialement,\n{signataire
    ou entreprise}\n{entreprise} » ;
  - relance 1 : objet « Rappel : facture {numéro} » ; « Sauf erreur de notre part, la facture {numéro} du
    {date}, échue le {échéance}, reste à régler ({reste} TTC). Pourriez-vous nous indiquer la date prévue du
    règlement ? Si le paiement a été fait entre-temps, merci de ne pas tenir compte de ce message. » ;
  - relance 2 et suivantes : objet « Deuxième relance : facture {numéro} » ; « Malgré notre précédent rappel,
    la facture {numéro} du {date} reste impayée ({reste} TTC). Merci de procéder au règlement sous 8 jours.
    Passé ce délai, des pénalités de retard ({pénalités}) [et l'indemnité forfaitaire de 40 € pour frais de
    recouvrement] pourront être appliquées. » (l'indemnité seulement pour une entreprise ou un acheteur public).
- `send` et `remind` : facture émise non annulée (409 `not_issued`), fichier prêt (409 `not_ready`) ; relance
  refusée sur une facture payée (409 `paid`) ; e-mail parti → `sent_at`, `sent_to`, `sent_how = "email"` (ou une
  ligne de relance, `level = relances + 1`) ; journal `crm.invoice_sent` / `crm.invoice_reminded`. Un e-mail qui
  échoue (503) n'enregistre rien.

- [ ] **Étape 4 : relancer** — attendu : tout passe, ainsi que `tests/api/test_auth*.py` (e-mails existants).

- [ ] **Étape 5 : commit** — `git commit -m "crm : envoi et relances des factures"`.

---

### Task 11: exports — liste Excel et fichier du comptable

**Fichiers :**
- Créer : `apps/api/app/services/crm_invoice_exports.py` ; modifier `apps/api/app/routers/crm_invoices.py`
- Test : `apps/api/tests/api/test_crm_invoice_exports.py`

**Interfaces :**
- Produit : `GET /crm/invoices/export.xlsx` (mêmes filtres que la liste) ; `GET /crm/invoices/accounting`
  (`from`, `to`, `format=xlsx|csv`, `part=sales|payments` pour le CSV) ; `sales_rows(db, org_id, start, end) ->
  list[SaleRow]` ; `payment_rows(...) -> list[PaymentRow]`.

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
def test_the_accountant_gets_one_line_per_invoice_and_rate(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    inv = issued(c, new_invoice(c, invoice_client(c)))
    c.post(f"/crm/invoices/{inv['id']}/payments", json={"paid_on": paris_today().isoformat(),
                                                        "amount_cents": 5_000, "method": "cheque"})
    span = {"from": paris_today().replace(day=1).isoformat(), "to": paris_today().isoformat()}
    book = load_workbook(io.BytesIO(c.get("/crm/invoices/accounting", params={**span, "format": "xlsx"}).content))
    assert book.sheetnames == ["Ventes", "Encaissements"]
    rows = list(book["Ventes"].iter_rows(values_only=True))
    assert rows[0] == ("Date", "Numéro", "Type", "Client", "SIREN du client", "Taux de TVA", "Base HT", "TVA", "TTC")
    assert [r[5:] for r in rows[1:]] == [(0.2, 100.0, 20.0, 120.0), (0.1, 50.0, 5.0, 55.0)]
    assert list(book["Encaissements"].iter_rows(values_only=True))[1][3:] == (50.0, "Chèque")
    csv = c.get("/crm/invoices/accounting", params={**span, "format": "csv", "part": "sales"})
    assert csv.headers["content-type"].startswith("text/csv")
    assert csv.content.startswith(b"\xef\xbb\xbfDate;Num")
    assert ";100,00;20,00;120,00" in csv.content.decode("utf-8-sig")

def test_drafts_are_not_for_the_accountant(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    new_invoice(c, invoice_client(c))
    span = {"from": "2000-01-01", "to": paris_today().isoformat(), "format": "xlsx"}
    book = load_workbook(io.BytesIO(c.get("/crm/invoices/accounting", params=span).content))
    assert book["Ventes"].max_row == 1

def test_the_list_exports_to_excel(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    new_invoice(c, invoice_client(c), title="Vitres")
    sheet = load_workbook(io.BytesIO(c.get("/crm/invoices/export.xlsx").content)).active
    assert sheet["B2"].value == "Brouillon" and sheet["D2"].value == "Vitres"
```

- [ ] **Étape 2 : les lancer, ils échouent** — `uv run pytest tests/api/test_crm_invoice_exports.py -q` ; attendu : 404.

- [ ] **Étape 3 : écrire les exports**

- Ventes : factures et avoirs émis (annulées comprises : l'avoir les compense) dont `issued_on` est dans la
  période, une ligne par taux ; type « Facture » ou « Avoir » ; montants en euros (nombres, 2 décimales), taux
  en fraction (0,2). Encaissements : Date, Numéro, Client, Montant, Moyen (libellés français de la tâche 15).
- CSV : `;`, virgule décimale, UTF-8 avec BOM, nom `ventes-AAAA-MM-JJ-AAAA-MM-JJ.csv` /
  `encaissements-….csv` ; Excel `comptabilite-….xlsx`. Période de 366 jours au plus (422 `bad_range`).
- Liste : colonnes Numéro, État, Client, Objet, Date, Échéance, TTC, Reste à payer (`factures.xlsx`).

- [ ] **Étape 4 : relancer** — attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : exports des factures et du comptable"`.

---

### Task 12: les statistiques (API et Excel)

**Fichiers :**
- Créer : `apps/api/app/services/crm_stats.py`, `apps/api/app/schemas/crm_stats.py`, `apps/api/app/routers/crm_stats.py`
- Test : `apps/api/tests/api/test_crm_stats.py`

**Interfaces :**
- Consomme : `_Costs` de `crm_follow_up` (rendu public : `Costs`), `margin_bp`, `quote_out`, factures émises.
- Produit :
  - `StatsOut(year, figures: FiguresOut(revenue_ht_cents, cost_cents | None, costs_missing, margin_bp | None,
    collected_cents), months: list[MonthOut(month, contracts_cents, quotes_cents, free_cents)] (12),
    sources: SourcesOut(contracts_cents, quotes_cents, free_cents), top_clients: list[ClientRevenueOut(client_id,
    name, revenue_ht_cents)] (10 au plus), profitability: list[ProfitRowOut(kind: Literal["contract", "project"],
    id, label, client_name, sold_cents | None, invoiced_cents, cost_cents | None, margin_bp | None, href)],
    agents: list[AgentYearOut(agent_id, name, minutes, days, cost_cents | None)], quotes: QuoteYearOut(
    success_rate_bp, average_decision_days | None, won_ht_cents, lost_ht_cents, average_margin_bp),
    contracts: ContractYearOut(recurring_yearly_cents, recurring_monthly_cents, visits_done, visits_planned))` ;
  - routes : `GET /crm/stats?year=`, `GET /crm/stats.xlsx?year=` ; service `build(db, org_id, year, today) ->
    StatsOut`.

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
def test_the_year_in_four_figures(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    cl = invoice_client(c)
    a = issued(c, new_invoice(c, cl))                       # 150,00 HT
    issued(c, new_invoice(c, cl, lines=LINES[:1]))          # 100,00 HT
    c.post(f"/crm/invoices/{a['id']}/cancel")               # avoir : −150,00
    c.post(f"/crm/invoices/{new_invoice(c, cl)}/issue")
    year = paris_today().year
    s = c.get("/crm/stats", params={"year": year}).json()
    assert s["figures"]["revenue_ht_cents"] == 25_000
    assert s["months"][paris_today().month - 1]["free_cents"] == 25_000
    assert s["top_clients"] == [{"client_id": cl, "name": "Résidence Les Tilleuls", "revenue_ht_cents": 25_000}]
    assert s["figures"]["margin_bp"] is None  # rien de pointé

def test_profitability_uses_the_invoiced_amount_and_the_clocked_cost(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    k = contract_with_clocked_hours(c, db, minutes=120, hourly_cost_cents=2_000)   # coût 40,00
    i = c.post(f"/crm/contracts/{k}/invoices", json={"day": paris_today().isoformat()}).json()
    issued(c, i["id"])
    row = next(r for r in c.get("/crm/stats", params={"year": paris_today().year}).json()["profitability"]
               if r["id"] == k)
    assert row["cost_cents"] == 4_000 and row["invoiced_cents"] == i["total_ht_cents"]
    assert row["margin_bp"] == margin_bp(i["total_ht_cents"], 4_000) and row["href"] == f"/crm/contrats/{k}"

def test_stats_export_and_isolation(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    book = load_workbook(io.BytesIO(c.get("/crm/stats.xlsx", params={"year": 2027}).content))
    assert book.sheetnames == ["Synthèse", "Mois", "Clients", "Rentabilité", "Heures", "Devis"]
    assert crm_company(make_client, outbox, db, modules=("veille",), n=2).get("/crm/stats").status_code == 403
```

- [ ] **Étape 2 : les lancer, ils échouent** — `uv run pytest tests/api/test_crm_stats.py -q` ; attendu : 404.

- [ ] **Étape 3 : écrire les statistiques**

- CA = HT des factures et avoirs émis dont `issued_on` est dans l'année ; un avoir compte dans la source de la
  facture qu'il annule (`contract` → contrats ; `quote`, `project` → « devis et chantiers » ; `free` → libres).
- Coût réel : `Costs` sur les passages de l'année (contrats et chantiers) ; `None` + `costs_missing` si un coût
  manque ; marge = `margin_bp(CA, coût)` seulement avec des minutes pointées.
- Encaissé : paiements dont `paid_on` est dans l'année. 10 premiers clients par CA, à égalité par nom.
- Rentabilité : un contrat actif ou une facture dans l'année ; vendu = prix annuel × jours du contrat dans
  l'année jusqu'à aujourd'hui ÷ 365 (contrat) ou total du devis (chantier) ; marge sur le facturé s'il y en a,
  sinon sur le vendu ; « — » (`None`) sans heure pointée. `href` : `/crm/contrats/{id}` ou `/crm/chantiers/{id}`.
- Agents : minutes, jours (dates de Paris distinctes d'arrivée), coût. Devis décidés dans l'année : taux de
  réussite, délai moyen `decided_at − sent_at` en jours entiers, montants gagnés et perdus, marge moyenne
  pondérée (tâche 14). Contrats : récurrent = Σ prix annuel des contrats actifs (et ÷ 12) ; passages faits ou
  prévus (non annulés) de l'année jusqu'à aujourd'hui.
- Année par défaut : celle de Paris ; 2000 à 2100 (422 sinon). Excel : six feuilles, en euros.

- [ ] **Étape 4 : relancer** — attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : statistiques"`.

---

### Task 13: les heures pour la paie

**Fichiers :**
- Créer : `apps/api/app/domain/crm_payroll.py`, `apps/api/app/services/crm_payroll.py` ; routes dans
  `apps/api/app/routers/crm_stats.py` ; schémas dans `apps/api/app/schemas/crm_stats.py`
- Tests : `apps/api/tests/domain/test_crm_payroll.py`, `apps/api/tests/api/test_crm_payroll.py`

**Interfaces :**
- Consomme : `french_holidays` (lot 2) ; pointages `CrmVisitAgent`.
- Produit :
  - `@dataclass(frozen=True) HoursSplit(total: int, night: int, sunday: int, holiday: int)` ;
    `split_minutes(arrived: datetime, left: datetime) -> HoursSplit` ;
  - `PayrollOut(month: str, agents: list[PayrollAgentOut(agent_id, name, minutes, night_minutes, sunday_minutes,
    holiday_minutes, days, cost_cents | None, to_fix, lines: list[PayrollLineOut(visit_id, day, client_name,
    title, arrived_at, left_at, minutes, corrected, to_fix)])])` ;
  - routes : `GET /crm/payroll?month=AAAA-MM`, `GET /crm/payroll.xlsx?month=AAAA-MM`.

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
def paris(*a: int) -> datetime:
    return datetime(*a, tzinfo=PARIS)

def test_evening_night_and_sunday() -> None:
    assert split_minutes(paris(2027, 1, 11, 20), paris(2027, 1, 11, 23)) == HoursSplit(180, 120, 0, 0)
    assert split_minutes(paris(2027, 1, 16, 22), paris(2027, 1, 17, 2)) == HoursSplit(240, 240, 120, 0)
    assert split_minutes(paris(2027, 1, 18, 5), paris(2027, 1, 18, 8)) == HoursSplit(180, 60, 0, 0)

def test_a_public_holiday() -> None:
    assert split_minutes(paris(2027, 7, 14, 9), paris(2027, 7, 14, 12)) == HoursSplit(180, 0, 0, 180)

def test_the_spring_clock_change_counts_the_real_time() -> None:
    start = datetime(2027, 3, 28, 0, 30, tzinfo=UTC)          # 01:30 à Paris
    assert split_minutes(start, start + timedelta(hours=2)).total == 120
    assert split_minutes(start, start + timedelta(hours=2)).night == 120
```

```python
def test_the_month_of_each_agent(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    karim = new_agent(c, "Karim Benali", hourly_cost_cents=2_000)
    clocked(c, db, karim, paris(2027, 1, 16, 20), paris(2027, 1, 16, 23))   # samedi soir
    clocked(c, db, karim, paris(2027, 1, 17, 8), None)                       # sans départ
    out = c.get("/crm/payroll", params={"month": "2027-01"}).json()
    a = out["agents"][0]
    assert (a["minutes"], a["night_minutes"], a["sunday_minutes"], a["days"]) == (180, 120, 0, 1)
    assert a["cost_cents"] == 6_000 and a["to_fix"] == 1
    assert [l["to_fix"] for l in a["lines"]] == [False, True]
    book = load_workbook(io.BytesIO(c.get("/crm/payroll.xlsx", params={"month": "2027-01"}).content))
    assert book.sheetnames == ["Totaux", "Détail"]
    assert list(book["Totaux"].iter_rows(values_only=True))[1][:6] == ("Karim Benali", 3.0, 2.0, 0.0, 0.0, 1)

def test_payroll_stays_in_its_company(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    karim = new_agent(c, "Karim Benali")
    clocked(c, db, karim, paris(2027, 1, 11, 8), paris(2027, 1, 11, 10))
    c2 = crm_company(make_client, outbox, db, n=2)
    assert c2.get("/crm/payroll", params={"month": "2027-01"}).json()["agents"] == []
```

- [ ] **Étape 2 : les lancer, ils échouent** — `uv run pytest tests/domain/test_crm_payroll.py tests/api/test_crm_payroll.py -q` ; attendu : `ModuleNotFoundError`.

- [ ] **Étape 3 : écrire le calcul et la route**

- `split_minutes` : de minute en minute en UTC (au plus 24 h × 60), chaque minute lue en heure de Paris :
  nuit si `heure ≥ 21` ou `heure < 6` ; dimanche si `weekday() == 6` ; férié si la date est dans
  `french_holidays`. Les trois sont des « dont » qui peuvent se recouper.
- Mois : celui du jour d'arrivée à Paris. Un pointage avec arrivée sans départ : ligne `to_fix`, jamais comptée.
  Agents archivés gardés s'ils ont des lignes ; tri par nom. Coût : minutes × coût horaire de l'agent, sinon coût
  chargé du Profil, sinon `None`. Pas de montant de paie, pas de majoration en euros.
- Excel : « Totaux » (Agent, Heures, dont nuit, dont dimanche, dont fériés, Jours, À corriger) en heures
  décimales ; « Détail » (Agent, Jour, Client, Passage, Arrivée, Départ, Heures, Corrigé, À corriger). Nom
  `heures-AAAA-MM.xlsx`. Mois mal écrit → 422.

- [ ] **Étape 4 : relancer** — attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : heures pour la paie"`.

---

### Task 14: ailleurs dans le CRM (API) — tableau de bord, contrats, clients, devis, chantiers

**Fichiers :**
- Modifier : `apps/api/app/services/crm_dashboard.py`, `crm_contracts.py`, `crm_clients.py`, `crm_quotes.py`,
  `crm_follow_up.py`, `apps/api/app/schemas/crm.py`, `crm_execution.py`, `apps/api/app/exports/quote_docx.py`,
  `apps/api/app/services/quotes.py` (`_doc_data`), `apps/api/app/routers/crm_quotes.py`
- Tests : `apps/api/tests/api/test_crm_dashboard.py`, `test_crm_contracts.py`, `test_crm_clients.py`,
  `test_crm_quotes.py`, `test_crm_follow_up.py`, `apps/api/tests/exports/test_quote_docx.py` (complétés)

**Interfaces :**
- Produit :
  - `DashboardCardsOut` + `draft_ht_cents`, `to_collect_ttc_cents`, `late_ttc_cents`, `collected_month_cents`,
    `revenue_year_ht_cents`, `revenue_last_year_same_day_ht_cents` ; `TodoOut.kind` + `invoice_ready`,
    `invoice_late`, `project_to_invoice` ; `CrmDashboardOut.projects: list[ProjectProgressOut(id, title,
    client_name, cost_cents | None, planned_cost_cents | None, budget_bp | None)]` ;
  - `ContractStatsOut` + `visits_month_done`, `visits_month_planned`, `late_count` ; `ContractOut` +
    `visits_year_done`, `visits_year_planned` ;
  - `ClientItemOut` + `invoiced_12m_ht_cents`, `to_collect_ttc_cents` ;
  - `POST /crm/quotes/{id}/copy` (`QuoteCopyIn(client_id: UUID | None)`, 201, `CrmQuoteOut`) ;
    `CrmQuoteStatsOut.average_margin_bp` pondérée par le total ;
  - `QuoteDocData.mediator: str | None` ; `ProjectFiguresOut` + `planned_cost_cents`, `budget_bp`.

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
def test_the_dashboard_counts_the_money(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    cl = invoice_client(c)
    new_invoice(c, cl)
    late = issued(c, new_invoice(c, cl))
    db.execute(update(CrmInvoice).where(CrmInvoice.id == uuid.UUID(late["id"]))
               .values(due_on=paris_today() - timedelta(days=8)))
    out = c.get("/crm/dashboard").json()
    assert out["cards"]["draft_ht_cents"] == 15_000 and out["cards"]["late_ttc_cents"] == 17_500
    assert {t["kind"] for t in out["todo"]} >= {"invoice_ready", "invoice_late"}
    row = next(t for t in out["todo"] if t["kind"] == "invoice_late")
    assert row["href"] == f"/crm/factures/{late['id']}?relancer=1"

def test_a_finished_project_with_something_left_to_invoice(make_client, outbox, db, queue, converter) -> None:
    c = crm_company(make_client, outbox, db)
    project = project_from_quote(c, queue, converter, hour_price=3_000)
    c.post(f"/crm/projects/{project}/finish")
    assert "project_to_invoice" in {t["kind"] for t in c.get("/crm/dashboard").json()["todo"]}

def test_contract_visits_of_the_year_and_clients_money(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    billing_ready(c)
    cl = invoice_client(c)
    issued(c, new_invoice(c, cl))
    row = next(r for r in c.get("/crm/clients").json() if r["id"] == cl)
    assert (row["invoiced_12m_ht_cents"], row["to_collect_ttc_cents"]) == (15_000, 17_500)
    stats = c.get("/crm/contracts").json()["stats"]
    assert {"visits_month_done", "visits_month_planned", "late_count"} <= stats.keys()

def test_a_quote_is_copied_for_another_client(make_client, outbox, db, queue, converter) -> None:
    c = crm_company(make_client, outbox, db)
    q = accepted_quote(c, queue, converter, new_client(c, "Résidence"))
    other = new_client(c, "Clinique")
    copy = c.post(f"/crm/quotes/{q}/copy", json={"client_id": other}).json()
    assert copy["stage"] == "draft" and copy["client_id"] == other and copy["number"] != c.get(f"/crm/quotes/{q}").json()["number"]

def test_the_average_margin_is_weighted(make_client, outbox, db, queue, converter) -> None:
    # 1 000 € à 50 % et 100 € à 10 % → 46,36 %, pas 30 %
    assert quotes_with_margins(make_client, outbox, db, queue, converter)["average_margin_bp"] == 4636

def test_a_quote_to_a_person_names_the_mediator() -> None:  # tests/exports/test_quote_docx.py
    assert "Médiateur de la consommation : CM2C" in text_of(build_quote(data(mediator="CM2C")).to_bytes())

def test_the_budget_of_a_project(make_client, outbox, db, queue, converter) -> None:
    c = crm_company(make_client, outbox, db)
    project = project_from_quote(c, queue, converter, hour_price=3_000, hour_cost=2_000, hours="10")  # prévu 200 €
    clocked_visit(c, db, project, minutes=300, hourly_cost_cents=2_000)                             # 100 €
    f = c.get(f"/crm/projects/{project}/figures").json()
    assert (f["planned_cost_cents"], f["budget_bp"]) == (20_000, 5000)
```

- [ ] **Étape 2 : les lancer, ils échouent** — `uv run pytest tests/api/test_crm_dashboard.py tests/api/test_crm_contracts.py tests/api/test_crm_clients.py tests/api/test_crm_quotes.py tests/api/test_crm_follow_up.py -q` ; attendu : les nouveaux tests échouent.

- [ ] **Étape 3 : écrire les ajouts**

- « À traiter » : `invoice_ready` « Facture prête à émettre » (brouillons préparés par la nuit, `created_by`
  nul) → `/crm/factures/{id}` ; `invoice_late` « Facture {numéro} en retard : relancer » quand `reminder_due`
  n'est pas nul → `/crm/factures/{id}?relancer=1` ; `project_to_invoice` « Chantier terminé : reste à facturer »
  (chantier `done` dont le devis a un reste, ou sans devis et sans aucune facture) → `/crm/chantiers/{id}`.
- CA de l'année et de l'an dernier à la même date (du 1er janvier au même jour et mois).
- « Chantiers en cours » : chantiers `in_progress` ; `planned_cost_cents` = Σ quantité × coût des lignes du devis
  sans options (`line_cost_cents`, `None` si un coût manque) ; `budget_bp = coût réel × 10 000 ÷ prévu`.
- Contrats : passages non annulés du mois (faits / prévus) ; par contrat, ceux de l'année civile ; `late_count`
  = contrats ayant une facture en retard.
- Clients : HT émis sur 365 jours (avoirs déduits), TTC restant à encaisser.
- Copie d'un devis du CRM seulement (devis d'un dossier → 409 `in_dossier`) : mêmes lignes, objet, TVA, validité
  et prix global, nouveau numéro (`_next_seq` sous `lock_org`), étape `draft`, fichiers refaits (`_make_files`) ;
  client archivé refusé.
- Marge moyenne : `Σ(marge × total) ÷ Σ total` sur les devis acceptés des 12 derniers mois qui ont une marge.
- Devis à un particulier : « Médiateur de la consommation : {texte des réglages} » sous « Bon pour accord »,
  ou `[À COMPLÉTER : médiateur de la consommation]` s'il manque.

- [ ] **Étape 4 : relancer** — attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : chiffres sur le tableau de bord, les contrats, les clients et les devis"`.

---

### Task 15: écran — menu, aides du front et onglet « Facturation » du Profil

**Fichiers :**
- Créer : `apps/web/lib/invoices.ts`, `apps/web/lib/invoices.test.ts`,
  `apps/web/components/profile/billing-settings.tsx`
- Modifier : `apps/web/lib/modules.ts` (+ test), `apps/web/lib/types.ts`, `apps/web/lib/crm.ts` (+ test),
  `apps/web/app/(app)/profil/page.tsx`, `apps/web/components/crm/client-form.tsx`,
  `apps/web/components/crm/contract-form.tsx`, `apps/web/components/crm/team-forms.tsx`

**Interfaces :**
- Produit (`lib/invoices.ts`) : `INVOICE_STATE_LABELS` (`draft` « Brouillon », `issued` « Émise », `sent`
  « Envoyée », `partly_paid` « Payée en partie », `paid` « Payée », `cancelled` « Annulée ») ; `LATE_LABEL =
  "En retard"` ; `INVOICE_FILTERS` (`brouillons`, `a-encaisser`, `en-retard`, `payees`, `toutes` → `draft`,
  `to_collect`, `late`, `paid`, `all`) ; `invoicesPath(filter: string, q: string): string` ; `VAT_OPTIONS`
  (« 20 % », « 10 % », « 5,5 % », « 2,1 % », « 0 % ») ; `PAYMENT_METHOD_LABELS` (« Virement », « Chèque »,
  « Espèces », « Carte », « Prélèvement ») ; `QUOTE_PART_LABELS` (« Acompte », « Situation », « Solde ») ;
  `roundHalfUp(x: number): number` ; `lineTotal(quantity: string, priceCents: number): number` ;
  `draftTotals(lines): { ht: number; vat: { rate: number; base: number; vat: number }[]; ttc: number }` ;
  `budgetTone(bp: number | null): "green" | "amber" | "red" | "slate"` ;
- `lib/crm.ts` : `validUntilText(validUntil: string | null, today: string): string`.
- Menu : « Factures » (`/crm/factures`, icône `invoice`) et « Statistiques » (`/crm/statistiques`, icône
  `chart`) entre « Chantiers » et « Équipe ».

- [ ] **Étape 1 : écrire les tests qui échouent**

```ts
it("rounds half away from zero like the server", () => {
  expect(lineTotal("2.5", 1999)).toBe(4998);
  expect(lineTotal("0,5", -1001)).toBe(-501);
});
it("counts the VAT per rate", () => {
  expect(draftTotals([
    { quantity: "1", price_cents: 10000, vat_bp: 2000 },
    { quantity: "2", price_cents: 2500, vat_bp: 1000 },
    { quantity: "1", price_cents: -1000, vat_bp: 2000 },
  ])).toEqual({ ht: 14000, vat: [{ rate: 2000, base: 9000, vat: 1800 }, { rate: 1000, base: 5000, vat: 500 }], ttc: 16300 });
});
it("builds the list address", () => {
  expect(invoicesPath("en-retard", "")).toBe("/crm/invoices?filter=late");
  expect(invoicesPath("toutes", "Vitres")).toBe("/crm/invoices?filter=all&q=Vitres");
});
it("says how long a quote is valid", () => {
  expect(validUntilText("2027-02-12", "2027-02-07")).toBe("valable jusqu'au 12/02/2027 (dans 5 jours)");
  expect(validUntilText("2027-02-07", "2027-02-07")).toBe("valable jusqu'au 07/02/2027 (aujourd'hui)");
  expect(validUntilText("2027-02-04", "2027-02-07")).toBe("expiré depuis le 04/02/2027");
});
it("colours the budget", () => {
  expect([budgetTone(5000), budgetTone(9000), budgetTone(10500), budgetTone(null)])
    .toEqual(["green", "amber", "red", "slate"]);
});
it("shows Factures and Statistiques in the CRM", () => {
  expect(navFor(["crm"]).map((n) => n.label)).toEqual([
    "Tableau de bord", "Planning", "Clients", "Devis", "Contrats", "Chantiers", "Factures", "Statistiques", "Équipe",
  ]);
});
```

- [ ] **Étape 2 : les lancer, ils échouent** — `pnpm test lib/invoices.test.ts lib/crm.test.ts lib/modules.test.ts` ;
  attendu : module introuvable, menu sans « Factures ».

- [ ] **Étape 3 : écrire les aides, les types et les formulaires**

- Types `Invoice`, `InvoiceItem`, `Invoices`, `BillingSettings`, `QuoteBilling`, `Stats`, `Payroll` miroirs des
  schémas des tâches 3 à 14.
- Onglet « Facturation » du Profil (avec le CRM seulement ; `id: "facturation"`) : groupes « Mentions
  légales » (n° de TVA, capital, RCS ou RM et ville, assureur), « Paiement » (IBAN, BIC, délai en jours,
  pénalités), « TVA » (régime normal ou franchise « TVA non applicable, art. 293 B du CGI », « TVA acquittée sur
  les débits »), « Particuliers » (médiateur), « Produits » (majoration en %), « Numérotation » (préfixe,
  prochain numéro, aperçu « Prochaine facture : F-2027-0001 », « Dernière émise : … »), « Bas de facture ».
  Erreurs 422 affichées sous le champ.
- Fiche client : « N° de TVA intracommunautaire (facultatif) ». Contrat : « Facturer en fin de période (terme
  échu) / en début de période (terme à échoir) », « Taux de TVA », et pour un acheteur public « N° d'engagement »
  et « Code service (Chorus Pro) ». Produit : « Prix de vente (facultatif) ».

- [ ] **Étape 4 : relancer** — `pnpm test && pnpm lint && pnpm typecheck` ; attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : menu, aides des factures et réglages de facturation (écran)"`.

---

### Task 16: écran — liste des factures et page d'une facture

**Fichiers :**
- Créer : `apps/web/app/(app)/crm/factures/page.tsx`, `apps/web/app/(app)/crm/factures/nouvelle/page.tsx`,
  `apps/web/app/(app)/crm/factures/[id]/page.tsx`, `apps/web/components/crm/invoice-editor.tsx`,
  `apps/web/components/crm/invoice-actions.tsx` (envoyer, relancer, paiement, Chorus Pro, avoir)

**Interfaces :**
- Consomme : `lib/invoices.ts` (tâche 15) ; routes des tâches 4 à 11.

- [ ] **Étape 1 : écrire le test qui échoue** — dans `lib/invoices.test.ts` :

```ts
it("tells what the invoice page offers in each state", () => {
  expect(invoiceActions({ state: "draft", late: false, file_status: "none", kind: "free" }))
    .toEqual(["edit", "issue", "delete"]);
  expect(invoiceActions({ state: "issued", late: false, file_status: "ready", kind: "free" }))
    .toEqual(["download", "send", "mark_sent", "pay", "cancel"]);
  expect(invoiceActions({ state: "sent", late: true, file_status: "ready", kind: "free" }))
    .toEqual(["download", "remind", "pay", "cancel"]);
  expect(invoiceActions({ state: "paid", late: false, file_status: "ready", kind: "free" }))
    .toEqual(["download", "copy"]);
  expect(invoiceActions({ state: "cancelled", late: false, file_status: "ready", kind: "free" }))
    .toEqual(["download", "copy"]);
  expect(invoiceActions({ state: "issued", late: false, file_status: "error", kind: "credit" }))
    .toEqual(["remake"]);
});
```

- [ ] **Étape 2 : le lancer, il échoue** — `pnpm test lib/invoices.test.ts` ; attendu : `invoiceActions` absent.

- [ ] **Étape 3 : écrire `invoiceActions` et les pages**

- Liste : quatre chiffres (« À facturer » HT, « À encaisser » TTC, « En retard » TTC et nombre, « Encaissé ce
  mois-ci ») ; onglets des filtres ; recherche ; colonnes Numéro (ou « Brouillon »), Client, Objet, Date,
  Échéance, TTC, Reste à payer, état (badge, « En retard » en rouge) ; « Nouvelle facture » ; « Exporter » (la
  liste en Excel) et « Export comptable » (période, « Excel », « Ventes (CSV) », « Encaissements (CSV) »).
- Page d'un brouillon : éditeur de lignes (désignation, unité, quantité, prix HT, TVA, ligne « sans prix » en
  jaune ; « Reprendre de ma liste de prix » comme dans l'éditeur de devis), totaux par taux en direct (`draftTotals`), note, période, n° d'engagement et code service, case
  « Autoliquidation (sous-traitance BTP) » ; encadré « À compléter avant d'émettre » avec les liens de `missing` ;
  « Émettre la facture » (fenêtre : « Une fois émise, la facture ne se modifie plus. ») ; « Supprimer le
  brouillon ».
- Page d'une facture émise : en-tête numéro, état, échéance, reste à payer ; « Télécharger le PDF » (et le Word) ;
  fichier en préparation « Le fichier se prépare… » (relu toutes les 3 s), en erreur avec « Refaire le fichier » ;
  « Envoyer par e-mail » (fenêtre préremplie par `/email?purpose=send`, destinataires proposés, « Le PDF est
  joint. Vous recevez une copie. ») ; « Marquer comme envoyée » ; acheteur public : « Déposer sur Chorus Pro »
  (fenêtre : « 1. Téléchargez la facture (PDF Factur-X). 2. Ouvrez Chorus Pro (chorus-pro.gouv.fr), Factures
  émises, Déposer une facture. 3. Déposez le fichier, vérifiez le n° d'engagement et le code service, envoyez. »
  puis « C'est fait : marquer comme déposée ») ; « Enregistrer un paiement » (date, montant prérempli du reste,
  moyen, note) et la liste des paiements (« Supprimer ») ; « Relancer » (fenêtre préremplie, niveau 1 ou 2,
  ouverte d'office avec `?relancer=1`) et l'historique des relances ; « Annuler par un avoir » (fenêtre :
  « Un avoir AV-… annule toute la facture. Pour la corriger, copiez-la ensuite en brouillon. ») ; « Copier en
  brouillon ». Liens vers l'avoir ou la facture annulée, le contrat, le devis, le chantier.

- [ ] **Étape 4 : relancer** — `pnpm test && pnpm lint && pnpm typecheck && pnpm build` ; attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : liste et page des factures"`.

---

### Task 17: écran — « Facturer » depuis le contrat, le devis et le chantier

**Fichiers :**
- Créer : `apps/web/components/crm/invoice-cards.tsx` (carte « Factures » réutilisée),
  `apps/web/components/crm/quote-billing.tsx` (fenêtre acompte, situation, solde)
- Modifier : `apps/web/app/(app)/crm/contrats/[id]/page.tsx`, `apps/web/app/(app)/crm/devis/[id]/page.tsx`,
  `apps/web/app/(app)/crm/chantiers/[id]/page.tsx`, `apps/web/app/(app)/crm/clients/[id]/page.tsx`,
  `apps/web/components/crm/quote-stage.tsx`, `apps/web/components/crm/follow-up.tsx`

**Interfaces :**
- Consomme : routes des tâches 7, 8, 14 ; `validUntilText`, `budgetTone` (tâche 15).

- [ ] **Étape 1 : écrire le test qui échoue** — dans `lib/invoices.test.ts` :

```ts
it("proposes the quote part from what is left", () => {
  expect(quotePartPreview({ part: "advance", percentBp: 3000 }, { agreed: 1000000, invoiced: 0 })).toBe(300000);
  expect(quotePartPreview({ part: "progress", percentBp: 6000 }, { agreed: 1000000, invoiced: 300000 })).toBe(300000);
  expect(quotePartPreview({ part: "balance" }, { agreed: 1000000, invoiced: 600000 })).toBe(400000);
});
```

- [ ] **Étape 2 : le lancer, il échoue** — attendu : `quotePartPreview` absent.

- [ ] **Étape 3 : écrire `quotePartPreview` et les écrans**

- Devis accepté : bouton « Facturer » → fenêtre « Acompte » (pourcentage ou montant), « Situation »
  (avancement global en %), « Solde » ; aperçu du montant ; tableau « Convenu · Déjà facturé · Reste à
  facturer » toujours visible ; carte « Factures » du devis. Tout devis du CRM : « Copier » (client au choix).
  En-tête : `validUntilText`.
- Contrat : carte « Factures » (dernières factures, reste à encaisser) et « Facturer une période » (jour choisi,
  la période qui le contient) ; champs de facturation dans le formulaire (tâche 15).
- Chantier : carte « Factures » ; « Facturer » → avec devis, la fenêtre du devis ; sinon et toujours,
  « Au temps passé » (aperçu `/time` : heures, taux, produits ; dates modifiables) ; barre « Budget consommé »
  (`budget_bp`, couleur `budgetTone`, « Coût réel 100,00 € sur 200,00 € prévus »).
- Fiche client : carte « Factures » (filtre `client_id`), « Nouvelle facture » pour ce client.

- [ ] **Étape 4 : relancer** — `pnpm test && pnpm lint && pnpm typecheck && pnpm build` ; attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : facturer depuis le contrat, le devis et le chantier"`.

---

### Task 18: écran — Statistiques, Heures, vue Mois, tableau de bord et listes

**Fichiers :**
- Créer : `apps/web/app/(app)/crm/statistiques/page.tsx`, `apps/web/components/crm/payroll.tsx`,
  `apps/web/components/crm/month-view.tsx`
- Modifier : `apps/web/app/(app)/crm/equipe/page.tsx` (onglet « Heures »), `apps/web/app/(app)/crm/planning/page.tsx`
  (vue « Mois »), `apps/web/app/(app)/crm/page.tsx`, `apps/web/app/(app)/crm/contrats/page.tsx`,
  `apps/web/app/(app)/crm/clients/page.tsx`, `apps/web/app/(app)/crm/devis/page.tsx`, `apps/web/lib/crm-execution.ts`
  (+ test)

**Interfaces :**
- Consomme : routes des tâches 12 à 14.
- Produit : `monthGrid(month: string): string[]` (jours du lundi avant le 1er au dimanche après le dernier, 35
  ou 42) ; `monthOf(day: string): string` ; `shiftMonth(month: string, n: number): string`.

- [ ] **Étape 1 : écrire le test qui échoue**

```ts
it("lays out a month from Monday to Sunday", () => {
  const days = monthGrid("2027-02");
  expect(days.length).toBe(28);
  expect([days[0], days[27]]).toEqual(["2027-02-01", "2027-02-28"]);
  const march = monthGrid("2027-03");
  expect([march[0], march.length, march[march.length - 1]]).toEqual(["2027-03-01", 35, "2027-04-04"]);
  expect(shiftMonth("2027-01", -1)).toBe("2026-12");
});
```

- [ ] **Étape 2 : le lancer, il échoue** — `pnpm test lib/crm-execution.test.ts` ; attendu : `monthGrid` absent.

- [ ] **Étape 3 : écrire les écrans**

- Statistiques : choix de l'année ; quatre chiffres (« CA facturé », « Coût réel », « Marge réelle »,
  « Encaissé ») ; « CA par mois » en barres empilées (Contrats, Devis et chantiers, Factures libres) ; « D'où
  vient l'argent » (sources, 10 premiers clients) ; « Rentabilité » triable par colonne, ligne → la fiche ;
  « Heures par agent » ; « Devis » ; « Contrats » ; « Tout exporter vers Excel ». Couleurs et axes selon la
  charte des graphiques du projet (barres en HTML et Tailwind, pas de bibliothèque).
- Équipe → « Heures » : choix du mois ; tableau Agent · Heures · dont nuit · dont dimanche · dont fériés · Jours
  · Coût · À corriger ; clic → détail des passages (corrigé marqué, « à corriger » en jaune avec lien vers le
  passage) ; « Exporter pour la paie ». Note : « Nuit : 21 h – 6 h. Pilao ne calcule ni salaire ni majoration. ».
- Planning → « Mois » à côté d'« Aujourd'hui » et « Semaine » : un carré par jour (`monthGrid`, passages de
  `GET /crm/visits` sur la grille), nombre de passages, pastilles de couleur des agents, clic → la semaine du jour.
- Tableau de bord : ligne d'indicateurs (À facturer, À encaisser dont en retard, Encaissé ce mois, CA de
  l'année et l'écart avec l'an dernier à la même date) ; les trois nouveaux « À traiter » ; carte « Chantiers en
  cours » avec la barre de budget.
- Contrats : indicateurs « Passages du mois : faits / prévus » et « Factures en retard » ; colonne « Passages
  {année} : faits / prévus ». Clients : colonnes « Facturé sur 12 mois » et « À encaisser ». Devis : « Marge
  moyenne (pondérée) » à la place de « Marge moyenne ».

- [ ] **Étape 4 : relancer** — `pnpm test && pnpm lint && pnpm typecheck && pnpm format:check && pnpm build` ;
  attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : statistiques, heures, vue mois et tableau de bord (écran)"`.

---

### Task 19: documentation, parcours navigateur et vérifications finales

**Fichiers :**
- Modifier : `docs/12-decisions.md` (ADR-060), `docs/04-specifications-fonctionnelles.md` (US-7.10 à 7.14),
  `docs/06-modele-de-donnees.md`, `docs/10-roadmap-taches.md`, `docs/13-questions-ouvertes.md`, `CLAUDE.md` (§6),
  `apps/web/e2e/journey.cjs`, `apps/web/e2e/README.md`, `apps/web/e2e/fixtures.py` (si besoin)

- [ ] **Étape 1 : la documentation**

- ADR-060 « CRM lot 3 : factures dans Pilao en Factur-X » : approche A, les 8 décisions du §12 de la conception,
  numéro à l'émission, avoir total, nuit de 21 h à 6 h, règles de ce plan (lookback 31 jours, `invoiced_through`,
  avoir refusé avec paiements, CA = factures émises).
- US-7.10 Facturer (contrat, devis, chantier, libre), US-7.11 Émettre et envoyer, US-7.12 Encaisser et relancer,
  US-7.13 Statistiques, US-7.14 Heures pour la paie, chacune avec ses critères d'acceptation.
- `docs/13` : plateforme agréée et dépôt automatique sur Chorus Pro (2027) ; suppression d'une entreprise
  (RGPD) contre conservation des factures 10 ans ; plages de nuit selon la convention de la propreté ;
  e-reporting des ventes aux particuliers.
- `CLAUDE.md` §6 : « Module CRM, lot 3 fait (ADR-060) : … ».

- [ ] **Étape 2 : le parcours navigateur** — après la partie « 16 ter » (lot 2), une partie « 16 quater » :
  Profil → Facturation (TVA, capital, RCS, IBAN) ; contrat → « Facturer une période » (mois dernier) → « Émettre »
  → fichier prêt (le worker local a LibreOffice) → « Télécharger le PDF » → « Envoyer par e-mail » (texte prérempli)
  → « Envoyée » → paiement du reste → « Payée » ; devis accepté → acompte 30 % → émettre → solde → émettre →
  « Reste à facturer 0,00 € » ; Statistiques (CA de l'année) ; Équipe → Heures → « Exporter pour la paie » ;
  le téléphone de l'agent n'a aucun lien vers les factures. Mettre à jour les nombres d'erreurs de console attendus
  dans `e2e/README.md`.

- [ ] **Étape 3 : toutes les vérifications**

```bash
cd apps/api && uv run ruff check . && uv run black --check . && uv run mypy app && uv run pytest -q
cd apps/web && pnpm test && pnpm lint && pnpm typecheck && pnpm format:check && pnpm build
cd apps/web && node e2e/journey.cjs $W   # services locaux relancés (start-e2e.sh, API, worker, web)
```

Attendu : tout passe ; le parcours finit par « logout, guard still enforced ».

- [ ] **Étape 4 : commit** — `git commit -m "crm : ADR-060, US-7.10 à 7.14, parcours navigateur"`.
