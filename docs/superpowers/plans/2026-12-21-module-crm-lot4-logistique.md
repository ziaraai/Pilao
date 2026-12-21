# Module CRM, lot 4 (Logistique) — plan

> **Pour l'exécution :** utiliser superpowers:subagent-driven-development ou superpowers:executing-plans,
> tâche par tâche. Les cases `- [ ]` servent au suivi.

**But :** tenir le stock du dépôt, commander aux fournisseurs (bon de commande, envoi sur un clic, réception
partielle), et donner à chaque agent sa liste « à emporter » faite depuis le planning, avec « Il manque… ».

**Architecture :** nouvelles tables `crm_suppliers`, `crm_stock_moves`, `crm_orders`, `crm_order_lines`,
`crm_pick_items`, `crm_pick_extras`, `crm_pick_loads` et colonnes de stock sur `crm_products` (migration
`0041`). Règles pures dans `app/domain/crm_logistics.py`. Services : `crm_stock` (articles, mouvements,
inventaire, liste du stock), `crm_suppliers`, `crm_orders` (brouillons, numéro, réception), `crm_order_files`
(Word + PDF dans le worker, e-mail), `crm_picks` (listes types, lignes d'un passage, chargement, listes du jour,
manques). Routes `/crm/...` sous `require_module("crm")`, routes `/agent/{jeton}/...` pour le téléphone. Côté
écran : `/crm/stock`, `/crm/commandes`, `/crm/commandes/[id]`, `/crm/a-emporter`, une carte « À emporter » sur
contrat et chantier, une section dans le panneau d'un passage, la page de l'agent.

**Technique :** FastAPI, SQLAlchemy 2, Alembic, Pydantic v2, RQ, PostgreSQL ; `python-docx` + LibreOffice
(PDF) ; Next.js (App Router), Tailwind, vitest ; Playwright pour le parcours.

**Conception :** `docs/superpowers/specs/2026-12-21-module-crm-lot4-logistique-design.md`

## Règles communes (valent pour chaque tâche)

- Code, tables et API en anglais ; textes de l'écran, messages d'erreur et documentation en français.
- Toute table porte `org_id` (`OrgScoped`) ; toute requête passe par `ScopedDb`. Chaque route a un test qui
  prouve qu'une autre entreprise ne voit rien (404 ou liste vide) ; les routes du bureau ont un test
  `module_disabled` sans le CRM.
- Quantités `Numeric(10,2)`, rendues en texte à deux décimales (`"12.00"`, `format(q.quantize(Decimal("0.01")),
  "f")` pour une quantité calculée) ; l'écran retire les « ,00 » ; montants
  en centimes, HT ; jours en heure de Paris (`app.services.documents.PARIS`).
