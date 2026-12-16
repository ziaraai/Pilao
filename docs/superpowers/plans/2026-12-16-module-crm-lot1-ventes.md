# Module CRM, lot 1 (Ventes) — plan

> **Pour l'exécution :** utiliser superpowers:subagent-driven-development ou superpowers:executing-plans,
> tâche par tâche. Les cases `- [ ]` servent au suivi.

**But :** ajouter à Pilao le module « CRM » (clients, devis, contrats d'entretien, tableau de bord) et le choix
de l'espace dans le menu, où l'espace ouvert replie l'autre.

**Architecture :** un module `crm` de plus dans le registre (ADR-041), avec ses tables `crm_*` sous `org_id`, ses
routes `/crm/...` gardées par `require_module("crm")` et ses pages `app/(app)/crm/...`. Les devis du CRM sont
des `Quote` comme ceux des consultations : même numérotation, même Word / PDF, même tâche `draft_quote`. Un
devis peut maintenant exister sans dossier. Le menu groupe les modules en deux espaces (`appels-offres`,
`crm`) par des fonctions pures de `lib/modules.ts`.

**Technique :** FastAPI, SQLAlchemy 2, Alembic, Pydantic v2, RQ, PostgreSQL ; Next.js (App Router), Tailwind,
vitest ; Playwright pour le parcours.

**Conception :** `docs/superpowers/specs/2026-12-16-module-crm-lot1-ventes-design.md`

## Règles communes (valent pour chaque tâche)

- Code, tables et API en anglais ; textes de l'écran, messages d'erreur et documentation en français.
- Toute table métier porte `org_id` (`OrgScoped`) ; toute requête passe par la session cloisonnée (`ScopedDb`).
  Chaque route a un test qui prouve qu'une autre entreprise ne voit rien (404 ou liste vide).
- Montants en centimes HT (`integer` / `BigInteger`) ; dates en UTC en base, jours calculés à l'heure de Paris
  (`app.services.documents.PARIS`).
- Une migration Alembic par changement de schéma : ici une seule, `0038` (`down_revision = "0037"`).
- Aucun appel d'IA, aucun crédit dépensé dans le CRM.
- Seuils fixés par la conception : relance après **7** jours, devis « expire bientôt » dans les **7** jours,
  contrats à renouveler sur **90** jours, alerte de préavis **30** jours avant la date limite.
- Le CRM n'est **pas** dans les modules par défaut : `DEFAULT_MODULES == ("veille", "reponse")`.
- Python : `ruff`, `black`, `mypy` strict sur `app/`. Front : `eslint`, `prettier`, `strict`.
- Rien n'est poussé sans le « go » de l'utilisateur : un envoi met app.pilao.pro à jour.
- Commandes : `cd apps/api && uv run pytest <fichier> -q` ; `cd apps/web && pnpm test`.

## Points de vigilance (à tester, la conception ne les nomme pas)

1. **Un devis sans dossier dans le code existant des devis.** `_set_number`, `run_draft_quote` et
   `download` lisaient `quote.bid_id` sans condition. Un numéro pris par un devis du CRM doit citer son objet,
   sans planter (tâche 4).
2. **Les montants des anciens devis de consultation.** Ils n'ont pas de `total_ht_cents` enregistré : la liste
   du CRM doit les calculer au vol, pas afficher « — » (tâche 4).
3. **La reconduction tacite et les années bissextiles.** Un terme qui finit un 29 février passe au 28 février
   l'année suivante, et un terme déjà dépassé avance jusqu'à aujourd'hui (tâche 2).
4. **Une entreprise qui n'a que le CRM.** Elle doit atteindre « Ma liste de prix » et ses taux (routes
   aujourd'hui réservées à « reponse »), arriver sur `/crm` et jamais sur le tableau de bord des appels
   d'offres (tâches 1 et 7).
5. **Les doublons à l'import.** Un même SIRET déjà présent, ou deux lignes du fichier avec le même nom dans la
   même ville, ne créent qu'un client ; un CSV séparé par « ; » et encodé en Windows-1252 se lit (tâche 3).

---

### Tâche 1 : le module « crm », ses tables et la migration 0038

**Fichiers :**
- Modifier : `apps/api/app/modules.py`, `apps/api/app/core/deps.py`, `apps/api/app/routers/pricing.py`,
  `apps/api/app/main.py`
- Créer : `apps/api/app/db/models/crm.py` (et l'exporter dans `app/db/models/__init__.py`)
- Modifier : `apps/api/app/db/models/quote.py`, `bid.py`, `pricing.py`
- Créer : `apps/api/alembic/versions/0038_crm.py`
- Tests : `apps/api/tests/domain/test_modules.py`, `apps/api/tests/api/test_crm_module.py`,
  `apps/api/tests/api/crm_helpers.py` (aide pour les tests suivants)

**Interfaces :**
- Produit : `Module(key="crm", name="CRM", …, nav=("Tableau de bord", "Clients", "Devis", "Contrats"))` ;
  `require_any_module(*keys: str) -> Callable[[AuthContext], None]` ; modèles `CrmClient`, `CrmContact`,
  `CrmSite`, `CrmNote`, `CrmContract` ; nouvelles colonnes listées ci-dessous ; aide de test
  `crm_company(make_client, outbox, db, n=1, modules=("veille", "reponse", "crm")) -> TestClient` (inscription,
  connexion, puis `set_modules(db, f"user{n}@example.fr", list(modules))`).

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
# tests/domain/test_modules.py
def test_the_crm_is_a_module_without_paid_action() -> None:
    crm = BY_KEY["crm"]
    assert (crm.name, crm.actions) == ("CRM", ())
    assert DEFAULT_MODULES == ("veille", "reponse")  # never given by default

# tests/api/test_crm_module.py
def test_a_new_company_has_no_crm(make_client, outbox) -> None:
    c = signed_in_client(make_client, outbox)
    assert c.get("/auth/me").json()["modules"] == ["veille", "reponse"]

def test_rates_and_price_list_open_to_a_crm_only_company(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db, modules=("crm",))
    assert c.get("/profile/rates").status_code == 200
    assert c.get("/profile/services").status_code == 200
    set_modules(db, "user1@example.fr", ["veille"])
    res = c.get("/profile/rates")
    assert res.status_code == 403 and res.json()["code"] == "module_disabled"

def test_labour_cost_and_service_cost_are_kept(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    c.put("/profile/rates", json={"hourly_rate_cents": 3000, "labour_cost_cents": 2200})
    assert c.get("/profile/rates").json()["labour_cost_cents"] == 2200
    c.put("/profile/services", json={"services": [
        {"name": "Vitrerie", "unit": "m²", "price_cents": 250, "cost_cents": 140}]})
    assert c.get("/profile/services").json()[0]["cost_cents"] == 140
```

Le test des migrations existant (`tests/db/test_migrations.py`) couvre la montée et la descente de `0038`.

- [ ] **Étape 2 : lancer les tests, ils échouent**

Commande : `uv run pytest tests/domain/test_modules.py tests/api/test_crm_module.py -q`
Attendu : échec sur `KeyError: 'crm'` et sur `labour_cost_cents`.

- [ ] **Étape 3 : écrire le module, les modèles et la migration**

- `modules.py` :
  - ajouter l'entrée `crm` après `reponse`, avec la description « Clients, devis et contrats d'entretien :
    la gestion commerciale de tous les jours. » ;
  - `DEFAULT_MODULES` devient la valeur écrite `("veille", "reponse")`.
- `deps.require_any_module(*keys)` laisse passer si l'entreprise a l'un des modules, sinon
  `module_disabled_error()`.
- `GET/PUT /profile/rates` et `GET/PUT /profile/services` passent dans un `profile_prices_router` (même
  fichier) gardé par `require_any_module("reponse", "crm")`. Les autres routes de `pricing.py` restent sous
  `reponse`.
- `RatesIn` reçoit `labour_cost_cents: int | None = Field(None, gt=0, le=100_000)`. `ServiceIn` reçoit
  `cost_cents: int | None = Field(None, ge=0, le=100_000_000)`.
- Tables (toutes `IdMixin, TimestampMixin, OrgScoped`) :
  - `crm_clients` :
    - `kind` text, contrainte `kind in ('company','public','individual')` ;
    - `name` text not null ;
    - `siret` char(14), nullable ; unique (`org_id`, `siret`) quand il n'est pas nul (index partiel) ;
    - `address_line`, `postal_code`, `city`, `phone`, `email`, `notes`, tous nullable ;
    - `archived_at` timestamptz ;
    - `created_by` → `users`, `SET NULL`.
  - `crm_contacts` : `client_id` → `crm_clients` `CASCADE` (index), `name` not null, `role`, `email`,
    `phone`.
  - `crm_sites` : `client_id` `CASCADE` (index), `name` not null, `address_line`, `postal_code`, `city`.
  - `crm_notes` : `client_id` `CASCADE` (index), `body` not null, `author_id` → `users` `SET NULL`.
  - `crm_contracts` :
    - `client_id` `RESTRICT` (index) ; `site_id` → `crm_sites` `SET NULL` ;
    - `year`, `seq` int not null, unique (`org_id`, `year`, `seq`) ; `custom_number` ;
    - `title` not null ;
    - `frequency_count` int, `frequency_period` text (`week`/`month`/`year`, contrainte), `frequency_note` ;
    - `annual_price_cents` bigint not null défaut 0, contrainte `≥ 0` ;
    - `billing` text not null défaut `monthly`, contrainte `monthly`/`quarterly`/`yearly` ;
    - `starts_on` date not null ; `ends_on` date, contrainte `ends_on is null or ends_on >= starts_on` ;
    - `tacit_renewal` bool not null défaut `false` ;
    - `notice_days` int not null défaut 90, contrainte 0–365 ;
    - `status` text not null défaut `active`, contrainte `active`/`paused`/`stopped` ;
    - `quote_id` → `quotes` `SET NULL` ; `bid_id` → `bids` `SET NULL` ;
    - `notes` ; `created_by`.
  - Propriétés de `CrmContract` : `proposed_number` (`C-{year}-{seq:04d}`) et `number`, comme `Quote`.
- `quotes` :
  - `bid_id` devient nullable ;
  - `client_id` → `crm_clients` `SET NULL` (index) ; `site_id` → `crm_sites` `SET NULL` ; `title` text ;
  - `stage` text not null défaut `draft`, contrainte `draft`/`sent`/`accepted`/`lost` ;
  - `sent_at`, `decided_at` timestamptz ;
  - `lost_reason` text, contrainte `price`/`delay`/`competitor`/`no_follow_up`/`other` ;
  - `issued_on` date (date du document) ; `total_ht_cents` bigint.
- `bids.client_id` → `crm_clients` `SET NULL`.
- `pricing_rates.labour_cost_cents` int, contrainte `> 0` ; `price_services.cost_cents` int, contrainte `≥ 0`.
- Migration `0038_crm.py` : remplit `quotes.issued_on` avec la date de Paris de `updated_at` pour les devis
  `ready`. `downgrade` supprime le tout, dans l'ordre inverse.

- [ ] **Étape 4 : relancer les tests, ils passent**

Commande : `uv run pytest tests/domain/test_modules.py tests/api/test_crm_module.py tests/db/test_migrations.py tests/api/test_pricing.py tests/api/test_modules.py -q`
Attendu : tout passe.

- [ ] **Étape 5 : commit**

`git commit -m "crm : module, tables et migration 0038"` (fichiers listés ci-dessus seulement).

---

### Tâche 2 : les règles du CRM (fonctions pures)

**Fichiers :**
- Créer : `apps/api/app/domain/crm.py`
- Test : `apps/api/tests/domain/test_crm.py`

**Interfaces :**
- Produit :
  - `FOLLOW_UP_DAYS = 7`, `EXPIRING_DAYS = 7`, `RENEWAL_WINDOW_DAYS = 90`, `NOTICE_ALERT_DAYS = 30` ;
  - `normalize_name(name: str) -> str` ;
  - `line_cost_cents(line: Mapping[str, Any], labour_cost_cents: int | None) -> int | None` ;
  - `quote_margin_bp(lines: Sequence[Mapping[str, Any]], labour_cost_cents: int | None) -> int | None`
    (marge en points de base : 2667 = 26,67 %) ;
  - `valid_until(issued_on: date | None, validity_days: int) -> date | None` ;
  - `quote_flags(stage: str, sent_at: datetime | None, until: date | None, today: date) -> list[str]`, qui
    renvoie des valeurs parmi `follow_up`, `expiring`, `expired` ;
  - `term_end(ends_on: date | None, tacit_renewal: bool, today: date) -> date | None` ;
  - `notice_deadline(end: date | None, notice_days: int) -> date | None` ;
  - `contract_flags(status: str, end: date | None, deadline: date | None, today: date) -> list[str]`, qui
    renvoie des valeurs parmi `notice_soon`, `renewal_soon` ;
  - `success_rate_bp(accepted: int, lost: int) -> int | None`.

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
def test_names_compare_without_case_accents_or_punctuation() -> None:
    assert normalize_name("  Mairie de Saint-Étienne ") == "mairie de saint etienne"

def test_an_hour_line_costs_the_labour_cost() -> None:
    hours = {"unit": "heure", "quantity": "10", "price_cents": 3000}
    assert line_cost_cents(hours, 2200) == 2200
    assert line_cost_cents({**hours, "cost_cents": 1800}, 2200) == 1800  # its own cost first
    assert line_cost_cents({"unit": "forfait", "price_cents": 900}, 2200) is None

def test_the_margin_needs_every_cost() -> None:
    hours = {"unit": "heure", "quantity": "10", "price_cents": 3000}
    assert quote_margin_bp([hours], 2200) == 2667  # (30000 - 22000) / 30000
    lump = {"unit": "forfait", "quantity": "1", "price_cents": 5000}
    assert quote_margin_bp([hours, lump], 2200) is None
    option = {**lump, "option": True}
    assert quote_margin_bp([hours, option], 2200) == 2667  # options stay out
    assert quote_margin_bp([], 2200) is None

def test_quote_flags() -> None:
    today = date(2026, 12, 16)
    sent = datetime(2026, 12, 8, 9, tzinfo=UTC)  # 8 days ago
    assert quote_flags("sent", sent, date(2027, 1, 30), today) == ["follow_up"]
    assert quote_flags("sent", sent, date(2026, 12, 20), today) == ["follow_up", "expiring"]
    assert quote_flags("sent", sent, date(2026, 12, 15), today) == ["expired"]
    assert quote_flags("accepted", sent, date(2026, 12, 15), today) == []
    assert valid_until(date(2026, 12, 1), 30) == date(2026, 12, 31)

def test_a_tacit_renewal_rolls_the_term_forward() -> None:
    today = date(2026, 12, 16)
    assert term_end(date(2025, 1, 1), True, today) == date(2027, 1, 1)
    assert term_end(date(2025, 1, 1), False, today) == date(2025, 1, 1)
    assert term_end(date(2024, 2, 29), True, date(2025, 3, 10)) == date(2026, 2, 28)
    assert term_end(None, True, today) is None
    assert notice_deadline(date(2027, 1, 1), 90) == date(2026, 10, 3)

def test_contract_flags() -> None:
    today = date(2026, 12, 16)
    assert contract_flags("active", date(2027, 2, 1), date(2026, 12, 26), today) == [
        "notice_soon", "renewal_soon"]
    assert contract_flags("active", date(2027, 6, 1), date(2027, 3, 3), today) == []
    assert contract_flags("stopped", date(2027, 2, 1), date(2026, 12, 26), today) == []

def test_success_rate() -> None:
    assert success_rate_bp(2, 1) == 6667
    assert success_rate_bp(0, 0) is None
```

- [ ] **Étape 2 : lancer les tests, ils échouent**

Commande : `uv run pytest tests/domain/test_crm.py -q`
Attendu : échec à l'import de `app.domain.crm`.

- [ ] **Étape 3 : écrire `app/domain/crm.py`**

Règles que la signature ne dit pas :
- **Total et coût** : Σ `price_cents × quantity` (en `Decimal`, arrondi au centime supérieur à partir de 0,5,
  comme `domain.quote.with_added`), sans les lignes `option`.
- **Marge** : `round((total − coût) × 10000 / total)`, et `None` si une ligne n'a pas de coût, s'il n'y a pas
  de ligne ou si le total est nul.
- **`expiring`** : `today ≤ until ≤ today + 7`. **`expired`** : `until < today`, et il remplace alors
  `follow_up`. **`follow_up`** : `sent_at.date() ≤ today − 7`.
- **`renewal_soon`** : un terme dans les 90 jours. **`notice_soon`** : `today ≤ deadline ≤ today + 30`.
  Les deux ne valent que pour un contrat `active`.
- **Reconduction tacite** : ajouter un an jusqu'à ce que le terme soit au moins égal à aujourd'hui. Un
  29 février devient le 28.

- [ ] **Étape 4 : relancer les tests, ils passent**

Commande : `uv run pytest tests/domain/test_crm.py -q` — attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : règles de marge, relances et échéances"`

---

### Tâche 3 : les clients (API), la recherche d'entreprise, l'import et le lien avec les dossiers

**Fichiers :**
- Créer : `apps/api/app/schemas/crm.py`, `apps/api/app/services/crm_clients.py`,
  `apps/api/app/routers/crm_clients.py` (inclus dans `main.py`)
- Modifier : `apps/api/app/integrations/recherche_entreprises.py`
- Tests : `apps/api/tests/api/test_crm_clients.py`, `apps/api/tests/integrations/test_recherche_entreprises.py`

**Interfaces :**
- Consomme : `normalize_name` (tâche 2) ; `sheet_import.Sheet`, `parse_workbook`, `build_template`,
  `ImportReportOut` (déjà là, comme l'import des moyens).
- Produit :
  - routes :
    - `GET /crm/clients?kind=&with_contract=&q=` → `list[ClientItemOut]` ;
    - `POST /crm/clients` → 201 `ClientOut` ; `GET`, `PUT`, `DELETE /crm/clients/{id}` (DELETE archive) ;
    - `POST /crm/clients/{id}/contacts`, `PUT`/`DELETE /crm/contacts/{id}` ;
    - `POST /crm/clients/{id}/sites`, `PUT`/`DELETE /crm/sites/{id}` ;
    - `POST /crm/clients/{id}/notes`, `DELETE /crm/notes/{id}` ;
    - `GET /crm/clients/template.xlsx`, `POST /crm/clients/import?dry_run=` ;
    - `GET /crm/companies/search?q=` → `CompanySearchOut{available: bool, results: list[CompanyInfoOut]}`.
  - Service : `ensure_bid_client(db: Session, bid: Bid) -> CrmClient`.
  - Schémas :
    - `ClientIn(kind, name, siret, address_line, postal_code, city, phone, email, notes)` ;
    - `ClientItemOut(id, kind, name, city, phone, open_quotes, active_contracts, signed_ht_cents)` ;
    - `ClientOut` = les champs de `ClientIn`, plus `id`, `archived_at`, `contacts`, `sites` et
      `history: list[HistoryItemOut(kind: Literal["quote","contract","bid","note"], id, at, title, detail)]`.
  - Annuaire : `CompanyDirectory.search_companies(q: str, limit: int = 5) -> list[CompanyInfo]`.

- [ ] **Étape 1 : écrire les tests qui échouent** (dans `test_crm_clients.py` sauf mention)

```python
def test_crm_routes_need_the_module(make_client, outbox) -> None:
    c = signed_in_client(make_client, outbox)
    res = c.get("/crm/clients")
    assert res.status_code == 403 and res.json()["code"] == "module_disabled"

def test_create_find_and_list_a_client(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    res = c.post("/crm/clients", json={"kind": "company", "name": "Résidence Les Tilleuls",
        "siret": valid_siret("5521234500001"), "city": "Lyon", "phone": "04 72 00 00 00"})
    assert res.status_code == 201
    item = c.get("/crm/clients", params={"kind": "company", "q": "tilleul"}).json()[0]
    assert (item["name"], item["open_quotes"], item["active_contracts"], item["signed_ht_cents"]) == (
        "Résidence Les Tilleuls", 0, 0, 0)
    assert c.get("/crm/clients", params={"kind": "individual"}).json() == []

def test_the_same_siret_is_refused(make_client, outbox) -> None:  # code "duplicate", message names it
def test_a_bad_siret_is_refused(make_client, outbox) -> None:     # 422
def test_contacts_sites_and_notes(make_client, outbox) -> None:
    # 2 contacts, 1 site, 2 notes; GET shows them; history lists the notes newest first;
    # deleting a contact removes it
def test_an_archived_client_leaves_the_list(make_client, outbox) -> None:
    # DELETE → 204; list empty; GET → 200 with archived_at set
def test_another_company_sees_no_client(make_client, outbox) -> None:
    # company 2: GET /crm/clients/{id} → 404; PUT → 404; list → []
def test_search_by_name(make_client, outbox) -> None:
    # fake directory (dependency override) answers 2 companies for "nettoyage"
    # → results of 2; q="ne" → 422; unavailable → {"available": False, "results": []}
def test_import_clients(make_client, outbox) -> None:
    # xlsx: row 1 new, row 2 same SIRET as an existing client, row 3 same name and city as row 1
    # dry_run → created 0 and the client count unchanged; then the import itself:
    # created 1, len(skipped) == 2, each with its reason
def test_import_a_semicolon_csv_in_windows_1252(make_client, outbox) -> None:
    # "Nom;Ville\nBoulangerie Hélène;Saint-Étienne\n".encode("cp1252") → created 1, the name keeps its é
def test_a_dossier_buyer_becomes_a_client_once(make_client, outbox, db) -> None:
    # bid kind "tender", buyer_name "Mairie de Saint-Étienne", contact_name/email set
    # ensure_bid_client → kind "public", 1 contact; bid.client_id set
    # a second bid, buyer " mairie de saint etienne" → the same client; a consultation → kind "company"

# tests/integrations/test_recherche_entreprises.py
def test_search_companies_reads_each_head_office() -> None:
    # payload of 2 results (one without a siege) → 1 CompanyInfo with the siege's SIRET and address
```

- [ ] **Étape 2 : lancer les tests, ils échouent**

Commande : `uv run pytest tests/api/test_crm_clients.py tests/integrations/test_recherche_entreprises.py -q`
Attendu : 404 sur `/crm/clients`, `search_companies` absent.

- [ ] **Étape 3 : écrire le service, les routes et la recherche**

**Champs du client**
- `ClientIn` :
  - `name` de 1 à 200 caractères ;
  - `siret` facultatif, espaces retirés et vérifié par `schemas.auth.siret_ok`, sinon 422 ;
  - `email` de 254 caractères au plus et contenant « @ » ;
  - `notes` de 4 000 caractères au plus.
- Doublon : `409 duplicate`, avec le message « Ce client existe déjà : {nom}. ».

**Liste des clients**
- Sans les clients archivés.
- Triée par nom selon `normalize_name`.
- `q` cherche dans le nom, la ville, le SIRET et le nom des contacts.
- `with_contract=true` ne garde que les clients qui ont au moins un contrat `active`.
- `open_quotes` compte les devis au stage `draft` ou `sent`.
- `signed_ht_cents` = Σ `total_ht_cents` des devis acceptés + Σ `annual_price_cents` des contrats actifs.

**Historique d'un client**
- Il réunit ses devis, ses contrats, les dossiers dont `client_id` est le sien et ses notes.
- Il est trié par date, du plus récent au plus ancien.

**`ensure_bid_client`**
- Le dossier a déjà un client : on le renvoie.
- Sinon, on cherche un client non archivé dont le `normalize_name` est égal à celui de `bid.buyer_name`
  (repli sur `bid.title`).
- Sinon, on crée le client :
  - type `public` pour un appel d'offres, `company` pour une consultation ;
  - `client_address` va dans `address_line` ;
  - un contact est créé si `contact_name` ou `contact_email` est rempli.
- Dans tous les cas, `bid.client_id` est rempli. L'appelant valide la transaction.
- Les dossiers n'ont pas de SIRET d'acheteur : le rapprochement se fait sur le nom seulement.

**Import**
- `Sheet` « Clients » avec les colonnes `name` « Nom » (obligatoire), `kind` « Type », `siret` « SIRET »,
  `contact` « Contact », `email` « E-mail », `phone` « Téléphone », `address_line` « Adresse »,
  `postal_code` « Code postal », `city` « Ville ».
- Alias : `raison sociale`→name, `societe`→name, `client`→name, `tel`→phone, `mail`→email, `cp`→postal_code,
  `commune`→city.
- Le « Type » se lit ainsi : « Particulier » → `individual`, « Public » ou « Acheteur public » → `public`, et
  tout le reste → `company`.
- Un fichier `.csv` est d'abord transformé en classeur (fonction `csv_to_workbook(data: bytes) -> bytes`) :
  - séparateur `;` ou `,`, deviné avec `csv.Sniffer` ;
  - lecture en `utf-8-sig`, puis repli sur `cp1252`.
- Une ligne est un doublon quand elle a le même SIRET qu'un client existant ou qu'une ligne précédente, ou le
  même `normalize_name` et la même ville. Elle va dans `skipped`.

**Recherche par nom**
- `GET /crm/companies/search` demande au moins 3 caractères.
- Elle passe par `RechercheEntreprisesClient._get({"q": q, "page": 1, "per_page": limit})` et lit le `siege`
  de chaque résultat avec `parse_company`.

- [ ] **Étape 4 : relancer les tests, ils passent**

Commande : `uv run pytest tests/api/test_crm_clients.py tests/integrations -q` — attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : clients, contacts, adresses, notes, import et recherche"`

---

### Tâche 4 : les devis dans le CRM (un seul registre avec les consultations)

**Fichiers :**
- Modifier : `apps/api/app/services/quotes.py`, `apps/api/app/schemas/quotes.py`,
  `apps/api/app/services/pricing.py` (coût des prestations)
- Créer : `apps/api/app/services/crm_quotes.py`, `apps/api/app/routers/crm_quotes.py`
- Tests : `apps/api/tests/api/test_crm_quotes.py` ; les tests existants `tests/api/test_quotes.py` et
  `test_consultations.py` restent verts

**Interfaces :**
- Consomme : `ensure_bid_client` (tâche 3), `quote_margin_bp`, `valid_until`, `quote_flags`,
  `success_rate_bp` (tâche 2), `queue.enqueue_draft_quote` / `queue.drain_quotes(converter)` (déjà là).
- Produit :
  - routes :
    - `GET /crm/quotes?stage=&client_id=` → `CrmQuotesOut{stats, items}` ;
    - `POST /crm/quotes` → 201 `CrmQuoteOut` ; `GET`/`PUT /crm/quotes/{id}` ;
    - `PUT /crm/quotes/{id}/stage` ; `POST /crm/quotes/{id}/download` → `DownloadUrlOut` ;
  - `quotes.download_file(db, quote: Quote, fmt: str, storage) -> DownloadUrlOut` ;
  - `crm_quotes.quote_total(db, quote: Quote) -> int | None` ;
  - `CrmQuoteIn(client_id, site_id, title, lines: list[AddedLineIn] (1 à 50), validity_days=30, vat_bp=2000,
    number, global_price=False)` ; `StageIn(stage, lost_reason)` ;
  - `CrmQuoteOut` = tous les champs de `QuoteOut`, plus `client_id`, `client_name`, `site_id`, `title`,
    `stage`, `sent_at`, `decided_at`, `lost_reason`, `issued_on`, `valid_until`, `flags`, `margin_bp`,
    `costs_missing`, `bid_id`, `contract_id` ;
  - `CrmQuotesOut.stats = {pending_count, pending_ht_cents, accepted_year_ht_cents, success_rate_bp,
    average_margin_bp}`.

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
def test_a_lump_sum_quote_from_the_crm(make_client, outbox, db, queue, converter, storage) -> None:
    c = crm_company(make_client, outbox, db)
    c.put("/profile/rates", json={"hourly_rate_cents": 3000, "labour_cost_cents": 2200})
    client = new_client(c, "Résidence Les Tilleuls")
    res = c.post("/crm/quotes", json={"client_id": client, "title": "Nettoyage des parties communes",
        "lines": [{"label": "Entretien hebdomadaire", "unit": "heure", "quantity": "10",
                   "price_cents": 3000}]})
    year = paris_today().year
    assert res.status_code == 201 and res.json()["number"] == f"D-{year}-0001"
    queue.drain_quotes(converter)
    q = c.get(f"/crm/quotes/{res.json()['id']}").json()
    assert (q["status"], q["stage"], q["total_ht_cents"], q["margin_bp"]) == ("ready", "draft", 30000, 2667)
    assert q["issued_on"] == paris_today().isoformat()
    assert "Résidence Les Tilleuls" in docx_text(downloaded_crm(c, storage, q["id"], "docx"))

def test_crm_and_consultation_quotes_share_one_numbering(...) -> None:
    # a lump-sum consultation quote (dossier) gets D-YYYY-0001, then a CRM quote gets D-YYYY-0002;
    # with the company's own "EG-2026-118" on the last one, the next CRM quote proposes "EG-2026-119"

def test_a_number_taken_by_a_crm_quote_names_its_title(...) -> None:
    # PUT /bids/{id}/quote {"number": <the CRM quote's number>} → 409 number_taken,
    # message contains « Nettoyage des parties communes »

def test_the_margin_waits_for_every_cost(...) -> None:
    # + a forfait line without cost → margin_bp None, costs_missing True;
    # the same line with cost_cents → a margin again

def test_the_stages_of_a_quote(...) -> None:
    # sent before the worker → 409 not_ready; after: sent → sent_at set;
    # lost without lost_reason → 422; lost "price" → decided_at set; back to draft → all three cleared

def test_follow_up_and_expired_flags(..., db) -> None:
    # sent_at moved 8 days back → flags ["follow_up"];
    # issued_on 40 days back with a validity of 30 → ["expired"]

def test_the_figures_of_the_list(...) -> None:
    # 2 accepted (10000 + 20000), 1 lost, 1 sent (5000)
    # → pending (1, 5000), accepted_year 30000, success_rate_bp 6667

def test_a_consultation_quote_is_listed_with_its_client(...) -> None:
    # company with reponse + crm; consultation buyer « Résidence Les Tilleuls »; quote prepared
    # → in GET /crm/quotes with client_name « Résidence Les Tilleuls »; the client exists, kind company;
    # an existing client « residence les tilleuls » is reused, never doubled

def test_an_old_consultation_quote_shows_its_amount(..., db) -> None:
    # total_ht_cents set back to None in the database → the list still gives the amount

def test_a_dossier_quote_is_changed_in_its_dossier(...) -> None:
    # PUT /crm/quotes/{id} → 409 in_dossier; PUT .../stage stays allowed

def test_quotes_stay_in_their_company(...) -> None:
    # company 2: GET → 404, list → []; client_id of company 1 in POST → 404

def test_an_archived_client_gets_no_new_quote(...) -> None:   # 409 client_archived
def test_a_site_of_another_client_is_refused(...) -> None:     # 422
def test_a_quote_needs_one_line(...) -> None:                  # lines [] → 422
```

Les aides `new_client(c, name) -> str`, `downloaded_crm(c, storage, quote_id, fmt) -> bytes` et `paris_today() -> date`
vont dans `tests/api/crm_helpers.py` ; `docx_text` et la fixture `converter` viennent de `tests/api/test_quotes.py`.

- [ ] **Étape 2 : lancer les tests, ils échouent**

Commande : `uv run pytest tests/api/test_crm_quotes.py -q`
Attendu : 404 sur `/crm/quotes`.

- [ ] **Étape 3 : rendre les devis indépendants du dossier, puis écrire le service du CRM**

**Dans `services/quotes.py`**
- **`_doc_data(db, quote, bid: Bid | None, …)`** : sans dossier, le document prend :
  - `client` = le nom du client du CRM ;
  - `contact` = « nom — e-mail » du premier contact (par date de création) ;
  - `subject` = `quote.title` ; `reference` = `None`.
- **`run_draft_quote`** :
  - sans dossier, `table = with_added(None, quote.added_lines)` (sinon l'erreur `NO_PRICES`) et
    `found = None` ;
  - avec ou sans dossier, en cas de succès, `quote.issued_on` prend la date de Paris et
    `quote.total_ht_cents` prend `table.total_ht_cents`.
- **`_set_number`** : le titre cité dans le message est `other.title`, sinon celui du dossier de `other`.
- **`download`** appelle la nouvelle `download_file`.
- **`start_quote`** : si l'entreprise a le module `crm`, `ensure_bid_client(db, bid)` est appelé et
  `quote.client_id = bid.client_id`.

**Lignes**
- `AddedLineIn.cost_cents: int | None = Field(None, ge=0, le=10**11)`, enregistré par `stored()` seulement
  s'il est donné ; `AddedLineOut.cost_cents: int | None = None`.
- Les lignes en heures prennent le coût horaire chargé à la lecture (tâche 2), jamais à l'écriture.

**`crm_quotes`**
- **Création** :
  - `credits.lock_org` ;
  - client présent (sinon 404) et non archivé (sinon `409 client_archived`, message « Ce client est
    archivé. ») ;
  - adresse du même client, sinon 422 ;
  - `year`, `seq`, `number` par `_next_seq` et `_following_number` ;
  - une `Job(kind="draft_quote")` puis `_enqueue(..., summarize=False)` : c'est gratuit.
- **Modification** :
  - seulement pour un devis sans dossier, sinon `409 in_dossier`, message « Ce devis se modifie dans son
    dossier. » ;
  - le document est refait comme dans `quotes.update_quote`.
- **Étapes** (une ligne d'`AuditLog` à chaque fois) :
  - `sent` demande `status == "ready"` (sinon `409 not_ready`) et remplit `sent_at` ;
  - `accepted` et `lost` remplissent `decided_at` ; `lost` demande `lost_reason` ;
  - `draft` vide `sent_at`, `decided_at` et `lost_reason`.
- **Liste** :
  - triée par `created_at` décroissant ;
  - `client_name` = nom du client, sinon `bid.buyer_name` ; `title` = `quote.title`, sinon `bid.title` ;
  - `margin_bp` vient de `quote_margin_bp(added_lines, labour_cost)` pour un devis sans fichier de prix, et
    vaut `None` sinon ;
  - `quote_total` = `total_ht_cents` enregistré, sinon `quotes._table(...)` calculé au vol, sans rien
    écrire.
- **Chiffres** sur 12 mois glissants selon `decided_at`, sauf « acceptés cette année », compté sur l'année
  de Paris.
- **`contract_id`** : le contrat dont `quote_id` est ce devis.

**Prix des prestations** : `price_services.cost_cents` est lu et écrit par `pricing.put_services`.

- [ ] **Étape 4 : relancer les tests, ils passent**

Commande : `uv run pytest tests/api/test_crm_quotes.py tests/api/test_quotes.py tests/api/test_consultations.py tests/api/test_consultation_read.py -q`
Attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : devis sans dossier, étapes commerciales, marge"`

---

### Tâche 5 : les contrats et le lien avec les appels d'offres

**Fichiers :**
- Créer : `apps/api/app/services/crm_contracts.py`, `apps/api/app/routers/crm_contracts.py`
- Modifier : `apps/api/app/services/bids.py` (passage à « Gagné »)
- Test : `apps/api/tests/api/test_crm_contracts.py`

**Interfaces :**
- Consomme : `term_end`, `notice_deadline`, `contract_flags` (tâche 2), `ensure_bid_client` (tâche 3).
- Produit :
  - routes :
    - `GET /crm/contracts?status=&client_id=` → `ContractsOut{stats{active_count, active_yearly_cents,
      renewal_soon_count}, items}` ;
    - `POST /crm/contracts` → 201 ; `GET`/`PUT /crm/contracts/{id}` ;
    - `POST /crm/bids/{bid_id}/contract` → 201 la première fois, 200 avec le même contrat ensuite ;
    - `POST /crm/quotes/{quote_id}/contract` → 201 la première fois, 200 ensuite ;
  - `ContractIn(client_id, site_id, title, frequency_count, frequency_period, frequency_note,
    annual_price_cents, billing, starts_on, ends_on, tacit_renewal=True, notice_days=90, status="active",
    number, notes)` ;
  - `ContractOut` = ces champs, plus `id`, `number`, `proposed_number`, `client_name`, `site_name`,
    `term_end`, `notice_deadline`, `flags`, `quote_id`, `bid_id`.

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
def test_a_contract_is_numbered_and_counted(...) -> None:
    # POST → number f"C-{year}-0001"; a 2nd → 0002; stats active_count 2, active_yearly_cents = sum
    # a "paused" one leaves both figures

def test_a_contract_number_is_never_given_twice(...) -> None:
    # PUT number "C-2026-0002" on the first → 409 number_taken, message names the other contract

def test_the_notice_deadline_is_flagged(...) -> None:
    # ends_on today+40, notice_days 30 → notice_deadline today+10, flags ["notice_soon", "renewal_soon"]

def test_a_tacit_renewal_moves_the_term(...) -> None:
    # starts 2024-01-01, ends 2025-01-01, tacit → term_end = the next 1 January from today

def test_a_contract_from_a_won_bid(..., db) -> None:
    # bid tender buyer « Mairie de Saint-Étienne », site_address « 2 rue Ferdinand, 42000 Saint-Étienne »,
    # submitted_amount_cents 1250000, status won
    # → 201, client kind public, site « Lieu d'exécution » created, annual_price_cents 1250000,
    #   bid_id set, tacit_renewal False
    # → the second call: 200, same id; a bid not won → 409 not_won

def test_a_contract_from_an_accepted_quote(...) -> None:
    # quote accepted → 201 with client, site, title and annual_price_cents = total HT;
    # a draft quote → 409 not_accepted

def test_winning_links_the_buyer_when_the_crm_is_on(..., db) -> None:
    # PATCH /bids/{id} {"status": "won"} → bid.client_id set; the same without crm → stays None

def test_contracts_stay_in_their_company(...) -> None:
def test_dates_and_sites_are_checked(...) -> None:  # ends_on < starts_on → 422; site of another client → 422
```

- [ ] **Étape 2 : lancer les tests, ils échouent**

Commande : `uv run pytest tests/api/test_crm_contracts.py -q` — attendu : 404 sur `/crm/contracts`.

- [ ] **Étape 3 : écrire le service et les routes**

**Numéro** : il fonctionne comme celui des devis (`custom_number`, unique sans tenir compte de la casse,
parmi les numéros proposés et les numéros saisis). Le message de refus est « Le numéro {n} est déjà celui du
contrat « {titre} ». ».

**Depuis un dossier**
- Le module `reponse` est requis (sinon `module_disabled`) et le dossier doit être `won` (sinon
  `409 not_won`, message « Le marché n'est pas encore gagné. »).
- S'il existe déjà un contrat avec ce `bid_id`, on le renvoie.
- Sinon le contrat est créé ainsi :
  - le client vient de `ensure_bid_client` ;
  - une adresse « Lieu d'exécution » est créée à partir de `site_address`, ou reprise si le client a déjà une
    adresse au même texte (comparé avec `normalize_name`) ;
  - `starts_on` = aujourd'hui (Paris) ; `billing` = `monthly` ; `tacit_renewal` = `False` ;
  - `annual_price_cents` = `submitted_amount_cents or 0` ;
  - `notes` = « Marché {reference} » quand la référence existe.

**Depuis un devis**
- Le devis doit être `accepted` (sinon `409 not_accepted`, message « Le devis n'est pas accepté. ») et avoir
  un client.
- Le contrat reprend :
  - `title` = `quote.title`, sinon le titre du dossier ;
  - `site_id` ;
  - `annual_price_cents` = le total HT du devis (l'utilisateur corrige si le devis était mensuel).

**Passage à « Gagné »** : dans `services/bids.py`, quand le statut devient `won` et que l'entreprise a le
module `crm`, appeler `ensure_bid_client`.

- [ ] **Étape 4 : relancer les tests, ils passent**

Commande : `uv run pytest tests/api/test_crm_contracts.py tests/api/test_bids.py -q` — attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : contrats d'entretien, marché gagné et devis accepté en contrat"`

---

### Tâche 6 : le tableau de bord du CRM (API)

**Fichiers :**
- Créer : `apps/api/app/services/crm_dashboard.py`, route `GET /crm/dashboard` dans
  `apps/api/app/routers/crm_clients.py`
- Test : `apps/api/tests/api/test_crm_dashboard.py`

**Interfaces :**
- Consomme : les listes et chiffres des tâches 4 et 5.
- Produit : `CrmDashboardOut` :
  - `cards{pending_count, pending_ht_cents, accepted_month_ht_cents, active_contracts, active_yearly_cents,
    success_rate_bp}` ;
  - `todo: list[TodoOut(kind, id, title, detail, href)]`, avec
    `kind ∈ {"quote_follow_up","quote_expiring","contract_notice","won_without_contract"}` ;
  - `empty: bool`.

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
def test_an_empty_crm(...) -> None:
    d = c.get("/crm/dashboard").json()
    assert d["empty"] is True and d["todo"] == []

def test_what_needs_doing(..., db) -> None:
    # a quote sent 8 days ago → quote_follow_up, href f"/crm/devis/{id}"
    # a quote expiring in 5 days → quote_expiring
    # a contract whose notice deadline is in 10 days → contract_notice, href f"/crm/contrats/{id}"
    # a won bid without a contract → won_without_contract, href f"/dossiers/{id}"
    # after POST /crm/bids/{id}/contract → that line is gone

def test_no_won_dossier_without_the_reponse_module(..., db) -> None:
    # set_modules(["crm"]) → no won_without_contract line
```

- [ ] **Étape 2 : lancer les tests, ils échouent** — `uv run pytest tests/api/test_crm_dashboard.py -q` → 404.
- [ ] **Étape 3 : écrire `crm_dashboard.build(db, org, now) -> CrmDashboardOut`**

Ordre des lignes « À traiter » : préavis, puis relances, puis devis qui expirent, puis marchés gagnés ;
dans chaque groupe, la date la plus proche d'abord.

`detail` en français :
- « Envoyé le 08/12, sans réponse » ;
- « Valable jusqu'au 21/12 » ;
- « Résiliation possible jusqu'au 26/12 » ;
- « Marché gagné, aucun contrat dans le CRM ».

- [ ] **Étape 4 : relancer les tests, ils passent** — attendu : tout passe.
- [ ] **Étape 5 : commit** — `git commit -m "crm : tableau de bord et liste à traiter"`

---

### Tâche 7 : le choix de l'espace dans le menu (écran)

**Fichiers :**
- Modifier : `apps/web/lib/modules.ts` (et `modules.test.ts`), `apps/web/components/sidebar.tsx`,
  `apps/web/components/app-shell.tsx`, `apps/web/components/icon.tsx`,
  `apps/web/app/(app)/profil/page.tsx`, `apps/web/app/(auth)/connexion/page.tsx`,
  `apps/web/app/(auth)/invitation/page.tsx`, `apps/web/app/(auth)/nouveau-mot-de-passe/page.tsx`
- Créer : `apps/web/app/(app)/accueil/page.tsx`, `apps/web/app/(app)/crm/page.tsx` (vide pour l'instant :
  `<Loading/>`, rempli à la tâche 10)

**Interfaces :**
- Produit (`lib/modules.ts`) :
  - `type ModuleKey = "veille" | "reponse" | "crm"` ; `type WorkspaceKey = "appels-offres" | "crm"` ;
  - `NavItem.workspace: WorkspaceKey | null` ;
  - `workspacesOf(modules: string[]): WorkspaceKey[]` ;
  - `menuGroups(modules): { key: WorkspaceKey; label: string; home: string; items: NavItem[] }[]` ;
  - `commonNav(modules): NavItem[]` ;
  - `workspaceOfPath(pathname: string): WorkspaceKey | null` ;
  - `openWorkspace(pathname, modules, remembered: string | null): WorkspaceKey` ;
  - `activeHref(pathname, items: NavItem[]): string | null` ;
  - `homeFor(modules, remembered: string | null): string` ;
  - `redirectFor(pathname, modules, remembered): string | null` ;
  - `rememberWorkspace(key)` et `rememberedWorkspace(): string | null` (`localStorage` « pilao.espace »,
    dans des try/catch) ;
  - `visibleProfileTabs(modules, ids: readonly string[]): string[]`.
  - `MODULE_KEYS` et `MODULE_NAMES` reçoivent `crm` / « CRM ».

- [ ] **Étape 1 : écrire les tests qui échouent** (`lib/modules.test.ts`)

```ts
const ALL = ["veille", "reponse", "crm"];
it("keeps the usual menu without the CRM", () => {
  expect(labels(["veille", "reponse"])).toEqual(["Tableau de bord", "Annonces", "Dossiers",
    "Coffre-fort", "Base documentaire", "Profil"]);
});
it("gives a CRM-only company the CRM menu", () => {
  expect(labels(["crm"])).toEqual(["Tableau de bord", "Clients", "Devis", "Contrats", "Profil"]);
  expect(labels([])).toEqual(["Tableau de bord", "Profil"]);
});
it("groups the menu by workspace", () => {
  expect(workspacesOf(ALL)).toEqual(["appels-offres", "crm"]);
  expect(workspacesOf(["crm"])).toEqual(["crm"]);
  expect(workspacesOf([])).toEqual(["appels-offres"]);
  expect(menuGroups(ALL).map((g) => [g.label, g.home])).toEqual([
    ["Appels d'offres", "/tableau-de-bord"], ["CRM", "/crm"]]);
  expect(commonNav(ALL).map((n) => n.label)).toEqual(["Profil"]);
});
it("opens the workspace of the page shown", () => {
  expect(openWorkspace("/crm/devis/1", ALL, null)).toBe("crm");
  expect(openWorkspace("/dossiers/2", ALL, "crm")).toBe("appels-offres");
  expect(openWorkspace("/profil", ALL, "crm")).toBe("crm");
  expect(openWorkspace("/profil", ALL, null)).toBe("appels-offres");
  expect(openWorkspace("/profil", ["veille"], "crm")).toBe("appels-offres");
});
it("lights the closest entry", () => {
  const items = menuGroups(ALL)[1].items;
  expect(activeHref("/crm/clients/5", items)).toBe("/crm/clients");
  expect(activeHref("/crm", items)).toBe("/crm");
});
it("sends each company to a page of its own", () => {
  expect(redirectFor("/tableau-de-bord", ["crm"], null)).toBe("/crm");
  expect(redirectFor("/crm/clients", ["veille"], null)).toBe("/tableau-de-bord");
  expect(redirectFor("/profil", ["crm"], null)).toBeNull();
  expect(redirectFor("/accueil", ALL, "crm")).toBe("/crm");
  expect(redirectFor("/accueil", ALL, null)).toBe("/tableau-de-bord");
  expect(redirectFor("/dossiers", ALL, "crm")).toBeNull();
});
it("hides the memoir drawers from a CRM-only company", () => {
  const ids = ["identite", "veille", "chiffre-affaires", "moyens", "certifications", "references",
    "utilisateurs", "formule", "donnees"];
  expect(visibleProfileTabs(["crm"], ids)).toEqual(
    ["identite", "chiffre-affaires", "utilisateurs", "formule", "donnees"]);
  expect(visibleProfileTabs(["veille", "reponse"], ids)).toEqual(ids);
});
```

- [ ] **Étape 2 : lancer les tests, ils échouent** — `cd apps/web && pnpm test lib/modules.test.ts` →
  `workspacesOf` n'existe pas.

- [ ] **Étape 3 : écrire la logique, puis l'écran**

**Règles de `lib/modules.ts`**
- `workspacesOf` : l'espace `appels-offres` est donné quand l'entreprise a `veille` ou `reponse`, ou n'a
  pas `crm` (une entreprise sans module garde le tableau de bord, comme aujourd'hui). L'espace `crm` est donné
  avec `crm`.
- « Tableau de bord » `/tableau-de-bord` a `module: null` et `workspace: "appels-offres"`.
- Les entrées du CRM sont, dans l'ordre :
  - `/crm` « Tableau de bord », icône `dashboard` ;
  - `/crm/clients` « Clients », icône `clients` ;
  - `/crm/devis` « Devis », icône `quotes` ;
  - `/crm/contrats` « Contrats », icône `contracts`.
- `workspaceOfPath` : `/crm` et `/crm/…` donnent `crm` ; `/profil` et `/accueil` donnent `null` ; tout le
  reste donne `appels-offres`.
- `activeHref` : la plus longue `href` égale au chemin, ou préfixe du chemin suivi de « / ».
- `redirectFor` : `/accueil` renvoie vers `homeFor`. Un chemin dont l'espace n'est pas dans
  `workspacesOf(modules)` renvoie aussi vers `homeFor`. Dans tous les autres cas, `null`.
- `visibleProfileTabs` : sans `veille`, l'onglet `veille` disparaît. Sans `veille` ni `reponse`, les onglets
  `moyens`, `certifications` et `references` disparaissent aussi.
  - Ruling : la conception dit « sans reponse » ; on garde ces onglets aux entreprises qui n'ont que la veille,
    pour ne pas changer leur écran d'aujourd'hui.

**Menu (`Sidebar`)**
- Avec deux espaces, on affiche un bouton d'en-tête par espace (icône, nom, chevron, `aria-expanded`). Seul
  le groupe ouvert montre ses entrées. Un clic sur l'en-tête replié appelle `rememberWorkspace`, puis
  `router.push(home)`.
- Avec un seul espace, le menu reste à plat, comme aujourd'hui.
- Les entrées communes viennent après un trait.
- `AppShell` :
  - appelle `router.replace(target)` quand `redirectFor(...)` n'est pas `null` ;
  - retient l'espace de la page affichée.
- `/accueil` affiche `<Loading/>`.
- La connexion, l'invitation et le nouveau mot de passe envoient vers `/accueil` au lieu de
  `/tableau-de-bord`.

**Profil** : les onglets passent par `visibleProfileTabs`. `RatesCard` et `PriceListCard` sont montrés avec
`reponse` **ou** `crm`.

**Icônes** : ajouter `clients`, `quotes`, `contracts`, `chevron`.

- [ ] **Étape 4 : relancer les tests et les contrôles** — `pnpm test && pnpm lint && pnpm typecheck` → tout
  passe.
- [ ] **Étape 5 : commit** — `git commit -m "crm : choix de l'espace dans le menu, accueil par espace"`

---

### Tâche 8 : les écrans Clients

**Fichiers :**
- Créer : `apps/web/lib/crm.ts` (types et aides) et `apps/web/lib/crm.test.ts`,
  `apps/web/app/(app)/crm/clients/page.tsx`, `apps/web/app/(app)/crm/clients/[id]/page.tsx`,
  `apps/web/components/crm/client-form.tsx`
- Modifier : `apps/web/lib/types.ts` (types de l'API du CRM)

**Interfaces :**
- Consomme : les routes de la tâche 3 ; `GET /companies/lookup?siret=` (public, déjà là) ; `ExcelImport` et
  `TemplateLink` avec `path="/crm/clients"`.
- Produit (`lib/crm.ts`) :
  - `KIND_LABELS = { company: "Entreprise", public: "Acheteur public", individual: "Particulier" }` ;
  - `clientFilters` (Tous · Entreprises · Acheteurs publics · Particuliers · Avec contrat) ;
  - `historyLabel(kind)` ;
  - les montants passent par `formatCents` et les dates par `formatDate` de `lib/format.ts` (déjà là).

- [ ] **Étape 1 : écrire les tests qui échouent** (`lib/crm.test.ts`)

```ts
it("names the kinds of clients", () => {
  expect(KIND_LABELS.public).toBe("Acheteur public");
});
it("turns a filter into the query of the list", () => {
  expect(filterQuery("avec-contrat")).toEqual({ with_contract: "true" });
  expect(filterQuery("particuliers")).toEqual({ kind: "individual" });
  expect(filterQuery("tous")).toEqual({});
});
it("names each line of the history", () => {
  expect(historyLabel("bid")).toBe("Dossier d'appel d'offres");
});
```

- [ ] **Étape 2 : lancer les tests, ils échouent** — `pnpm test lib/crm.test.ts`.
- [ ] **Étape 3 : écrire les écrans**

**Liste des clients**
- Filtres en onglets et une recherche.
- Un tableau, avec des cartes sur téléphone.
- Boutons « Nouveau client » et « Importer mes clients » (`ExcelImport` et le lien vers le modèle).
- État vide : « Ajoutez votre premier client ou importez votre liste. »

**Formulaire du client**
- Type ; « SIRET ou nom de l'entreprise ».
- 14 chiffres déclenchent `/companies/lookup` ; un nom de 3 caractères ou plus déclenche
  `/crm/companies/search` et propose une liste à choisir.
- Le choix remplit nom, SIRET, adresse, code postal et ville.
- Si l'annuaire ne répond pas : « L'annuaire ne répond pas : saisissez les informations. »
- Un particulier n'a pas de recherche.

**Fiche du client**
- En-tête modifiable.
- Blocs « Contacts », « Adresses d'intervention », « Notes », puis l'historique.
- Boutons « Nouveau devis » (`/crm/devis/nouveau?client=<id>`) et « Nouveau contrat »
  (`/crm/contrats/nouveau?client=<id>`), plus « Archiver ».

Reprendre les briques de `components/ui.tsx` et `blocks.tsx`.

- [ ] **Étape 4 : relancer les tests et les contrôles** — `pnpm test && pnpm lint && pnpm typecheck` → tout
  passe.
- [ ] **Étape 5 : commit** — `git commit -m "crm : écrans des clients"`

---

### Tâche 9 : les écrans Devis, le coût horaire et le coût des prestations

**Fichiers :**
- Créer : `apps/web/app/(app)/crm/devis/page.tsx`, `apps/web/app/(app)/crm/devis/[id]/page.tsx`,
  `apps/web/app/(app)/crm/devis/nouveau/page.tsx`
- Modifier : `apps/web/components/dossier/added-lines.tsx` (colonne de coût facultative),
  `apps/web/components/profile/rates.tsx` (coût horaire chargé), `apps/web/components/profile/price-list.tsx`
  (coût facultatif), `apps/web/lib/crm.ts` (et son test)

**Interfaces :**
- Consomme : les routes de la tâche 4 ; `AddedLines` reçoit `withCost?: boolean` (absent : écran actuel
  inchangé).
- Produit (`lib/crm.ts`) :
  - `STAGE_LABELS = { draft: "Brouillon", sent: "Envoyé", accepted: "Accepté", lost: "Perdu" }` ;
  - `QUOTE_FLAG_LABELS = { follow_up: "À relancer", expiring: "Expire bientôt", expired: "Expiré" }` ;
  - `LOST_REASONS` (prix, délai, concurrent, sans suite, autre) ;
  - `marginText(margin_bp: number | null, costsMissing: boolean): string` ;
  - `percent(bp: number | null): string`.

- [ ] **Étape 1 : écrire les tests qui échouent**

```ts
it("shows a margin only with every cost", () => {
  expect(marginText(2667, false)).toBe("26,7 %");
  expect(marginText(null, true)).toBe("coûts à compléter");
  expect(marginText(null, false)).toBe("—");
});
it("names the stages and the flags", () => {
  expect(STAGE_LABELS.sent).toBe("Envoyé");
  expect(QUOTE_FLAG_LABELS.follow_up).toBe("À relancer");
});
```

- [ ] **Étape 2 : lancer les tests, ils échouent** — `pnpm test lib/crm.test.ts`.
- [ ] **Étape 3 : écrire les écrans**

**Liste des devis**
- Quatre chiffres en haut : en attente, acceptés cette année, taux de réussite, marge moyenne.
- Filtres par étape.
- Colonnes : numéro, client, objet, date, valable jusqu'au, montant HT, marge, étape, avec les badges des
  `flags`.
- Un devis de consultation porte la mention « Consultation », avec un lien vers son dossier.

**Nouveau devis et écran d'un devis**
- Client (prérempli par `?client=`), adresse d'intervention du client, objet, validité, TVA, numéro.
- `AddedLines withCost`, avec « Ma liste de prix » : le coût suit la prestation choisie. Une ligne en heures
  propose le taux horaire du profil comme prix.
- Boutons « Enregistrer et préparer le document », « Télécharger » (PDF et Word), « Marquer comme envoyé »,
  « Accepté » et « Perdu ». « Perdu » ouvre le choix de la raison.
- Quand le devis est accepté, le bouton « Créer le contrat » appelle `POST /crm/quotes/{id}/contract`, puis
  ouvre le contrat.
- Un devis de dossier montre seulement les étapes et le lien « Modifier dans le dossier ».
- La marge s'affiche avec `marginText`, à côté du total, jamais sur le document.

**Profil**
- `RatesCard` : champ « Coût horaire chargé (salaire + charges) », avec l'aide « Sert à calculer la marge de
  vos devis. Il n'apparaît jamais sur un document. »
- `PriceListCard` : colonne « Coût de revient (facultatif) ».

- [ ] **Étape 4 : relancer les tests et les contrôles** — `pnpm test && pnpm lint && pnpm typecheck` → tout
  passe.
- [ ] **Étape 5 : commit** — `git commit -m "crm : écrans des devis, coût horaire et coût des prestations"`

---

### Tâche 10 : les écrans Contrats, le tableau de bord du CRM et le bouton du marché gagné

**Fichiers :**
- Créer : `apps/web/app/(app)/crm/contrats/page.tsx`, `apps/web/app/(app)/crm/contrats/[id]/page.tsx`,
  `apps/web/app/(app)/crm/contrats/nouveau/page.tsx`
- Modifier : `apps/web/app/(app)/crm/page.tsx` (tableau de bord), `apps/web/components/dossier/guide.tsx`,
  `apps/web/lib/crm.ts` (et son test)

**Interfaces :**
- Consomme : les routes des tâches 5 et 6 ; `useMe().modules`.
- Produit (`lib/crm.ts`) :
  - `frequencyText(count: number | null, period: string | null, note: string | null): string` ;
  - `CONTRACT_STATUS_LABELS` ;
  - `CONTRACT_FLAG_LABELS = { notice_soon: "Préavis proche", renewal_soon: "Échéance proche" }` ;
  - `BILLING_LABELS`.

- [ ] **Étape 1 : écrire les tests qui échouent**

```ts
it("says how often the work is done", () => {
  expect(frequencyText(3, "week", null)).toBe("3 passages par semaine");
  expect(frequencyText(1, "month", null)).toBe("1 passage par mois");
  expect(frequencyText(null, null, "à la demande")).toBe("à la demande");
  expect(frequencyText(2, "year", "vitrerie")).toBe("2 passages par an · vitrerie");
});
```

- [ ] **Étape 2 : lancer les tests, ils échouent** — `pnpm test lib/crm.test.ts`.
- [ ] **Étape 3 : écrire les écrans**

**Liste des contrats**
- Trois chiffres en haut : contrats actifs, total récurrent par an, à renouveler dans les 90 jours.
- Filtres Actifs · En pause · Arrêtés · Tous.
- Colonnes : numéro, client, adresse d'intervention, fréquence, prix par an, échéance, état, avec les badges.

**Fiche d'un contrat** : tous les champs de `ContractIn` ; la date limite de résiliation est affichée en
clair.

**Tableau de bord `/crm`**
- Quatre cartes, puis la liste « À traiter » ; chaque ligne mène à `href`.
- Quand `empty` est vrai : trois boutons, « Ajouter un client », « Importer mes clients » et
  « Faire un devis ».

**Dossier gagné** : dans `guide.tsx`, si `status === "won"` et que l'entreprise a le module `crm`, le bouton
« Créer le contrat dans le CRM » appelle `POST /crm/bids/{id}/contract`, puis `router.push` vers le contrat.

- [ ] **Étape 4 : relancer les tests et les contrôles** — `pnpm test && pnpm lint && pnpm typecheck` → tout
  passe.
- [ ] **Étape 5 : commit** — `git commit -m "crm : contrats, tableau de bord, marché gagné vers le CRM"`

---

### Tâche 11 : documentation, parcours dans le navigateur et contrôles complets

**Fichiers :**
- Modifier :
  - `docs/12-decisions.md` (ADR-058) ;
  - `docs/04-specifications-fonctionnelles.md` (« Module 7 — CRM », de US-7.1 à US-7.5) ;
  - `docs/06-modele-de-donnees.md` (tables `crm_*` et nouvelles colonnes) ;
  - `docs/10-roadmap-taches.md` ;
  - `CLAUDE.md` (§6) ;
  - `apps/web/e2e/journey.cjs` et `apps/web/e2e/README.md`.

- [ ] **Étape 1 : écrire la documentation**

- **ADR-058** :
  - le CRM est un module de Pilao ;
  - un espace par groupe de modules dans le menu ;
  - un seul registre de devis ;
  - la marge calculée seulement avec tous les coûts ;
  - les seuils 7 / 90 / 30 ;
  - ce qui est écarté : une copie d'un autre CRM, un CRM externe.
- **US-7.1 à US-7.5** : le menu, les clients, les devis, les contrats, le tableau de bord et le lien avec les
  appels d'offres, chacune avec ses critères d'acceptation repris de la conception.
- **`docs/10`** : une partie « Module CRM (ADR-058) » avec :
  - `- [x] CRM-1 Ventes : …` ;
  - `- [ ] CRM-2 Exécution` ;
  - `- [ ] CRM-3 Chiffres (facture électronique : plateforme agréée)` ;
  - `- [ ] CRM-4 Logistique`.
  - P4-16 ne garde que « import Excel de la liste de prix » : le suivi des devis passe dans CRM-1.
- **`CLAUDE.md` §6** : une ligne « Module CRM, lot 1 fait (ADR-058) : … ».

- [ ] **Étape 2 : ajouter le CRM au parcours dans le navigateur**

Le parcours (`journey.cjs`), après le lot 3 de l'administration :
1. l'admin active « CRM » pour l'entreprise du parcours ;
2. le menu montre deux blocs ; un clic sur « CRM » replie « Appels d'offres » ;
3. un client est créé par saisie (l'annuaire est coupé dans le parcours : le message s'affiche) ;
4. un devis est fait avec une ligne en heures : marge « 26,7 % » avec le coût horaire chargé ;
5. le PDF est téléchargé ; le devis est marqué envoyé, puis accepté ; « Créer le contrat » ouvre le contrat ;
6. le dossier gagné du parcours donne « Créer le contrat dans le CRM » ;
7. le tableau de bord du CRM est vide de relances ;
8. sur téléphone, les deux blocs sont vérifiés dans le menu.

Des captures sont prises à chaque étape. Le `README.md` du parcours décrit ces étapes en une phrase.

- [ ] **Étape 3 : lancer toutes les vérifications**

```bash
cd apps/api && uv run pytest -q && uv run ruff check . && uv run black --check . && uv run mypy app
cd apps/web && pnpm test && pnpm lint && pnpm typecheck && pnpm format:check
```

Puis le parcours, selon `apps/web/e2e/README.md`.
Attendu : tout passe, et le parcours se termine par « déconnexion ».

- [ ] **Étape 4 : commit** — `git commit -m "crm : ADR-058, US-7, parcours navigateur"`

- [ ] **Étape 5 : présenter le lot à l'utilisateur** (captures du menu, d'un client, d'un devis avec sa marge,
  d'un contrat, du tableau de bord) et **attendre son « go »** avant `git push -u origin
  claude/nouveau-projet-5gm1zc`. Après l'envoi, suivre CI puis Deploy, et vérifier app.pilao.pro.