- Valeurs fixées : numéro **`BC-{AAAA}-{NNNN}`** (`format_number("BC", year, seq)` du lot 3) ; **100** lignes
  par commande ; **50** lignes par liste type ; **30** lignes ajoutées par passage ; **200** fournisseurs ;
  besoin sur **7** jours (aujourd'hui à J+6) ; mouvements par **50** ; rythmes `each`, `week` (semaine ISO),
  `month`.
- Le matériel (`kind = "equipment"`) n'a jamais de mouvement « Chargé » ni « Rapporté », ni seuil.
- Le stock peut passer sous zéro ; il n'est jamais refusé à cause du stock.
- Aucun e-mail sans un clic ; aucune réponse `/agent/...` ne porte un prix, un fournisseur ou une commande.
- Une seule migration : `0041` (`down_revision = "0040"`). Aucun appel d'IA, aucun crédit.
- Python : `ruff`, `black`, `mypy` strict sur `app/`. Front : `eslint`, `prettier`, `strict`.
- Rien n'est poussé sans le « go » de l'utilisateur : un envoi met app.pilao.pro à jour.
- Commandes : `cd apps/api && uv run pytest <fichier> -q` ; `cd apps/web && pnpm test`.

## Points de vigilance (à tester, la conception ne les nomme pas)

1. **Charger puis décocher puis recharger.** Le stock revient exactement à son point de départ, aucun
   mouvement en double ; un manque soldé redevient ouvert puis soldé — tâche 7.
2. **Réception plus grande que le reste.** Refusée (422 « Il reste N à recevoir sur cette ligne. »), rien
   n'est enregistré pour aucune ligne — tâche 5.
3. **Liste type changée après le chargement.** La ligne chargée reste visible avec sa quantité chargée,
   même si l'article n'est plus dans la liste type ; on peut la décocher — tâche 7.
4. **Passage annulé qui portait un manque.** Le manque va au passage prévu suivant ; sans passage, il apparaît
   dans « À traiter » — tâches 7 et 10.
5. **Deux commandes passées en même temps.** Jamais le même numéro (verrou de l'entreprise) — tâche 4.

## Aides de test (dans `apps/api/tests/api/crm_helpers.py`, écrites par la tâche qui les utilise la première)

- `new_supplier(c, name="Hygiène Pro", **fields) -> str` (tâche 4) : `POST /crm/suppliers` avec
  `email="commandes@hygiene-pro.fr"`, `delay_days=3` par défaut.
- `new_product(c, name="Sac poubelle 90 l", unit="rouleau", **fields) -> str` (tâche 3) : `POST /crm/products`
  (`cost_cents=450` par défaut).
- `PdfFake` (tâche 5) : `convert(docx)` rend un vrai PDF d'une page (comme `ArchiveFake`) ou lève `error`.
- `visit_on(c, url, day, agent_ids=(), start="08:00") -> str` (tâche 7) : `POST {url}` (visites d'un contrat
  ou d'un chantier) avec 60 minutes ; rend l'id.
- `contract_for(c, name="Résidence Les Pins") -> str` (tâche 6) : client `new_client` + `new_contract(...)["id"]`.
- `product(c, pid) -> dict` (tâche 3) : l'article lu dans `GET /crm/products`.
- `placed_order(c, lines, **fields) -> str` (tâche 5) : fournisseur `new_supplier`, brouillon au dépôt, lignes
  `(product_id | None, quantité, prix)` (une ligne libre s'appelle « Gants nitrile », unité « boîte »), passée.
- Existants : `crm_company`, `new_client`, `new_agent`, `agent_link`, `public_client`, `bare_project`,
  `paris_today`, `new_contract` (`tests/api/test_crm_contracts.py`, rend le JSON), `ArchiveFake`.

---

### Task 1: les tables du lot 4, la migration 0041 et le menu

**Fichiers :**
- Créer : `apps/api/app/db/models/crm_logistics.py` (exporté dans `app/db/models/__init__.py`)
- Modifier : `apps/api/app/db/models/crm_execution.py` (`CrmProduct`), `apps/api/app/modules.py`
- Créer : `apps/api/alembic/versions/0041_crm_logistics.py`
- Tests : `apps/api/tests/domain/test_modules.py`, `apps/api/tests/api/test_admin_modules.py`,
  `apps/api/tests/db/test_migrations.py` (existant)

**Interfaces :**
- Produit : modèles `CrmSupplier`, `CrmStockMove`, `CrmOrder`, `CrmOrderLine`, `CrmPickItem`, `CrmPickExtra`,
  `CrmPickLoad` ; constantes `PRODUCT_KINDS = ("product", "equipment")`, `MOVE_KINDS = ("received", "loaded",
  "returned", "count", "adjust")`, `ORDER_STATUSES = ("draft", "ordered", "partial", "received", "cancelled")`,
  `PICK_RHYTHMS = ("each", "week", "month")`, `EXTRA_KINDS = ("added", "missing")` ; `CrmProduct.kind`,
  `.supplier_id`, `.supplier_ref`, `.storage`, `.stock_qty`, `.alert_qty`, `.reorder_qty`.

- [ ] **Étape 1 : écrire le test qui échoue** (et mettre à jour `test_admin_modules.py` de la même façon)

```python
def test_the_crm_menu_has_the_logistics() -> None:
    assert BY_KEY["crm"].nav == (
        "Tableau de bord", "Planning", "Clients", "Devis", "Contrats", "Chantiers",
        "À emporter", "Stock", "Commandes", "Factures", "Statistiques", "Équipe",
    )
```

- [ ] **Étape 2 : le lancer, il échoue** — `uv run pytest tests/domain/test_modules.py -q` ; attendu : échec sur `nav`.

- [ ] **Étape 3 : modèles, migration, menu**

- `modules.py` : `nav` ci-dessus ; `contents` reçoit « le stock du dépôt, les commandes aux fournisseurs et les
  listes à emporter » ; description « Clients, devis, contrats, planning, chantiers, stock et factures : la
  gestion de tous les jours. ».
- `crm_products` + `kind` text not null défaut `product` (contrainte `PRODUCT_KINDS`) ; `supplier_id` →
  `crm_suppliers` `SET NULL` (index) ; `supplier_ref`, `storage` text ; `stock_qty` numeric(10,2) not null
  défaut 0 ; `alert_qty` numeric(10,2) (null ou `≥ 0`) ; `reorder_qty` numeric(10,2) (null ou `> 0`).
- `crm_suppliers` (`IdMixin, TimestampMixin, OrgScoped`) : `name` not null, `contact_name`, `email`, `phone`,
  `note` text ; `delay_days` int (null ou 0–365) ; `archived_at`.
- `crm_orders` : `supplier_id` → `crm_suppliers` `RESTRICT` (index) ; `destination` text not null défaut
  `depot` (`depot`/`project`) ; `project_id` → `crm_projects` `SET NULL` (index) ; `status` défaut `draft`
  (`ORDER_STATUSES`) ; `year`, `seq` int ; `number` text ; index unique partiel (`org_id`, `year`, `seq`) quand
  `seq` non nul ; `ordered_on`, `expected_on` date ; `delivery_address`, `note` text ; `closed_short` bool not
  null défaut false ; `sent_at` timestamptz, `sent_to` text, `sent_how` text (null, `email`, `other`) ;
  `docx_file_id`, `pdf_file_id` → `files` `SET NULL` ; `file_status` text not null défaut `none`
  (`none`/`making`/`ready`/`error`) ; `file_error` text ; `total_ht_cents` bigint not null défaut 0 ;
  `created_by` → `users` `SET NULL`.
- `crm_order_lines` : `order_id` `CASCADE` (index) ; `position` int not null ; `product_id` → `crm_products`
  `RESTRICT` (null : ligne libre) ; `label`, `unit` text not null ; `supplier_ref` text ; `quantity`
  numeric(10,2) `> 0` ; `unit_cost_cents` int `≥ 0` ; `received_qty` numeric(10,2) not null défaut 0,
  contrainte `received_qty >= 0 and received_qty <= quantity`.
- `crm_stock_moves` : `product_id` `RESTRICT` ; `kind` (`MOVE_KINDS`) ; `quantity` numeric(10,2) `<> 0` ;
  `order_line_id` → `crm_order_lines` `SET NULL` ; `visit_id` → `crm_visits` `SET NULL` ; `note` text ;
  `user_id` → `users` `SET NULL` ; `agent_id` → `crm_agents` `SET NULL` ; index (`org_id`, `product_id`,
  `created_at`).
- `crm_pick_items` : `contract_id`, `project_id` (`CASCADE`, index, exactement un des deux) ; `product_id`
  `RESTRICT` ; `quantity` `> 0` ; `rhythm` (`PICK_RHYTHMS`) ; `position` int.
- `crm_pick_extras` : `visit_id`, `contract_id`, `project_id` (`CASCADE`, index) ; contrainte « `kind =
  'added'` et seul `visit_id` rempli, ou `kind = 'missing'`, `visit_id` vide et exactement un de
  `contract_id`/`project_id` » ; `product_id` `RESTRICT` ; `quantity` `> 0` ; `kind` (`EXTRA_KINDS`) ;
  `note` text ; `reported_visit_id`, `loaded_visit_id` → `crm_visits` `SET NULL` ; `agent_id`, `user_id` `SET
  NULL`.
- `crm_pick_loads` : `visit_id` `CASCADE` (index) ; `product_id` `RESTRICT` ; `quantity` `> 0` ; `agent_id`,
  `user_id` `SET NULL` ; unique (`visit_id`, `product_id`).
- `downgrade` retire le tout dans l'ordre inverse.

- [ ] **Étape 4 : relancer** — `uv run pytest tests/domain/test_modules.py tests/api/test_admin_modules.py tests/db/test_migrations.py tests/api/test_crm_module.py -q` ; attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : tables de la logistique et migration 0041"`.

---

### Task 2: les règles de la logistique (fonctions pures)

**Fichiers :**
- Créer : `apps/api/app/domain/crm_logistics.py`
- Test : `apps/api/tests/domain/test_crm_logistics.py`

**Interfaces :**
- Produit :
  - `storage_key(storage: str | None) -> tuple[int, tuple[tuple[int, int | str], ...]]` (ordre naturel, vide
    en dernier, sans tenir compte des majuscules ni des espaces autour) ;
  - `carrying_visits(visits: Sequence[tuple[uuid.UUID, date]], rhythm: str) -> set[uuid.UUID]` (les passages
    déjà triés par jour et heure, non annulés ; `each` → tous ; `week` → le premier de chaque semaine ISO ;
    `month` → le premier de chaque mois) ;
  - `StockState = Literal["ok", "to_order", "to_count"]` ;
    `stock_state(kind: str, stock: Decimal, need: Decimal, on_order: Decimal, alert: Decimal | None) ->
    StockState` (`to_count` si `stock < 0` ; matériel toujours `ok` sinon) ;
  - `suggested_qty(stock: Decimal, need: Decimal, on_order: Decimal, alert: Decimal | None, reorder: Decimal |
    None) -> Decimal` (§ 5.3 de la conception ; 0 quand rien n'est à commander) ;
  - `order_status(lines: Sequence[tuple[Decimal, Decimal]]) -> Literal["ordered", "partial", "received"]`
    (couples quantité, reçu) ;
  - `ORDER_PREFIX = "BC"`.

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
def test_storage_sorts_naturally_and_blank_last() -> None:
    shelves = ["B1", "a10", None, "A2", " a1 ", "", "Camionnette 1"]
    assert sorted(shelves, key=storage_key) == [" a1 ", "A2", "a10", "B1", "Camionnette 1", None, ""]

def test_rhythm_week_takes_the_first_visit_of_each_iso_week() -> None:
    a, b, c, d = (uuid.uuid4() for _ in range(4))
    visits = [(a, date(2026, 12, 21)), (b, date(2026, 12, 23)), (c, date(2026, 12, 28)), (d, date(2027, 1, 4))]
    assert carrying_visits(visits, "each") == {a, b, c, d}
    assert carrying_visits(visits, "week") == {a, c, d}
    assert carrying_visits(visits, "month") == {a, d}

def test_stock_state() -> None:
    D = Decimal
    assert stock_state("product", D(8), D(4), D(0), D(5)) == "to_order"    # 8 - 4 < 5
    assert stock_state("product", D(8), D(4), D(2), D(5)) == "ok"          # 8 - 4 + 2 = 6
    assert stock_state("product", D(3), D(4), D(0), None) == "to_order"    # sans seuil : sous zéro
    assert stock_state("product", D(-1), D(0), D(0), D(5)) == "to_count"
    assert stock_state("equipment", D(1), D(3), D(0), None) == "ok"

def test_suggested_qty() -> None:
    D = Decimal
    assert suggested_qty(D(10), D(4), D(0), D(5), None) == D(0)            # 10 - 4 ≥ 5
    assert suggested_qty(D("2.5"), D(4), D(1), D(5), None) == D(6)         # 4 + 5 - 2.5 - 1 = 5.5 → 6
    assert suggested_qty(D(2), D(4), D(0), D(5), D(24)) == D(24)           # au moins la quantité habituelle
    assert suggested_qty(D(3), D(4), D(0), None, None) == D(1)

def test_order_status_from_lines() -> None:
    D = Decimal
    assert order_status([(D(12), D(0)), (D(3), D(0))]) == "ordered"
    assert order_status([(D(12), D(12)), (D(3), D(0))]) == "partial"
    assert order_status([(D(12), D(12)), (D(3), D(3))]) == "received"
```

- [ ] **Étape 2 : les lancer, ils échouent** — `uv run pytest tests/domain/test_crm_logistics.py -q` ;
  attendu : `ImportError`.

- [ ] **Étape 3 : écrire les fonctions** dans `app/domain/crm_logistics.py` (pas d'accès à la base).

- [ ] **Étape 4 : relancer** — attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : règles du stock, des listes et des commandes"`.

---

### Task 3: les articles du stock et leurs mouvements

**Fichiers :**
- Créer : `apps/api/app/schemas/crm_logistics.py`, `apps/api/app/services/crm_stock.py`,
  `apps/api/app/routers/crm_stock.py` (inclus dans `app/main.py` comme les autres routeurs du CRM)
- Modifier : `apps/api/app/schemas/crm_execution.py` (`ProductIn`, `ProductOut`), `apps/api/app/services/crm_team.py`
  (`product_out`, `create_product`, `update_product`)
- Test : `apps/api/tests/api/test_crm_stock.py`

**Interfaces :**
- Consomme : `storage_key`, constantes de la tâche 1.
- Produit :
  - `ProductIn` + `kind: Literal["product", "equipment"] = "product"`, `supplier_id: uuid.UUID | None = None`,
    `supplier_ref: str | None` (≤ 100), `storage: str | None` (≤ 50), `alert_qty: StockQty | None = None`,
    `reorder_qty: Quantity | None = None`, `stock_qty: StockQty | None = None` (**à la création seulement** :
    une quantité non nulle fait un mouvement `count` ; ignoré en modification) ; un matériel garde
    `alert_qty = reorder_qty = None`. `StockQty = Annotated[Decimal, Field(ge=0, max_digits=10,
    decimal_places=2)]`, `SignedQty = Annotated[Decimal, Field(max_digits=10, decimal_places=2)]`.
  - `ProductOut` + `kind`, `supplier_id`, `supplier_name: str | None`, `supplier_ref`, `storage`, `stock_qty: str`,
    `alert_qty: str | None`, `reorder_qty: str | None`.
  - `crm_stock.move(db, product: CrmProduct, kind: str, quantity: Decimal, *, user_id=None, agent_id=None,
    visit_id=None, order_line_id=None, note=None) -> CrmStockMove` : relit l'article `with_for_update`, ajoute
    `quantity` à `stock_qty`, écrit le mouvement ; ne fait **pas** de commit ; refuse (ValueError) un matériel
    pour `loaded`/`returned`/`received`/`adjust`.
  - `CountIn(quantity: StockQty, note: str | None)`, `InventoryIn(counts: list[CountLineIn(product_id,
    quantity: StockQty)] ≤ 500)`, `AdjustIn(quantity: SignedQty ≠ 0, note: str 1–200)` ;
    `MoveOut(id, created_at, kind, quantity: str, what: str, who: str | None)`, `MovesOut(items: list[MoveOut],
    more: bool)`.
  - Routes : `POST /crm/products/{id}/count` → `ProductOut` ; `POST /crm/stock/inventory` → `{"changed": int}` ;
    `POST /crm/products/{id}/adjust` → `ProductOut` (422 `equipment` « Le matériel ne se corrige qu'en le
    comptant. ») ; `GET /crm/products/{id}/moves?before=<iso>` → `MovesOut` (50, du plus récent).
  - `what` : `received` « Commande BC-2026-0001 », `loaded`/`returned` « Passage du 21/12 chez Résidence Les
    Pins », `count` « Inventaire », `adjust` la note ; `who` : nom de l'agent ou de l'utilisateur.

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
def test_a_product_is_created_with_its_stock_and_counted(make_client) -> None:
    c = crm_company(make_client)
    pid = new_product(c, storage="A2", alert_qty="5", reorder_qty="24", stock_qty="12")
    assert {"stock_qty": "12.00", "storage": "A2", "kind": "product"}.items() <= product(c, pid).items()
    res = c.post(f"/crm/products/{pid}/count", json={"quantity": "9"})
    assert res.json()["stock_qty"] == "9.00"
    moves = c.get(f"/crm/products/{pid}/moves").json()["items"]
    assert [(m["kind"], m["quantity"], m["what"]) for m in moves] == [
        ("count", "-3.00", "Inventaire"), ("count", "12.00", "Inventaire")]

def test_an_adjustment_needs_a_reason_and_may_go_below_zero(make_client) -> None:
    c = crm_company(make_client)
    pid = new_product(c)
    assert c.post(f"/crm/products/{pid}/adjust", json={"quantity": "-2", "note": ""}).status_code == 422
    res = c.post(f"/crm/products/{pid}/adjust", json={"quantity": "-2", "note": "cassé"})
    assert res.json()["stock_qty"] == "-2.00"

def test_equipment_is_only_counted(make_client) -> None:
    c = crm_company(make_client)
    pid = new_product(c, name="Autolaveuse", unit="u", kind="equipment", alert_qty="1")
    assert c.get("/crm/products").json()[0]["alert_qty"] is None
    assert c.post(f"/crm/products/{pid}/adjust", json={"quantity": "1", "note": "achat"}).status_code == 422

def test_inventory_changes_only_the_counted_products(make_client) -> None: ...  # 2 articles, 1 compté → changed == 1
def test_moves_page_by_fifty(make_client) -> None: ...  # 55 corrections → 50 puis 5, more True puis False
def test_another_company_sees_no_product_or_move(make_client) -> None: ...  # 404 sur count, adjust, moves
def test_stock_needs_the_crm(make_client) -> None: ...  # module_disabled sur /crm/stock/inventory
```

- [ ] **Étape 2 : les lancer, ils échouent** — `uv run pytest tests/api/test_crm_stock.py -q`.

- [ ] **Étape 3 : schémas, service, routes** ; le journal (`audit_logs`) note `stock_count`, `stock_inventory`,
  `stock_adjust`.

- [ ] **Étape 4 : relancer** `tests/api/test_crm_stock.py tests/api/test_crm_team.py` ; attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : articles du stock, inventaire et mouvements"`.

---

### Task 4: les fournisseurs et les commandes (brouillon, numéro, annulation)

**Fichiers :**
- Créer : `apps/api/app/services/crm_suppliers.py`, `apps/api/app/services/crm_orders.py`,
  `apps/api/app/routers/crm_orders.py`
- Modifier : `apps/api/app/schemas/crm_logistics.py`, `apps/api/app/main.py`
- Tests : `apps/api/tests/api/test_crm_suppliers.py`, `apps/api/tests/api/test_crm_orders.py`,
  `apps/api/tests/api/test_crm_order_race.py` (sur le modèle de `test_crm_invoice_race.py` : deux commandes
  passées en même temps depuis deux connexions → `0001` et `0002`)

**Interfaces :**
- Consomme : `format_number` (lot 3), `credits.lock_org`, `order_status`, `ORDER_PREFIX`.
- Produit :
  - `SupplierIn(name: AgentName, contact_name, email: EmailStr | None, phone, delay_days: int 0–365 | None,
    note ≤ 2000)` ; `SupplierOut(id, name, contact_name, email, phone, delay_days, note, archived, orders: int)` ;
    `GET/POST /crm/suppliers` (`?archived=`), `PUT/DELETE /crm/suppliers/{id}` (DELETE archive ; 200 au plus,
    422 `suppliers_full`).
  - `OrderNewIn(supplier_id, destination: Literal["depot", "project"] = "depot", project_id: uuid | None)` ;
    `OrderLineIn(product_id: uuid | None, label: str 1–300, supplier_ref: str | None ≤ 100, unit: Unit, quantity:
    Quantity, unit_cost_cents: int 0–100 000 000)` ; `OrderIn(supplier_id, destination, project_id,
    delivery_address ≤ 500 | None, expected_on: date | None, note ≤ 2000 | None, lines: list[OrderLineIn] ≤ 100)` ;
    `OrderTermsIn(expected_on: date | None, note: str | None)`.
  - `OrderLineOut(id, product_id, label, supplier_ref, unit, quantity: str, unit_cost_cents, received_qty: str,
    total_cents: int, product_cost_cents: int | None)` ; `OrderOut(id, number, status, late: bool, supplier:
    {id, name, email}, destination, project: {id, title} | None, ordered_on, expected_on, delivery_address, note,
    closed_short, sent_at, sent_to, sent_how, file_status, file_error, total_ht_cents, lines, lines_received:
    int, created_at)`.
  - `crm_orders.get_order(db, order_id) -> CrmOrder` (404 « Commande introuvable. ») ;
    `order_out(db, order, today) -> OrderOut` ; `new_draft(db, user, data: OrderNewIn) -> OrderOut` ;
    `update_draft(db, user, order_id, data: OrderIn) -> OrderOut` (409 `order_placed` « Une commande passée ne
    change plus : seules la date souhaitée et la note se modifient. » hors brouillon) ;
    `delete_draft` (409 hors brouillon) ; `place(db, user, order_id, queue) -> OrderOut` ;
    `set_terms` ; `cancel` (409 `order_received` « Une partie est reçue : clôturez la commande au lieu de
    l'annuler. ») ; `list_orders(db, status: str | None, today) -> list[OrderOut]` (brouillons d'abord, puis
    numéro décroissant) ; `on_order(db) -> dict[uuid.UUID, Decimal]` (reste à recevoir des commandes au
    dépôt `ordered`/`partial`, par article).
  - Routes : `GET/POST /crm/orders`, `GET/PUT/DELETE /crm/orders/{id}`, `POST /crm/orders/{id}/place`,
    `PUT /crm/orders/{id}/terms`, `POST /crm/orders/{id}/cancel`.
- Règles :
  - **Brouillon proposé** : `delivery_address` = pour un chantier, l'adresse de son lieu d'intervention (sinon
    celle du client) ; sinon celle de la dernière commande `destination = "depot"` passée ; sinon l'adresse
    de l'entreprise (`Organization.address_line`, `postal_code`, `city` du lot 3, « 12 rue des Lilas, 69003
    Lyon ») ; `expected_on` = aujourd'hui + `delay_days` (rien sans délai). Fournisseur archivé : 422
    `unknown_supplier`. `destination = "project"` sans chantier connu : 422 `unknown_project`.
  - **Une ligne d'article** sans `supplier_ref`/`unit`/prix donnés : l'appelant les envoie (l'écran les reprend
    de l'article) ; le service vérifie seulement que l'article existe et n'est pas archivé.
  - **Passer** : sous `credits.lock_org` ; brouillon avec au moins une ligne (422 `empty_order` « Ajoutez au
    moins une ligne. ») ; `seq` = max de l'année + 1 (lu après le verrou) ; `number = format_number("BC", year, seq)` ;
    `ordered_on` = aujourd'hui (Paris) ; `status = "ordered"` ; `total_ht_cents` recalculé (arrondi au centime
    comme `line_total_cents`) ; `file_status = "making"` puis `queue.enqueue_order_file(order.id)` (file
    indisponible : `file_status = "error"`, `file_error` = le message des factures) ; journal `order_place`.
  - **En retard** : `status in ("ordered", "partial")` et `expected_on < aujourd'hui`.

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
def test_a_draft_proposes_address_and_date(make_client) -> None:
    c = crm_company(make_client)
    c.put("/profile/company", json={"name": "Entreprise 1", "address_line": "12 rue des Lilas",
                                     "postal_code": "69003", "city": "Lyon"})
    sid = new_supplier(c)
    draft = c.post("/crm/orders", json={"supplier_id": sid}).json()
    assert draft["number"] is None and draft["status"] == "draft"
    assert draft["delivery_address"] == "12 rue des Lilas, 69003 Lyon"
    assert draft["expected_on"] == (paris_today() + timedelta(days=3)).isoformat()

def test_placing_numbers_and_freezes_the_lines(make_client, queue) -> None:
    c = crm_company(make_client)
    oid = draft_with_line(c)   # 12 × 1860 → 22 320
    assert {"number": f"BC-{paris_today().year}-0001", "status": "ordered", "total_ht_cents": 22320,
            "file_status": "making"}.items() <= c.post(f"/crm/orders/{oid}/place").json().items()
    assert queue.pending_order_files == [uuid.UUID(oid)]
    assert c.put(f"/crm/orders/{oid}", json=order_body(c)).status_code == 409
    assert c.put(f"/crm/orders/{oid}/terms", json={"expected_on": None, "note": "Livrer avant 10 h"}).status_code == 200

def test_an_empty_draft_cannot_be_placed(make_client) -> None: ...  # 422 empty_order
def test_two_orders_get_two_numbers(make_client) -> None: ...  # 0001 puis 0002 ; un brouillon supprimé ne prend rien
def test_a_late_order(make_client, db) -> None: ...  # expected_on hier → late True ; brouillon jamais late
def test_cancel_only_without_reception(make_client) -> None: ...  # placée → cancel 200, status cancelled
def test_suppliers_are_archived_not_deleted(make_client) -> None: ...  # orders == 1, DELETE → archived
def test_another_company_sees_no_supplier_or_order(make_client) -> None: ...
def test_orders_need_the_crm(make_client) -> None: ...
```

  `draft_with_line(c) -> str` et `order_body(c) -> dict` sont des aides locales du fichier de test.

- [ ] **Étape 2 : les lancer, ils échouent.**

- [ ] **Étape 3 : écrire** ; ajouter `enqueue_order_file(order_id)` au protocole `JobQueue`, à `RqJobQueue`
  (`"app.workers.jobs.order_file_job"`, `job_timeout=300`) et à la `FakeQueue` des tests
  (`pending_order_files`, `drain_order_files(converter)` qui appelle `run_order_file` de la tâche 5 ; la
  méthode de vidage s'écrit à la tâche 5).

- [ ] **Étape 4 : relancer** les deux fichiers ; attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : fournisseurs et commandes (brouillon, numéro BC)"`.

---

### Task 5: réception, bon de commande (Word, PDF) et envoi par e-mail

**Fichiers :**
- Créer : `apps/api/app/exports/order_docx.py`, `apps/api/app/services/crm_order_files.py`
- Modifier : `apps/api/app/services/crm_orders.py`, `apps/api/app/routers/crm_orders.py`,
  `apps/api/app/workers/jobs.py` (`order_file_job`), `apps/api/app/services/crm_invoice_mail.py` (rendre
  publics `company_email(org, user)` et `signature(org)`, appelants mis à jour)
- Tests : `apps/api/tests/api/test_crm_order_reception.py`, `apps/api/tests/api/test_crm_order_files.py`,
  `apps/api/tests/exports/test_order_docx.py`

**Interfaces :**
- Consomme : `crm_stock.move`, `order_status`, `crm_invoices.seller_of(org)`, `store_generated`, `load_logo`,
  `EmailDraftOut` et `InvoiceMailIn` du lot 3 (même forme : `to`, `subject`, `message`).
- Produit :
  - `ReceiveLineIn(line_id, quantity: Quantity)` ; `ReceiveIn(lines: list[ReceiveLineIn] ≥ 1, update_cost_line_ids:
    list[uuid] = [])` ; `ReceivedIn(received_qty: StockQty)`.
  - `crm_orders.receive(db, user, order_id, data) -> OrderOut` ; `correct_received(db, user, order_id, line_id,
    data) -> OrderOut` ; `close(db, user, order_id) -> OrderOut` ; `project_purchases(db, project_ids) ->
    dict[uuid.UUID, int]` (Σ `received_qty × unit_cost_cents`, arrondi au centime, commandes non annulées).
  - Routes : `POST /crm/orders/{id}/receive`, `PUT /crm/orders/{id}/lines/{line_id}/received`,
    `POST /crm/orders/{id}/close`, `GET /crm/orders/{id}/download?format=pdf|docx` → `DownloadUrlOut`,
    `POST /crm/orders/{id}/file` (refaire, comme les factures), `GET /crm/orders/{id}/email` → `EmailDraftOut`,
    `POST /crm/orders/{id}/send` (`InvoiceMailIn`) → `OrderOut`, `POST /crm/orders/{id}/ordered-other` →
    `OrderOut`.
  - `order_docx.OrderDocData(number, ordered_on, expected_on, seller, supplier, delivery_address, lines, total_ht_cents,
    note, brand_color, logo)` ; `build_order(d) -> DocBuilder` ; `HEADERS = ("Référence", "Désignation",
    "Unité", "Quantité", "Prix unitaire HT", "Total HT")`, `WIDTHS = (2.2, 5.2, 1.8, 2.2, 2.6, 2.6)`.
  - `crm_order_files.run_order_file(db, order_id, storage, converter: PdfConverter) -> None` (comme
    `run_invoice_file` : Word gardé, puis PDF ; erreur → `file_status = "error"`) ; nom « Bon de commande
    BC-2026-0001 - Hygiène Pro ».
- Règles :
  - **Recevoir** : commande `ordered`/`partial` (sinon 409 `not_open`) ; chaque quantité ≤ reste de sa ligne
    (sinon 422 `too_much` « Il reste N à recevoir sur cette ligne. », rien d'enregistré) ; `received_qty +=` ;
    commande au dépôt et ligne d'article : `move(..., "received", +q, order_line_id=…)` ; lignes dans
    `update_cost_line_ids` (lignes d'article seulement) : `product.cost_cents = unit_cost_cents` ;
    `status = order_status(...)` ; journal `order_receive`.
  - **Corriger** : `received_qty` nouveau entre 0 et la quantité ; mouvement de la différence (`received`,
    signé) pour une ligne d'article au dépôt ; statut recalculé ; refusé sur une commande annulée.
  - **Clore** : seulement `partial` ; `status = "received"`, `closed_short = True` ; journal `order_close`
    (et `order_cancel` pour l'annulation de la tâche 4).
  - **E-mail proposé** : destinataire l'e-mail du fournisseur ; objet « Commande BC-2026-0001 — Entreprise 1 » ;
    message « Bonjour,\n\nVeuillez trouver ci-joint notre bon de commande BC-2026-0001, à livrer le
    24/12/2026 à l'adresse : 12 rue des Lilas, 69003 Lyon.\nMerci de rappeler ce numéro sur le bon de livraison
    et la facture.\n\nCordialement,\n{signature} » (sans date souhaitée : « …BC-2026-0001, à livrer à
    l'adresse : … »). Envoi : PDF prêt (409 `not_ready` sinon), « {entreprise} via Pilao », réponse et copie
    cachée à l'entreprise ; `sent_at`, `sent_to`, `sent_how = "email"` ; journal `order_send`. Refusé sur
    brouillon et annulée (409).
  - Le document : en-tête de l'entreprise (`seller_of`), « Bon de commande BC-… », « Date : 21/12/2026 »,
    fournisseur (nom, contact, e-mail, téléphone), « Livraison : … », « Souhaitée le … », le tableau, « Total HT »,
    la note, puis « Merci de rappeler ce numéro sur le bon de livraison et la facture. ».

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
def test_a_partial_then_full_reception_moves_the_stock(make_client) -> None:
    c = crm_company(make_client)
    pid = new_product(c, cost_cents=1860)
    oid = placed_order(c, [(pid, "12", 1860), (None, "3", 990)])   # une ligne d'article, une ligne libre
    lines = c.get(f"/crm/orders/{oid}").json()["lines"]
    res = c.post(f"/crm/orders/{oid}/receive", json={"lines": [{"line_id": lines[0]["id"], "quantity": "5"}]})
    assert res.json()["status"] == "partial" and res.json()["lines_received"] == 0
    assert product(c, pid)["stock_qty"] == "5.00"
    c.post(f"/crm/orders/{oid}/receive", json={"lines": [
        {"line_id": lines[0]["id"], "quantity": "7"}, {"line_id": lines[1]["id"], "quantity": "3"}]})
    assert c.get(f"/crm/orders/{oid}").json()["status"] == "received"
    assert product(c, pid)["stock_qty"] == "12.00"

def test_receiving_more_than_left_changes_nothing(make_client) -> None:
    ...  # 12 commandés, 5 reçus ; [ligne0: 3, ligne0bis…] avec une ligne à 8 → 422 too_much ; stock et reçus inchangés

def test_a_new_price_updates_the_cost_only_when_ticked(make_client) -> None:
    ...  # article coût 1860, ligne à 1920 ; reçu sans update → 1860 ; autre commande avec update → 1920

def test_a_project_order_never_touches_the_stock_and_counts_in_its_purchases(make_client, db) -> None:
    ...  # destination project ; reçu 2 × 5000 → stock 0, project_purchases == {project: 10000}

def test_close_and_correct(make_client) -> None: ...  # partial → close → received + closed_short ; corriger 5 → 4 : stock -1

def test_order_file_then_email(make_client, queue, mailer, storage) -> None:
    ...  # placée → queue.drain_order_files(PdfFake()) → file_status ready ; GET email : to, objet, message ;
    ...  # POST send → sent_how email ; mailer.sent[0] : pièce jointe « Bon de commande BC-…-0001 - Hygiène Pro.pdf »,
    ...  # reply_to et bcc = e-mail de l'entreprise

def test_send_waits_for_the_pdf(make_client) -> None: ...  # 409 not_ready
def test_ordered_other(make_client) -> None: ...  # sent_how other, sent_at rempli, aucun e-mail
```

  `test_order_docx.py` : le texte du document contient « Bon de commande BC-2026-0001 », « Hygiène Pro »,
  « Livraison : 12 rue des Lilas, 69003 Lyon », la ligne (« SAC90 », « 12 », « 18,60 € », « 223,20 € »),
  « Total HT » « 223,20 € » ; `test_no_header_word_is_cut` (chaque colonne au moins aussi large que la colonne
  de même titre de la facture, somme 16,6 cm).

- [ ] **Étape 2 : les lancer, ils échouent.**

- [ ] **Étape 3 : écrire** ; `order_file_job(order_id)` utilise `get_pdf_converter()` comme `draft_quote_job`.

- [ ] **Étape 4 : relancer** les trois fichiers et `tests/api/test_crm_invoice_mail.py` ; attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : réception des commandes, bon de commande et envoi"`.

---

### Task 6: la liste type « À emporter » d'un contrat ou d'un chantier

**Fichiers :**
- Créer : `apps/api/app/services/crm_picks.py`, `apps/api/app/routers/crm_picks.py`
- Modifier : `apps/api/app/schemas/crm_logistics.py`, `apps/api/app/main.py`
- Test : `apps/api/tests/api/test_crm_pick_items.py`

**Interfaces :**
- Produit : `PickItemIn(product_id, quantity: Quantity, rhythm: Literal["each", "week", "month"] = "each")` ;
  `PickItemsIn(items: list[PickItemIn] ≤ 50)` ; `PickItemOut(id, product_id, product_name, unit, kind, quantity:
  str, rhythm)` ; `GET/PUT /crm/contracts/{id}/picks` et `GET/PUT /crm/projects/{id}/picks` (PUT remplace
  toute la liste, dans l'ordre reçu ; article archivé ou inconnu : 422 `unknown_product` ; 51 lignes : 422).
  `crm_picks.items_of(db, *, contract_id=None, project_id=None) -> list[CrmPickItem]`.

- [ ] **Étape 1 : écrire les tests qui échouent** — `test_a_contract_keeps_its_list_in_order`,
  `test_a_project_has_its_own_list`, `test_an_archived_product_is_refused`, `test_fifty_lines_at_most`,
  `test_another_company_cannot_read_or_write_the_list` (404), `test_picks_need_the_crm`.

```python
def test_a_contract_keeps_its_list_in_order(make_client) -> None:
    c = crm_company(make_client)
    contract = contract_for(c)
    bags, soap = new_product(c), new_product(c, name="Savon 5 l", unit="bidon")
    body = {"items": [{"product_id": soap, "quantity": "1", "rhythm": "month"},
                      {"product_id": bags, "quantity": "2"}]}
    assert c.put(f"/crm/contracts/{contract}/picks", json=body).status_code == 200
    got = c.get(f"/crm/contracts/{contract}/picks").json()
    assert [(i["product_name"], i["quantity"], i["rhythm"]) for i in got] == [
        ("Savon 5 l", "1.00", "month"), ("Sac poubelle 90 l", "2.00", "each")]
```

- [ ] **Étape 2 : les lancer, ils échouent.**  **Étape 3 : écrire.**  **Étape 4 : relancer, tout passe.**

- [ ] **Étape 5 : commit** — `git commit -m "crm : liste à emporter d'un contrat ou d'un chantier"`.

---

### Task 7: les lignes d'un passage, charger, rapporter, ajouter

**Fichiers :**
- Modifier : `apps/api/app/services/crm_picks.py`, `apps/api/app/routers/crm_picks.py`,
  `apps/api/app/schemas/crm_logistics.py`
- Test : `apps/api/tests/api/test_crm_pick_lines.py`

**Interfaces :**
- Consomme : `carrying_visits`, `storage_key`, `crm_stock.move`, `items_of`.
- Produit :
  - `@dataclass Line(product: CrmProduct, quantity: Decimal, sources: list[str], added_ids: list[uuid.UUID],
    missing_ids: list[uuid.UUID], notes: list[str], load: CrmPickLoad | None, returned: Decimal)` ;
  - `visit_lines(db, visits: Sequence[CrmVisit], today: date) -> dict[uuid.UUID, list[Line]]` : pour chaque
    passage non annulé, les lignes de § 7.2 de la conception, une ligne par article (quantités ajoutées,
    `sources` parmi `item`, `added`, `missing`), plus une ligne pour chaque chargement dont l'article n'est plus
    demandé (quantité = la quantité chargée) ; triées matériel d'abord, puis `storage_key`, puis nom. Le rythme
    se calcule sur tous les passages non annulés du contrat ou chantier de la semaine ISO ou du mois du passage
    (même hors de la liste demandée). Un manque ouvert (`loaded_visit_id` vide) va au premier passage
    `planned` de son contrat ou chantier dont le jour est ≥ `today` ; un manque soldé reste sur le passage qui
    l'a chargé.
  - `load(db, visit, product_id, *, user_id=None, agent_id=None) -> None` : la ligne doit exister (404
    `no_line` « Rien à charger pour cet article sur ce passage. ») ; déjà chargée : rien ; crée `CrmPickLoad`
    (quantité = celle de la ligne), un mouvement `loaded` (−) pour un produit, et `loaded_visit_id = visit.id`
    sur les manques ouverts de la ligne ; pas de commit.
  - `unload(db, visit, product_id) -> None` : supprime le chargement, le mouvement `loaded` de ce passage et de
    cet article (le stock revient), les retours de ce passage et de cet article (le stock repart), et rouvre
    les manques soldés par ce passage ; pas de commit.
  - `give_back(db, visit, product_id, quantity, user_id) -> None` : produit chargé seulement (409
    `not_loaded`), total rapporté ≤ quantité chargée (422 `too_much`) ; mouvement `returned` (+).
  - `ExtraIn(product_id, quantity: Quantity = Decimal(1), note: str | None ≤ 200)` ;
    `VisitPickOut(product_id, product_name, unit, kind, storage, quantity: str, sources, added_ids, notes,
    loaded_qty: str | None, loaded_by: str | None, returned_qty: str)` ;
  - Routes du bureau : `GET /crm/visits/{id}/picks` → `list[VisitPickOut]` ; `POST /crm/visits/{id}/picks`
    (`ExtraIn`, `added`, 30 au plus) ; `DELETE /crm/visits/{id}/picks/extras/{extra_id}` (une ligne `added`
    seulement) ; `POST` et `DELETE /crm/visits/{id}/picks/{product_id}/load` ; `POST
    /crm/visits/{id}/picks/{product_id}/return` (`{"quantity": …}`). Toutes rendent `list[VisitPickOut]`.
  - Permis au bureau : passage non annulé (409 `cancelled`) et `day ≥ aujourd'hui` (409 `past` « Ce passage
    est passé. ») pour ajouter, charger, décocher ; rapporter : passage d'aujourd'hui ou d'avant.

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
def test_the_list_follows_the_rhythm(make_client) -> None:
    c = crm_company(make_client)
    contract = contract_for(c)
    bags, soap = new_product(c, storage="A2"), new_product(c, name="Savon 5 l", unit="bidon", storage="A1")
    c.put(f"/crm/contracts/{contract}/picks", json={"items": [
        {"product_id": bags, "quantity": "2"}, {"product_id": soap, "quantity": "1", "rhythm": "week"}]})
    monday = next_monday()
    first = visit_on(c, f"/crm/contracts/{contract}/visits", monday)
    second = visit_on(c, f"/crm/contracts/{contract}/visits", monday + timedelta(days=2))
    assert names(c, first) == [("Savon 5 l", "1.00"), ("Sac poubelle 90 l", "2.00")]   # A1 avant A2
    assert names(c, second) == [("Sac poubelle 90 l", "2.00")]

def test_load_unload_reload_leaves_the_stock_right(make_client) -> None:
    ...  # stock 10 ; charger → 8 ; décocher → 10 ; recharger → 8 ; 1 seul mouvement loaded ; rapporter 1 → 9 ;
    ...  # décocher → 10 (retour défait aussi)

def test_equipment_is_listed_first_and_never_moves(make_client) -> None: ...
def test_a_list_changed_after_loading_keeps_the_loaded_line(make_client) -> None: ...  # point de vigilance 3
def test_an_added_line_and_its_removal(make_client) -> None: ...  # sources ["added"], suppression
def test_a_missing_goes_to_the_next_planned_visit_even_after_a_cancel(make_client, db) -> None: ...  # vigilance 4
def test_a_past_or_cancelled_visit_cannot_be_loaded(make_client) -> None: ...  # 409 past / cancelled
def test_another_company_sees_no_pick(make_client) -> None: ...
```

  Le manque se crée par la route de l'agent (tâche 9) ; ici, l'aide locale `missing(db, contract, product)`
  l'écrit directement en base (`CrmPickExtra(kind="missing", contract_id=…)`).

- [ ] **Étape 2 : les lancer, ils échouent.**  **Étape 3 : écrire.**  **Étape 4 : relancer, tout passe.**

- [ ] **Étape 5 : commit** — `git commit -m "crm : lignes à emporter d'un passage, chargement et retours"`.

---

### Task 8: les listes du jour, le stock avec le besoin, « Préparer les commandes »

**Fichiers :**
- Modifier : `apps/api/app/services/crm_picks.py`, `apps/api/app/services/crm_stock.py`,
  `apps/api/app/services/crm_orders.py`, les trois routeurs, `apps/api/app/schemas/crm_logistics.py`
- Tests : `apps/api/tests/api/test_crm_pick_days.py`, `apps/api/tests/api/test_crm_stock_list.py`

**Interfaces :**
- Consomme : `visit_lines`, `load`, `unload`, `on_order`, `stock_state`, `suggested_qty`.
- Produit :
  - `PickPartOut(visit_id, client_name, start_time, quantity: str)` ; `PickLineOut(product_id, name, unit, kind,
    storage, quantity: str, loaded: bool, parts: list[PickPartOut], missing: bool)` ;
    `PickListOut(agent_id: uuid | None, agent_name: str, visits: list[{id, start_time, client_name, title}],
    lines: list[PickLineOut], loaded: int, total: int)` ; `PickDayCountOut(day, to_load: int)` ;
    `PickDayOut(day, week: list[PickDayCountOut], lists: list[PickListOut])`.
  - `crm_picks.day_lists(db, day, today, agent_id: uuid | None = None) -> list[PickListOut]` : passages non
    annulés du jour, une liste par agent (nom), puis « Sans agent » ; une ligne par article (somme des passages
    de l'agent) ; `loaded` vrai quand toutes ses parts sont chargées ; listes sans ligne omises.
  - `crm_picks.needs(db, today) -> dict[uuid.UUID, Decimal]` : lignes non chargées des passages `planned` de
    `today` à `today + 6`.
  - Routes : `GET /crm/picks?day=&agent_id=` → `PickDayOut` (`week` : les 7 jours à partir d'aujourd'hui, nombre
    de lignes non chargées) ; `POST /crm/picks/load` (`DayLoadIn(day, agent_id: uuid | None, product_id, loaded:
    bool)`) charge ou décoche cet article sur tous les passages du jour de cet agent → `PickDayOut`.
  - `StockRowOut(product: ProductOut, need: str, on_order: str, state: StockState, suggested: str | None)` ;
    `StockOut(rows, articles: int, to_order: int, to_count: int)` ; `GET /crm/stock?filter=all|order|count|equipment|archived`
    (`suggested` seulement pour `to_order`).
  - `PreparedOut(orders: list[OrderOut], without_supplier: list[str])` ; `POST /crm/orders/prepare` : pour chaque
    fournisseur non archivé ayant des articles `to_order`, complète son brouillon le plus récent au dépôt ou en
    crée un (§ 6.3) ; ligne = référence, nom, unité, coût de l'article, quantité `suggested_qty` ; une ligne déjà
    présente pour l'article garde sa quantité ; `without_supplier` : noms des articles à commander sans
    fournisseur.

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
def test_two_agents_on_one_visit_share_its_lines(make_client) -> None:
    ...  # Karim et Lina sur le passage : deux listes avec les mêmes lignes ; Karim charge → loaded pour Lina aussi

def test_an_agents_day_adds_up_its_visits_and_loads_them_together(make_client) -> None:
    c = crm_company(make_client)
    karim = new_agent(c, "Karim")
    a, b = contract_for(c, "Résidence Les Pins"), contract_for(c, "Mairie")
    bags = new_product(c, stock_qty="10")
    for k in (a, b):
        c.put(f"/crm/contracts/{k}/picks", json={"items": [{"product_id": bags, "quantity": "2"}]})
        visit_on(c, f"/crm/contracts/{k}/visits", paris_today(), [karim])
    day = c.get(f"/crm/picks?day={paris_today()}").json()
    line = day["lists"][0]["lines"][0]
    assert (day["lists"][0]["agent_name"], line["quantity"], len(line["parts"])) == ("Karim", "4.00", 2)
    c.post("/crm/picks/load", json={"day": str(paris_today()), "agent_id": karim, "product_id": bags, "loaded": True})
    assert product(c, bags)["stock_qty"] == "6.00"

def test_stock_counts_the_need_of_seven_days_and_what_is_on_order(make_client) -> None:
    ...  # article stock 8, seuil 5 ; liste type 4 ; passage à J+2 et passage à J+8 :
    ...  # GET /crm/stock → need "4.00", on_order "0.00", state "to_order", suggested "1.00" (4 + 5 - 8) ;
    ...  # reorder_qty 24 → suggested "24.00" ; commande de 24 passée → on_order "24.00", state "ok", suggested None
```

  Puis : `test_prepare_makes_one_draft_per_supplier_and_never_twice` (deux appels : un seul brouillon, quantité
  gardée), `test_prepare_lists_products_without_supplier`, `test_a_list_without_lines_is_left_out`,
  `test_another_company_sees_no_day_list`.

- [ ] **Étape 2 : les lancer, ils échouent.**  **Étape 3 : écrire.**  **Étape 4 : relancer, tout passe.**

- [ ] **Étape 5 : commit** — `git commit -m "crm : listes du jour, besoin du stock et commandes préparées"`.

---

### Task 9: la page de l'agent (à emporter, « Il manque… »)

**Fichiers :**
- Modifier : `apps/api/app/services/crm_agent_link.py`, `apps/api/app/routers/agent_link.py`,
  `apps/api/app/schemas/crm_execution.py`
- Test : `apps/api/tests/api/test_crm_agent_picks.py`

**Interfaces :**
- Consomme : `day_lists(db, day, today, agent_id)`, `load`, `unload`, `_writable` (lot 2).
- Produit :
  - `AgentPickLineOut(product_id, name, unit, kind, storage, quantity: str, loaded: bool, clients: list[str],
    missing: bool)` (aucun prix) ; `AgentPickDayOut(day, lines: list[AgentPickLineOut])` ;
    `AgentPageOut.picks: list[AgentPickDayOut]` (aujourd'hui et demain, jours sans ligne compris).
  - `AgentMissingOut(id, product_name, unit, quantity: str, note, loaded: bool)` ; `AgentVisitOut.missing:
    list[AgentMissingOut]` (les manques signalés depuis ce passage), `can_report: bool` (= `can_note`).
  - `MissingIn(product_id, quantity: Quantity = Decimal(1), note: str | None ≤ 200)`.
  - Routes : `POST /agent/{token}/picks` (`AgentLoadIn(day, product_id, loaded: bool)`, `day` aujourd'hui ou
    demain sinon 409 `not_today`) → `list[AgentPickDayOut]` ; `POST /agent/{token}/visits/{id}/missing` →
    `AgentVisitOut` (crée `CrmPickExtra(kind="missing", contract_id|project_id du passage,
    reported_visit_id=id, agent_id)`) ; `DELETE /agent/{token}/visits/{id}/missing/{extra_id}` (le sien, pas
    encore chargé, sinon 409 `loaded` « Déjà chargé : il ne se retire plus. »).

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
def test_the_agent_sees_and_loads_today_and_tomorrow_without_any_price(make_client) -> None:
    c = crm_company(make_client)
    karim = new_agent(c, "Karim")
    token = agent_link(c, karim)
    contract = contract_for(c)
    bags = new_product(c, stock_qty="10", cost_cents=450, price_cents=900)
    c.put(f"/crm/contracts/{contract}/picks", json={"items": [{"product_id": bags, "quantity": "2"}]})
    visit_on(c, f"/crm/contracts/{contract}/visits", paris_today() + timedelta(days=1), [karim])
    page = public_client(make_client).get(f"/agent/{token}")
    assert [len(d["lines"]) for d in page.json()["picks"]] == [0, 1]
    assert not re.search(r"cost|price|supplier|cents", page.text)
    res = public_client(make_client).post(f"/agent/{token}/picks", json={
        "day": str(paris_today() + timedelta(days=1)), "product_id": bags, "loaded": True})
    assert res.json()[1]["lines"][0]["loaded"] is True
    assert product(c, bags)["stock_qty"] == "8.00"

def test_a_missing_reported_on_site_goes_to_the_next_visit(make_client) -> None:
    ...  # passage aujourd'hui, arrivé ; « Il manque » Savon ×4 → GET /crm/visits/{suivant}/picks a la ligne
    ...  # sources ["missing"] ; l'agent la retire → disparue ; une fois chargée → DELETE 409 loaded

def test_the_agent_cannot_load_the_day_after_tomorrow(make_client) -> None: ...  # 409 not_today
def test_an_agent_cannot_report_on_someone_elses_visit(make_client) -> None: ...  # 404
```

- [ ] **Étape 2 : les lancer, ils échouent.**  **Étape 3 : écrire.**  **Étape 4 : relancer** avec
  `tests/api/test_crm_agent_link.py` ; attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : à emporter et « Il manque » sur le téléphone de l'agent"`.

---

### Task 10: marge des chantiers, statistiques, « À traiter »

**Fichiers :**
- Modifier : `apps/api/app/services/crm_follow_up.py` (`project_figures`), `apps/api/app/services/crm_stats.py`
  (`_profitability`), `apps/api/app/schemas/crm_execution.py` (`ProjectFiguresOut.purchases_cents: int`),
  `apps/api/app/services/crm_dashboard.py`, `apps/api/app/schemas/crm.py` (`TodoOut.kind`),
  `apps/api/app/services/crm_projects.py` ou son routeur (`GET /crm/projects/{id}/orders` → `list[OrderOut]`)
- Tests : `apps/api/tests/api/test_crm_follow_up.py`, `apps/api/tests/api/test_crm_stats.py`,
  `apps/api/tests/api/test_crm_dashboard.py`

**Interfaces :**
- Consomme : `project_purchases`, `crm_stock` (états), `late` des commandes, manques ouverts.
- Produit : coût d'un chantier = coût des passages + `purchases_cents` (seulement quand le coût des passages est
  connu) ; mêmes règles dans la rentabilité des Statistiques ; `TodoOut.kind` +
  `"stock_to_order"`, `"stock_to_count"`, `"order_late"`, `"missing_without_visit"` :
  - `stock_to_order` (id = `org_id`) : « 3 articles à commander » / « Préparez les commandes en un clic. » →
    `/crm/stock?filtre=commander` ; au singulier « 1 article à commander » ;
  - `stock_to_count` : « 2 articles à compter » / « Leur quantité au dépôt est sous zéro. » →
    `/crm/stock?filtre=compter` ;
  - `order_late` (par commande) : « Commande BC-2026-0003 en retard » / « Hygiène Pro · attendue le
    18/12/2026 » → `/crm/commandes/{id}` ;
  - `missing_without_visit` (par manque ouvert sans passage `planned` ≥ aujourd'hui) : « Il manque Savon 5 l
    chez Résidence Les Pins » / « Aucun passage prévu. » → `/crm/contrats/{id}` ou `/crm/chantiers/{id}`.

- [ ] **Étape 1 : écrire les tests qui échouent** — `test_project_margin_counts_its_purchases` (passage pointé
  60 min à 2 000/h + commande reçue 10 000 → `cost_cents == 12000`, `purchases_cents == 10000`),
  `test_stats_profitability_counts_project_purchases`, `test_dashboard_lists_stock_orders_and_missing` (les
  quatre sortes, titres exacts ci-dessus), `test_project_orders_are_listed`.

- [ ] **Étape 2 : les lancer, ils échouent.**  **Étape 3 : écrire.**  **Étape 4 : relancer** les trois
  fichiers ; attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : achats des chantiers dans la marge et alertes du stock"`.

---

### Task 11: écran — types, aides, menu, page Stock

**Fichiers :**
- Créer : `apps/web/lib/logistics.ts`, `apps/web/lib/logistics.test.ts`, `apps/web/app/(app)/crm/stock/page.tsx`,
  `apps/web/components/crm/stock-forms.tsx`
- Modifier : `apps/web/lib/types.ts`, `apps/web/lib/modules.ts`, `apps/web/lib/modules.test.ts`,
  `apps/web/components/icon.tsx`, `apps/web/app/(app)/crm/equipe/page.tsx`, `apps/web/components/crm/team-forms.tsx`

**Interfaces :**
- Produit (`lib/logistics.ts`) : `quantityText(q: string, unit: string): string` (nombre à la française sans « ,00 »,
  puis l'unité telle quelle : « 2,5 bidon ») ; `MOVE_LABELS`, `ORDER_STATUS_LABELS`
  (« Brouillon », « Commandée », « Livrée en partie », « Livrée », « Annulée ») ; `orderStateLabel(o)` (« Livrée,
  reste non livré » quand `closed_short`) ; `expectedText(o, today)` (« dans 3 jours », « demain »,
  « aujourd'hui », « 2 jours de retard », « livrée ») ; `RHYTHM_LABELS` (« à chaque passage », « au 1er passage
  de la semaine », « au 1er passage du mois ») ; `STOCK_FILTERS` et `stockPath(filter)` (`filtre=commander`,
  `compter`, `materiel`, `archives` ↔ `order`, `count`, `equipment`, `archived` de l'API).
- Types : `CrmProduct` étendu ; `CrmSupplier`, `StockRow`, `StockList`, `StockMove`, `CrmOrder`, `CrmOrderLine`,
  `PickItem`, `VisitPick`, `PickDay`, `PickList`, `PickLine`, `AgentPickDay`, `AgentMissing`.
- Menu : « À emporter » (`/crm/a-emporter`, icône `pick`), « Stock » (`/crm/stock`, `stock`), « Commandes »
  (`/crm/commandes`, `orders`) entre Chantiers et Factures.
- Page Stock : trois chiffres (Articles, À commander, À compter), recherche, filtres, liste (nom, rangement, au
  dépôt, seuil, besoin 7 j, en commande, état), « Nouvel article », par article : Modifier, Compter, Mouvements,
  Corriger, Archiver ; « Faire l'inventaire » (fenêtre : articles dans l'ordre des rangements, une case chacun,
  « Enregistrer l'inventaire ») ; lien « Préparer les commandes » quand il y a des articles à commander.
- Équipe : l'onglet Produits disparaît ; `?onglet=produits` remplace l'adresse par `/crm/stock`.

- [ ] **Étape 1 : tests vitest qui échouent** — `logistics.test.ts` (`quantityText("2.50", "bidon") === "2,5
  bidon"`, `quantityText("12.00", "u") === "12 u"`, `expectedText` pour J+3, J+1, J, J−2, livrée,
  `orderStateLabel` clos court) ; `modules.test.ts` : l'ordre du menu du CRM.
- [ ] **Étape 2 : `pnpm test`, ils échouent.**
- [ ] **Étape 3 : écrire** aides, types, menu, icônes, page, formulaires.
- [ ] **Étape 4 : `pnpm test && pnpm lint && pnpm typecheck`** ; attendu : tout passe.
- [ ] **Étape 5 : commit** — `git commit -m "crm : page Stock et menu de la logistique"`.

---

### Task 12: écran — Commandes, fournisseurs, fiche d'une commande

**Fichiers :**
- Créer : `apps/web/app/(app)/crm/commandes/page.tsx`, `apps/web/app/(app)/crm/commandes/[id]/page.tsx`,
  `apps/web/components/crm/order-editor.tsx`, `apps/web/components/crm/order-actions.tsx`,
  `apps/web/components/crm/supplier-form.tsx`

**Interfaces :**
- Consomme : routes des tâches 4, 5, 8 ; `EmailWindow` (ou la fenêtre d'e-mail des factures, réutilisée telle
  quelle depuis `components/crm/invoice-actions.tsx`, exportée si besoin).
- Produit :
  - Liste : onglets « Commandes » et « Fournisseurs » (`?onglet=fournisseurs`) ; bandeau « N commandes en
    retard » ; filtres ; colonnes de § 6.3 ; « Nouvelle commande » (fenêtre : fournisseur, Dépôt ou chantier) →
    fiche ; « Préparer les commandes » → liste des brouillons faits et « Sans fournisseur : … ».
  - Fiche, brouillon : fournisseur, destination, adresse de livraison, date souhaitée, note, lignes (« Ajouter un
    article » reprend référence, unité et coût de l'article ; « Ligne libre »), total HT, « Enregistrer »,
    « Passer la commande », « Supprimer le brouillon ».
  - Fiche, passée : en-tête (numéro, fournisseur, destination, commandée le, attendue en rouge si en retard,
    lignes reçues, total), « Envoyer par e-mail » (PDF prêt), « Commandée autrement », « Tout reçu »,
    « Réception » (fenêtre : reste par ligne, « reçu aujourd'hui », case « Mettre à jour le coût de l'article
    (18,60 € → 19,20 €) » cochée quand le prix diffère), « Clore », « Annuler la commande », « Télécharger le PDF »,
    « Télécharger le Word », « Corriger » sur une ligne ; « Le bon de commande se prépare… » tant que
    `file_status === "making"`, « Refaire le bon de commande » en cas d'erreur.
- [ ] **Étape 1 : test vitest** de l'aide pure utilisée par la réception, `receiveAll(order)` (dans
  `lib/logistics.ts` : une entrée par ligne avec un reste, quantité = reste en texte).
- [ ] **Étape 2 : elle échoue.**  **Étape 3 : écrire les pages.**
- [ ] **Étape 4 : `pnpm test && pnpm lint && pnpm typecheck`** ; attendu : tout passe.
- [ ] **Étape 5 : commit** — `git commit -m "crm : écrans des commandes et des fournisseurs"`.

---

### Task 13: écran — À emporter, liste type, panneau du passage

**Fichiers :**
- Créer : `apps/web/app/(app)/crm/a-emporter/page.tsx`, `apps/web/components/crm/pick-items.tsx`,
  `apps/web/components/crm/visit-picks.tsx`
- Modifier : `apps/web/app/(app)/crm/contrats/[id]/page.tsx`, `apps/web/app/(app)/crm/chantiers/[id]/page.tsx`,
  `apps/web/components/crm/visit-panel.tsx`, `apps/web/components/crm/follow-up.tsx` (« dont achats »),
  `apps/web/lib/logistics.ts`

**Interfaces :**
- Produit :
  - `/crm/a-emporter` : 7 jours (« Aujourd'hui », puis « lun. 22 » …, nombre de lignes à charger), « Toute
    l'équipe » ou un agent (`?jour=&agent=`), une carte par liste (nom, passages, « 4 sur 9 chargés » et barre) ;
    ouverte : « Matériel » puis « Produits », chaque ligne (case, quantité, nom, rangement, « 2 pour Les Pins,
    1 pour Mairie », « manque signalé »), « Imprimer » (`window.print()`, styles `print:` qui masquent le menu).
  - `PickItemsCard({ contractId } | { projectId })` : « À emporter » sur contrat et chantier, lignes article +
    quantité + rythme, « Ajouter », « Reprendre la liste d'un autre contrat » (choix parmi contrats et chantiers,
    copie dans l'écran, puis « Enregistrer »).
  - `VisitPicks({ visitId, day })` dans le panneau du passage : lignes avec leur source (« liste du contrat »,
    « ajoutée », « manque signalé »), case « chargé », « Rapporté au dépôt », « Ajouter une ligne ».
  - Carte « Chantier » : « dont achats : 100,00 € » quand `purchases_cents > 0` ; ses commandes listées.
  - `lib/logistics.ts` : `partsText(parts)` (« 2 pour Les Pins, 1 pour Mairie »), `pickDayLabel(day, today)`.
- [ ] **Étape 1 : tests vitest** de `partsText` et `pickDayLabel`.  **Étape 2 : ils échouent.**
- [ ] **Étape 3 : écrire.**  **Étape 4 : `pnpm test && pnpm lint && pnpm typecheck`** ; tout passe.
- [ ] **Étape 5 : commit** — `git commit -m "crm : écrans à emporter et liste type"`.

---

### Task 14: écran — téléphone de l'agent et tableau de bord

**Fichiers :**
- Créer : `apps/web/components/crm/agent-picks.tsx`
- Modifier : `apps/web/app/(agent)/a/[token]/page.tsx`, `apps/web/components/crm/agent-visit.tsx`,
  `apps/web/app/(app)/crm/page.tsx` (`TODO_LABELS` : « À commander », « À compter », « Commande en retard »,
  « Manque »), `apps/web/lib/logistics.ts`

**Interfaces :**
- Produit : `AgentPicks({ token, days, onChange })` en haut de la page : « À emporter », bascule
  « Aujourd'hui » / « Demain », groupes Matériel puis Produits, une case par ligne ; sans réseau : « Pas de
  réseau : cochez à nouveau dans un instant. » ; sur chaque passage `can_report` : bouton « Il manque… »
  (fenêtre : article, quantité 1, note) et les lignes « Signalé : Savon 5 l × 4 » avec « Retirer » tant que non
  chargées.
- `lib/logistics.ts` : `groupPicks(lines)` → `{ equipment, products }` (ordre reçu gardé).
- [ ] **Étape 1 : test vitest** de `groupPicks`.  **Étape 2 : il échoue.**  **Étape 3 : écrire.**
- [ ] **Étape 4 : `pnpm test && pnpm lint && pnpm typecheck && pnpm build`** ; tout passe.
- [ ] **Étape 5 : commit** — `git commit -m "crm : à emporter sur le téléphone et alertes du tableau de bord"`.

---

### Task 15: documentation, parcours navigateur, vérifications finales

**Fichiers :**
- Modifier : `docs/12-decisions.md` (ADR-061), `docs/04-specifications-fonctionnelles.md` (US-7.15 à 7.18 :
  stock, commandes, à emporter, « Il manque »), `docs/06-modele-de-donnees.md` (section « Logistique (ADR-061,
  lot 4, migration 0041) »), `docs/10-roadmap-taches.md` (CRM-4 [x]), `docs/13-questions-ouvertes.md`
  (refacturer les consommables livrés au client ; factures fournisseurs ; stock par véhicule), `CLAUDE.md` § 6
  (« Module CRM, lot 4 fait (ADR-061) : … »), `apps/web/e2e/journey.cjs`, `apps/web/e2e/README.md`.

- [ ] **Étape 1 : parcours** — nouvelle partie « 16 quinquies » après la partie des factures :
  1. Stock → « Nouvel article » « Sac poubelle 90 l », rouleau, rangement A2, au dépôt 10, seuil 5, fournisseur
     créé depuis Commandes → Fournisseurs (« Hygiène Pro », e-mail, délai 3) ;
  2. contrat du parcours → carte « À emporter » : 3 sacs à chaque passage, « Enregistrer » ; un passage
     aujourd'hui pour Karim (déjà créé par la partie du lot 2, sinon le créer) ;
  3. téléphone de Karim (contexte neuf) : « À emporter », coche « Sac poubelle 90 l » ; la page ne contient ni
     `€` ni « Hygiène » ; « Il manque… » sur son passage (après « J'arrive ») : Savon 5 l × 2 ;
  4. Stock : « 7 » au dépôt ; « À commander » ; Commandes → « Préparer les commandes » → brouillon Hygiène Pro →
     « Passer la commande » → `BC-{année}-0001` ; attendre le PDF ; « Envoyer par e-mail » (À = l'e-mail du
     fournisseur) → « Envoyée » ; « Réception » 5 → « Livrée en partie » ; « Tout reçu » → « Livrée » ; Stock
     remonte ;
  5. À emporter du jour : la liste de Karim « 1 sur 1 chargés ».
- [ ] **Étape 2 : lancer le parcours** (services de `apps/web/e2e/README.md`) ; attendu : il va jusqu'au bout ;
  mettre à jour le décompte des erreurs de console dans le README.
- [ ] **Étape 3 : vérifications** — `cd apps/api && uv run ruff check . && uv run black --check . && uv run mypy app
  && uv run pytest -q` ; `cd apps/web && pnpm test && pnpm lint && pnpm typecheck && pnpm format:check && pnpm
  build` ; attendu : tout passe.
- [ ] **Étape 4 : commit** — `git commit -m "crm : ADR-061, US-7.15 à 7.18, parcours navigateur"`.
