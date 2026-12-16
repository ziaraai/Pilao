# Module CRM, lot 2 (Exécution) — plan

> **Pour l'exécution :** utiliser superpowers:subagent-driven-development ou superpowers:executing-plans,
> tâche par tâche. Les cases `- [ ]` servent au suivi.

**But :** ajouter au CRM l'équipe (agents, produits), le rythme des contrats et leurs passages créés à l'avance,
les chantiers, le planning (« Aujourd'hui », « Semaine »), la page de l'agent sans connexion (pointage, note,
produits) et la marge réelle.

**Architecture :** de nouvelles tables `crm_*` sous `org_id` (migration `0039`), des règles pures dans
`app/domain/crm_schedule.py` (jours fériés, dates d'une plage, état d'un passage, heures et marge), des services
par sujet (`crm_team`, `crm_visits`, `crm_projects`, `crm_agent_link`, `crm_follow_up`), des routes `/crm/...`
gardées par `require_module("crm")` et des routes publiques `/agent/{jeton}/...` qui cloisonnent la session sur
l'entreprise de l'agent. Une tâche planifiée crée chaque nuit les passages des 8 semaines à venir. Côté écran :
pages `app/(app)/crm/planning`, `chantiers`, `equipe`, cartes sur la fiche contrat, et une page hors du cadre
`app/(agent)/a/[token]`.

**Technique :** FastAPI, SQLAlchemy 2, Alembic, Pydantic v2, RQ (cron), PostgreSQL ; Next.js (App Router),
Tailwind, vitest ; Playwright pour le parcours.

**Conception :** `docs/superpowers/specs/2026-12-16-module-crm-lot2-execution-design.md`

## Règles communes (valent pour chaque tâche)

- Code, tables et API en anglais ; textes de l'écran, messages d'erreur et documentation en français.
- Toute table métier porte `org_id` (`OrgScoped`) ; toute requête passe par la session cloisonnée (`ScopedDb`, ou
  `scope_session` pour la page de l'agent). Chaque route a un test qui prouve qu'une autre entreprise ne voit
  rien (404 ou liste vide).
- Pointages en UTC en base ; le jour (`day`) et l'heure (`start_time`) d'un passage sont ceux de Paris
  (`app.services.documents.PARIS`).
- Valeurs fixées par la conception : **8** semaines de passages à l'avance ; « en retard » après **15** minutes ;
  page de l'agent : aujourd'hui + **6** jours ; « À traiter » : passages non pointés des **7** derniers jours et
  passages sans agent des **7** prochains jours ; limites **14** plages par contrat, **10** agents par passage,
  **30** lignes de produits par passage, **500** agents et **500** produits par entreprise ; durée d'un passage
  entre **15** et **1440** minutes ; « toutes les N semaines » entre **1** et **52**.
- Jamais de géolocalisation ; jamais un prix, un coût ou une marge dans les réponses `/agent/...`.
- Une seule migration : `0039` (`down_revision = "0038"`).
- Aucun appel d'IA, aucun crédit dépensé.
- Python : `ruff`, `black`, `mypy` strict sur `app/`. Front : `eslint`, `prettier`, `strict`.
- Rien n'est poussé sans le « go » de l'utilisateur : un envoi met app.pilao.pro à jour.
- Commandes : `cd apps/api && uv run pytest <fichier> -q` ; `cd apps/web && pnpm test`.

## Points de vigilance (à tester, la conception ne les nomme pas)

1. **Changement d'heure.** Un passage à 07:00 à Paris est « en retard » à 07:16 heure de Paris, en hiver comme en
   été (la comparaison se fait en heure de Paris, pas en UTC) — tâche 2.
2. **Rythme changé après coup.** Les passages déplacés à la main ou pointés restent ; seuls les passages futurs
   intacts sont retirés puis recréés — tâche 4.
3. **Lien d'une entreprise suspendue ou sans CRM.** Même réponse 404 qu'un lien coupé, sans rien révéler — tâche 7.
4. **Pointer le passage d'un autre.** Un agent qui envoie l'identifiant d'un passage où il n'est pas affecté (ou
   d'une autre entreprise) reçoit 404 — tâche 7.
5. **Fin de contrat dans la fenêtre.** Sans reconduction tacite, aucun passage après `ends_on` ; avec, la création
   continue — tâche 4.

---

### Task 1: les tables du lot 2, la migration 0039 et le menu du CRM

**Fichiers :**
- Créer : `apps/api/app/db/models/crm_execution.py` (exporté dans `app/db/models/__init__.py`)
- Modifier : `apps/api/app/db/models/crm.py` (contrat), `apps/api/app/modules.py`
- Créer : `apps/api/alembic/versions/0039_crm_execution.py`
- Tests : `apps/api/tests/domain/test_modules.py`, `apps/api/tests/db/test_migrations.py` (existant)

**Interfaces :**
- Produit : modèles `CrmAgent`, `CrmProduct`, `CrmSlot`, `CrmProject`, `CrmVisit`, `CrmVisitAgent`, `CrmUsage` ;
  `CrmContract.every_weeks`, `CrmContract.holidays` ; `BY_KEY["crm"].nav == ("Tableau de bord", "Planning",
  "Clients", "Devis", "Contrats", "Chantiers", "Équipe")`.

- [ ] **Étape 1 : écrire le test qui échoue**

```python
# tests/domain/test_modules.py
def test_the_crm_menu_has_the_execution_pages() -> None:
    assert BY_KEY["crm"].nav == (
        "Tableau de bord", "Planning", "Clients", "Devis", "Contrats", "Chantiers", "Équipe"
    )
```

- [ ] **Étape 2 : le lancer, il échoue** — `uv run pytest tests/domain/test_modules.py -q` ; attendu : échec sur
  `nav`.

- [ ] **Étape 3 : écrire les modèles, la migration et le menu**

- `modules.py` : `nav` ci-dessus ; `contents` reçoit « l'équipe, le planning des passages et les chantiers » et
  « le pointage des heures depuis le téléphone des agents » ; la description devient « Clients, devis, contrats,
  planning et chantiers : la gestion de tous les jours. ».
- Tables (toutes `IdMixin, TimestampMixin, OrgScoped`) :
  - `crm_agents` : `name` text not null ; `phone`, `qualification` text ; `hourly_cost_cents` int, contrainte
    `> 0` ; `archived_at` timestamptz ; `link_token_hash` text, unique ; `link_created_at` timestamptz.
  - `crm_products` : `name` not null ; `unit` not null ; `cost_cents` int not null défaut 0, contrainte `≥ 0` ;
    `archived_at`.
  - `crm_slots` : `contract_id` → `crm_contracts` `CASCADE` (index) ; `weekday` int, contrainte 0–6 ;
    `start_time` time not null ; `duration_minutes` int, contrainte 15–1440 ; `agent_ids` `ARRAY(UUID)` not null
    défaut `{}` ; `position` int not null.
  - `crm_projects` : `client_id` → `crm_clients` `RESTRICT` (index) ; `site_id` → `crm_sites` `SET NULL` ;
    `title` not null ; `quote_id` → `quotes` `SET NULL`, unique quand non nul (index partiel) ; `status` text
    not null défaut `planned`, contrainte `planned`/`in_progress`/`done`/`cancelled` ; `notes` ; `created_by`.
  - `crm_visits` : `contract_id` → `crm_contracts` `CASCADE` et `project_id` → `crm_projects` `CASCADE`, contrainte
    « un seul des deux » ; `day` date not null (index avec `org_id`) ; `start_time` time not null ;
    `duration_minutes` int, contrainte 15–1440 ; `status` text not null défaut `planned`, contrainte
    `planned`/`done`/`cancelled` ; `slot_id` → `crm_slots` `SET NULL` ; `slot_date` date ; unique
    (`slot_id`, `slot_date`) quand `slot_id` n'est pas nul ; `edited` bool not null défaut false ;
    `office_note`, `agent_note` text.
  - `crm_visit_agents` : `visit_id` `CASCADE` (index) ; `agent_id` → `crm_agents` `RESTRICT` (index) ; unique
    (`visit_id`, `agent_id`) ; `arrived_at`, `left_at` timestamptz ; `corrected` bool not null défaut false.
  - `crm_usages` : `visit_id` `CASCADE` (index) ; `product_id` → `crm_products` `RESTRICT` ; `quantity`
    numeric(10, 2), contrainte `> 0` ; `agent_id` → `crm_agents` `SET NULL`.
  - `crm_contracts` : `every_weeks` int not null défaut 1, contrainte 1–52 ; `holidays` text not null défaut
    `skip`, contrainte `skip`/`keep`.
- `downgrade` supprime le tout dans l'ordre inverse.

- [ ] **Étape 4 : relancer** — `uv run pytest tests/domain/test_modules.py tests/db/test_migrations.py tests/api/test_crm_module.py -q` ; attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : tables de l'exécution et migration 0039"`.

---

### Task 2: les règles du planning (fonctions pures)

**Fichiers :**
- Créer : `apps/api/app/domain/crm_schedule.py`
- Test : `apps/api/tests/domain/test_crm_schedule.py`

**Interfaces :**
- Produit :
  - `french_holidays(year: int) -> frozenset[date]` ;
  - `last_planned_day(ends_on: date | None, tacit_renewal: bool) -> date | None` (None = sans fin) ;
  - `slot_dates(*, weekday: int, every_weeks: int, starts_on: date, last_day: date | None, window_start: date,
    window_end: date, skip_holidays: bool) -> list[date]` ;
  - `VisitState = Literal["upcoming", "in_progress", "done", "late", "cancelled"]` ;
  - `visit_state(status: str, day: date, start: time, clocks: Sequence[tuple[datetime | None, datetime | None]],
    now: datetime) -> VisitState` ;
  - `worked_minutes(arrived: datetime | None, left: datetime | None) -> int` ;
  - `monthly_planned_minutes(slots: Sequence[tuple[int, int]], every_weeks: int) -> int` (durée, nombre
    d'agents) ;
  - `period_revenue_cents(annual_price_cents: int, days: int) -> int` ;
  - `margin_bp(revenue_cents: int, cost_cents: int) -> int | None`.

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
def test_french_holidays_2027() -> None:
    h = french_holidays(2027)
    assert len(h) == 11
    assert {date(2027, 3, 29), date(2027, 5, 6), date(2027, 5, 17)} <= h  # Pâques, Ascension, Pentecôte
    assert {date(2027, 1, 1), date(2027, 7, 14), date(2027, 12, 25)} <= h

def test_slot_dates_every_two_weeks_from_the_start_week() -> None:
    days = slot_dates(weekday=1, every_weeks=2, starts_on=date(2027, 1, 4), last_day=None,
                      window_start=date(2027, 1, 1), window_end=date(2027, 2, 1), skip_holidays=True)
    assert days == [date(2027, 1, 5), date(2027, 1, 19)]

def test_slot_dates_stop_at_the_last_day_and_skip_holidays() -> None:
    days = slot_dates(weekday=0, every_weeks=1, starts_on=date(2027, 3, 1), last_day=date(2027, 4, 5),
                      window_start=date(2027, 3, 20), window_end=date(2027, 5, 1), skip_holidays=True)
    assert days == [date(2027, 3, 22), date(2027, 4, 5)]  # 29/03 lundi de Pâques sauté
    kept = slot_dates(weekday=0, every_weeks=1, starts_on=date(2027, 3, 1), last_day=None,
                      window_start=date(2027, 3, 29), window_end=date(2027, 3, 29), skip_holidays=False)
    assert kept == [date(2027, 3, 29)]

def test_last_planned_day() -> None:
    assert last_planned_day(date(2027, 6, 30), False) == date(2027, 6, 30)
    assert last_planned_day(date(2027, 6, 30), True) is None
    assert last_planned_day(None, False) is None

def test_late_is_read_in_paris_time_winter_and_summer() -> None:
    winter = datetime(2027, 1, 12, 6, 16, tzinfo=UTC)  # 07:16 à Paris
    summer = datetime(2027, 7, 12, 5, 16, tzinfo=UTC)  # 07:16 à Paris
    assert visit_state("planned", date(2027, 1, 12), time(7), [(None, None)], winter) == "late"
    assert visit_state("planned", date(2027, 7, 12), time(7), [(None, None)], summer) == "late"
    early = datetime(2027, 7, 12, 5, 14, tzinfo=UTC)
    assert visit_state("planned", date(2027, 7, 12), time(7), [(None, None)], early) == "upcoming"

def test_visit_states() -> None:
    now = datetime(2027, 1, 12, 9, tzinfo=UTC)
    t = datetime(2027, 1, 12, 6, tzinfo=UTC)
    assert visit_state("cancelled", date(2027, 1, 12), time(7), [], now) == "cancelled"
    assert visit_state("done", date(2027, 1, 12), time(7), [], now) == "done"
    assert visit_state("planned", date(2027, 1, 12), time(7), [(t, None), (None, None)], now) == "in_progress"
    assert visit_state("planned", date(2027, 1, 13), time(7), [], now) == "upcoming"

def test_hours_and_margin() -> None:
    a = datetime(2027, 1, 12, 6, tzinfo=UTC)
    assert worked_minutes(a, a + timedelta(minutes=125)) == 125
    assert worked_minutes(a, None) == 0
    assert monthly_planned_minutes([(120, 2), (60, 0)], 1) == 1300  # (240 + 60) × 52 ÷ 12
    assert monthly_planned_minutes([(120, 1)], 2) == 260
    assert period_revenue_cents(365_000, 30) == 30_000
    assert margin_bp(10_000, 7_500) == 2500
    assert margin_bp(0, 100) is None
```

- [ ] **Étape 2 : les lancer, ils échouent** — `uv run pytest tests/domain/test_crm_schedule.py -q` ; attendu :
  `ModuleNotFoundError`.

- [ ] **Étape 3 : écrire `app/domain/crm_schedule.py`**

- Pâques par l'algorithme de Meeus (grégorien). Jours fériés : 1/1, lundi de Pâques (+1), 1/5, 8/5, Ascension
  (+39), lundi de Pentecôte (+50), 14/7, 15/8, 1/11, 11/11, 25/12.
- `slot_dates` : une date `d` du jour `weekday` entre `max(window_start, starts_on)` et
  `min(window_end, last_day)` est retenue si `((lundi(d) − lundi(starts_on)).days ÷ 7) % every_weeks == 0`, et,
  avec `skip_holidays`, si elle n'est pas fériée.
- `visit_state` : `cancelled` / `done` d'après `status` ; sinon `in_progress` si une arrivée existe et qu'au
  moins un départ manque ; sinon `late` si aucune arrivée et `now` (converti en heure de Paris) dépasse
  `day + start + 15 min` ; sinon `upcoming`. Un passage `planned` dont tous les agents sont partis vaut `done`.
- `monthly_planned_minutes` : `round(Σ durée × max(agents, 1) × 52 ÷ 12 ÷ every_weeks)`.
- `margin_bp` : `None` si le chiffre d'affaires est ≤ 0, sinon `round((ca − coût) × 10000 ÷ ca)`.

- [ ] **Étape 4 : relancer** — attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : règles du planning"`.

---

### Task 3: l'équipe (agents, lien de l'agent) et les produits — API

**Fichiers :**
- Créer : `apps/api/app/schemas/crm_execution.py`, `apps/api/app/services/crm_team.py`,
  `apps/api/app/routers/crm_team.py` ; modifier `apps/api/app/main.py`
- Tests : `apps/api/tests/api/test_crm_team.py` ; aides ajoutées à `apps/api/tests/api/crm_helpers.py`

**Interfaces :**
- Consomme : `crm_company`, `new_client` (lot 1).
- Produit :
  - `AgentIn(name: str, phone: str | None, qualification: str | None, hourly_cost_cents: int | None)` ;
    `AgentOut(id, name, phone, qualification, hourly_cost_cents, archived, has_link, link_created_at)` ;
    `AgentLinkOut(url: str)` ;
  - `ProductIn(name, unit, cost_cents)` ; `ProductOut(id, name, unit, cost_cents, archived)` ;
  - routes : `GET/POST /crm/agents` (`?archived=true` pour les archivés), `PUT/DELETE /crm/agents/{id}`
    (DELETE = archiver), `POST /crm/agents/{id}/link` → `AgentLinkOut` (201), `DELETE /crm/agents/{id}/link`
    (204) ; `GET/POST /crm/products`, `PUT/DELETE /crm/products/{id}` ;
  - service : `agent_url(token: str) -> str` (`{app_base_url}/a/{token}`) ; `archive_agent(db, agent, today)`
    (coupe le lien, retire l'agent des plages et des passages futurs non pointés) ;
  - aides de test : `new_agent(c, name, **fields) -> str`, `agent_link(c, agent_id) -> str` (le jeton, lu dans
    l'URL renvoyée).

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
def test_agents_are_listed_edited_and_archived(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    a = new_agent(c, "Karim Benali", phone="06 12 34 56 78", qualification="Agent de service")
    res = c.put(f"/crm/agents/{a}", json={"name": "Karim Benali", "hourly_cost_cents": 2300})
    assert res.status_code == 200 and res.json()["hourly_cost_cents"] == 2300
    assert c.delete(f"/crm/agents/{a}").status_code == 204
    assert c.get("/crm/agents").json() == []
    assert c.get("/crm/agents", params={"archived": "true"}).json()[0]["archived"] is True

def test_the_link_is_shown_once_and_replaced(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    a = new_agent(c, "Karim Benali")
    first = c.post(f"/crm/agents/{a}/link").json()["url"]
    assert "/a/" in first and c.get("/crm/agents").json()[0]["has_link"] is True
    assert "url" not in c.get("/crm/agents").json()[0]
    second = c.post(f"/crm/agents/{a}/link").json()["url"]
    assert second != first
    row = db.scalars(select(CrmAgent)).one()
    assert row.link_token_hash == hash_token(second.rsplit("/", 1)[1])
    assert c.delete(f"/crm/agents/{a}/link").status_code == 204
    assert c.get("/crm/agents").json()[0]["has_link"] is False

def test_products(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    p = c.post("/crm/products", json={"name": "Détergent", "unit": "litre", "cost_cents": 450})
    assert p.status_code == 201
    assert c.post("/crm/products", json={"name": "X", "unit": "l", "cost_cents": -1}).status_code == 422
    assert c.delete(f"/crm/products/{p.json()['id']}").status_code == 204
    assert c.get("/crm/products").json() == []

def test_the_team_stays_in_its_company(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    a = new_agent(c, "Karim Benali")
    c2 = crm_company(make_client, outbox, db, n=2)
    assert c2.get("/crm/agents").json() == []
    assert c2.put(f"/crm/agents/{a}", json={"name": "X"}).status_code == 404
    assert c2.post(f"/crm/agents/{a}/link").status_code == 404

def test_the_team_needs_the_crm(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db, modules=("veille",))
    assert c.get("/crm/agents").json()["error"]["code"] == "module_disabled"
```

- [ ] **Étape 2 : les lancer, ils échouent** — `uv run pytest tests/api/test_crm_team.py -q` ; attendu : 404 sur
  les routes.

- [ ] **Étape 3 : écrire schémas, service et routes**

- Champs texte nettoyés (`strip`, vide → `None`) ; `name` 1–120 caractères ; `hourly_cost_cents` 1–100 000 ;
  `cost_cents` 0–100 000 000 ; `unit` 1–30.
- 500 agents ou 500 produits non archivés au plus : au-delà, 422 `team_full` « 500 agents au plus. » /
  `products_full` « 500 produits au plus. ».
- `POST /crm/agents/{id}/link` : `new_token()`, on garde `hash_token(token)` et `link_created_at` ; refusé (409
  `agent_archived`) pour un agent archivé.
- Chaque modification passe par le journal d'audit comme au lot 1 (`crm.agent_created`, `crm.agent_link`, …).

- [ ] **Étape 4 : relancer** — attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : équipe, lien de l'agent et produits (API)"`.

---

### Task 4: le rythme des contrats et la création des passages

**Fichiers :**
- Créer : `apps/api/app/services/crm_visits.py` (partie « création »), `apps/api/app/routers/crm_planning.py`
- Modifier : `apps/api/app/services/crm_contracts.py` (changement d'état ou de dates), `apps/api/app/schemas/crm.py`
  (`ContractOut.every_weeks`, `holidays`), `apps/api/app/workers/jobs.py`, `apps/api/app/workers/cron.py`
- Test : `apps/api/tests/api/test_crm_schedule.py`

**Interfaces :**
- Consomme : `slot_dates`, `last_planned_day`, `french_holidays` (tâche 2) ; modèles (tâche 1) ; `new_agent`
  (tâche 3) ; `new_contract` et `contract_body` du lot 1 (`tests/api/test_crm_contracts.py`).
- Produit :
  - `SlotIn(weekday: int, start_time: time, duration_minutes: int, agent_ids: list[uuid.UUID])` ;
    `ScheduleIn(every_weeks: int = 1, holidays: Literal["skip", "keep"] = "skip", slots: list[SlotIn])` ;
    `ScheduleOut(every_weeks, holidays, slots: list[SlotOut], planned_minutes_per_month: int)` ;
  - routes : `GET/PUT /crm/contracts/{id}/schedule` ; `POST /crm/contracts/{id}/visits` (`VisitIn`, passage
    ponctuel) ;
  - service : `WINDOW_WEEKS = 8` ; `generate(db, contract, today) -> int` (passages créés) ;
    `clear_future(db, contract, today) -> int` (passages retirés) ; `plan_all(db, today) -> int` (toutes les
    entreprises qui ont le CRM, session non cloisonnée) ; `VisitIn(day: date, start_time: time,
    duration_minutes: int, agent_ids: list[uuid.UUID], office_note: str | None)` ;
  - tâche : `plan_visits_job()` enregistrée chaque nuit à `35 0 * * *`.

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
def test_a_schedule_makes_eight_weeks_of_visits(make_client, outbox, db) -> None:
    c = crm_company(make_client, outbox, db)
    karim = new_agent(c, "Karim Benali")
    contract = new_contract(c, new_client(c, "Syndic Les Tilleuls"), starts_on=str(paris_today()))
    body = {"every_weeks": 1, "holidays": "keep", "slots": [
        {"weekday": 0, "start_time": "07:00", "duration_minutes": 120, "agent_ids": [karim]},
        {"weekday": 3, "start_time": "07:00", "duration_minutes": 120, "agent_ids": [karim]}]}
    res = c.put(f"/crm/contracts/{contract['id']}/schedule", json=body)
    assert res.status_code == 200 and res.json()["planned_minutes_per_month"] == 1040
    visits = db.scalars(select(CrmVisit)).all()
    assert 15 <= len(visits) <= 17  # 2 par semaine sur 8 semaines, selon le jour d'aujourd'hui
    assert all(v.day >= paris_today() for v in visits)

def test_generation_is_idempotent_and_runs_every_night(make_client, outbox, db) -> None:
    ...  # même rythme ; plan_all(db, paris_today()) deux fois → aucun passage de plus ;
    ...  # plan_all(db, paris_today() + timedelta(days=7)) → une semaine de plus seulement

def test_a_new_schedule_keeps_moved_and_clocked_visits(make_client, outbox, db) -> None:
    ...  # un passage marqué edited=True et un passage avec arrived_at restent ;
    ...  # les autres passages futurs du rythme précédent disparaissent ; le nouveau rythme est créé

def test_no_visit_after_the_end_unless_tacit_renewal(make_client, outbox, db) -> None:
    ...  # ends_on = aujourd'hui + 10 jours, tacit_renewal False → aucun passage après ends_on ;
    ...  # tacit_renewal True → passages sur les 8 semaines

def test_pausing_removes_future_visits_and_active_brings_them_back(make_client, outbox, db) -> None:
    ...  # PUT /crm/contracts/{id} status paused → passages futurs intacts retirés ; active → recréés

def test_holidays_are_skipped_by_default(make_client, outbox, db) -> None:
    ...  # generate avec today fixé au 2027-03-22, plage du lundi : pas de passage le 2027-03-29

def test_schedule_limits_and_foreign_agents(make_client, outbox, db) -> None:
    ...  # 15 plages → 422 ; duration 10 → 422 ; every_weeks 53 → 422 ;
    ...  # agent d'une autre entreprise ou archivé → 422 « Agent inconnu. »

def test_a_one_off_visit(make_client, outbox, db) -> None:
    ...  # POST /crm/contracts/{id}/visits → 201, passage sans slot_id, edited False

def test_the_schedule_stays_in_its_company(make_client, outbox, db) -> None:
    ...  # c2 : GET/PUT schedule et POST visits sur le contrat de c → 404
```

Chaque `...` est un test complet à écrire avec les mêmes aides ; les valeurs sont celles du commentaire.

- [ ] **Étape 2 : les lancer, ils échouent** — `uv run pytest tests/api/test_crm_schedule.py -q`.

- [ ] **Étape 3 : écrire la création des passages**

- `PUT schedule` remplace les plages (positions dans l'ordre reçu), écrit `every_weeks` et `holidays`, puis
  `clear_future` et `generate`.
- `generate` : fenêtre `[today, today + 8 semaines − 1 jour]` ; rien si le contrat n'est pas `active` ; pour
  chaque plage, `slot_dates(...)` avec `last_day = last_planned_day(ends_on, tacit_renewal)` ; un passage par date
  absente (`slot_id`, `slot_date`), avec `day = slot_date`, l'heure, la durée et les agents de la plage (agents
  non archivés seulement).
- `clear_future` : supprime les passages du contrat avec `day >= today`, `slot_id` non nul, `edited` faux, état
  `planned` et aucun pointage.
- `update_contract` : si l'état passe à `paused`/`stopped` → `clear_future` ; s'il passe à `active`, ou si
  `starts_on`/`ends_on`/`tacit_renewal` changent → `clear_future` puis `generate`.
- `plan_all` : pour chaque contrat `active` qui a des plages, d'une entreprise qui a le CRM et n'est pas
  suspendue, `scope_session` sur son entreprise puis `generate` ; `unscope_session` à la fin ; un commit par
  entreprise.
- `plan_visits_job` dans `jobs.py`, enregistrée dans `cron.py` avec le commentaire « 01:35 à Paris en hiver ».

- [ ] **Étape 4 : relancer** — `uv run pytest tests/api/test_crm_schedule.py tests/api/test_crm_contracts.py -q` ;
  attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : rythme des contrats et passages créés à l'avance"`.

---

### Task 5: les chantiers — API

**Fichiers :**
- Créer : `apps/api/app/services/crm_projects.py`, `apps/api/app/routers/crm_projects.py`
- Test : `apps/api/tests/api/test_crm_projects.py`

**Interfaces :**
- Consomme : `add_visit` de `crm_visits` (tâche 4, qu'il faut généraliser : `add_visit(db, *, contract=None,
  project=None, data: VisitIn) -> CrmVisit`) ; devis du lot 1 (`new_quote`, `stage` dans
  `tests/api/test_crm_quotes.py`).
- Produit :
  - `ProjectIn(client_id, site_id: uuid | None, title, notes: str | None)` ;
    `ProjectOut(id, client_id, client_name, site_id, site_name, title, notes, status, quote_id, next_day: date |
    None, worked_minutes: int, visits: list[VisitOut])` ; `ProjectsOut(items: list[ProjectOut])` ;
  - routes : `GET /crm/projects?status=planned|in_progress|done|cancelled&client_id=` ; `POST /crm/projects` ;
    `GET/PUT /crm/projects/{id}` ; `POST /crm/projects/{id}/visits` ; `POST /crm/projects/{id}/finish` ;
    `POST /crm/projects/{id}/cancel` ; `POST /crm/quotes/{id}/project` (201 nouveau, 200 existant) ;
  - `VisitOut` (défini ici, complété tâche 6) : `id, day, start_time, duration_minutes, status, state,
    contract_id, project_id, client_name, title, address, agents: list[VisitAgentOut], office_note, agent_note,
    edited, worked_minutes` ; `VisitAgentOut(agent_id, name, arrived_at, left_at, corrected)`.

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
def test_a_project_from_an_accepted_quote(make_client, outbox, db, queue, converter) -> None:
    c = crm_company(make_client, outbox, db)
    client = new_client(c, "Syndic Les Tilleuls")
    quote = new_quote(c, client, lump(90000, label="Remise en état après travaux"))
    res = c.post(f"/crm/quotes/{quote['id']}/project")
    assert res.status_code == 409 and res.json()["error"]["code"] == "not_accepted"
    stage(c, quote["id"], "accepted")
    first = c.post(f"/crm/quotes/{quote['id']}/project")
    assert first.status_code == 201 and first.json()["client_name"] == "Syndic Les Tilleuls"
    assert first.json()["title"] == quote["title"] and first.json()["status"] == "planned"
    again = c.post(f"/crm/quotes/{quote['id']}/project")
    assert again.status_code == 200 and again.json()["id"] == first.json()["id"]

def test_project_dates_and_finish(make_client, outbox, db) -> None:
    ...  # deux dates ajoutées (POST visits) → next_day = la plus proche ; finish → status done et les passages
    ...  # encore prévus passent à cancelled

def test_projects_list_filters(make_client, outbox, db) -> None:
    ...  # un chantier planned et un done : ?status=done → 1 ; sans filtre → 2

def test_projects_stay_in_their_company(make_client, outbox, db) -> None:
    ...  # c2 : GET, PUT, POST visits, finish sur le chantier de c → 404 ; liste vide ;
    ...  # POST /crm/projects avec le client de c → 404
```

- [ ] **Étape 2 : les lancer, ils échouent** — `uv run pytest tests/api/test_crm_projects.py -q`.

- [ ] **Étape 3 : écrire le service et les routes**

- Client archivé : 409 `client_archived` comme pour les devis ; adresse d'un autre client : 422.
- Depuis un devis : seul un devis `accepted` (sinon 409 `not_accepted` « Le devis doit être accepté. ») ; le
  client est celui du devis (ou `ensure_bid_client` pour un devis de dossier) ; l'objet est `quote.title` ou
  l'objet du dossier.
- `finish` : `status = done`, passages `planned` → `cancelled` ; `cancel` : `status = cancelled`, même effet.
- `ProjectOut.worked_minutes` : somme des `worked_minutes` de ses pointages.

- [ ] **Étape 4 : relancer** — attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : chantiers (API)"`.

---

### Task 6: le planning — API des passages

**Fichiers :**
- Modifier : `apps/api/app/services/crm_visits.py`, `apps/api/app/routers/crm_planning.py`,
  `apps/api/app/schemas/crm_execution.py`
- Test : `apps/api/tests/api/test_crm_visits.py`

**Interfaces :**
- Consomme : `visit_state`, `worked_minutes` (tâche 2) ; `VisitOut` (tâche 5).
- Produit :
  - `GET /crm/visits?from=YYYY-MM-DD&to=YYYY-MM-DD&agent_id=` → `list[VisitOut]` (au plus 62 jours, sinon 422),
    triés par jour puis heure ;
  - `GET /crm/visits/today` → `TodayOut(day, visits: list[VisitOut], count, done, in_progress, late)` ;
  - `GET /crm/visits/{id}` → `VisitDetailOut(VisitOut + usages: list[UsageOut])` ; `UsageOut(id, product_id,
    product_name, unit, quantity: str, agent_name: str | None)` ;
  - `PUT /crm/visits/{id}` (`VisitIn`) → `edited = True` ; `POST /crm/visits/{id}/cancel`, `/restore`, `/done` ;
  - `PUT /crm/visits/{id}/clock/{agent_id}` (`ClockIn(arrived_at: datetime | None, left_at: datetime | None)`) →
    `corrected = True` ;
  - `POST /crm/visits/{id}/usages` (`UsageIn(product_id, quantity: Decimal)`) ; `DELETE
    /crm/visits/{id}/usages/{usage_id}` ;
  - service : `close_if_done(visit)` (tous les agents partis → `done`) ; `project_started(db, visit)` (premier
    pointage d'un chantier `planned` → `in_progress`).

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
def test_today_counts_and_states(make_client, outbox, db) -> None:
    ...  # trois passages aujourd'hui (07:00 sans arrivée, 08:00 arrivé, 06:00 fini) avec now fixé à 09:00 Paris
    ...  # (monkeypatch de crm_visits._now) → count 3, done 1, in_progress 1, late 1

def test_moving_a_visit_marks_it_edited(make_client, outbox, db) -> None:
    ...  # PUT avec un autre jour et un autre agent → edited True, agents remplacés

def test_cancel_restore_done(make_client, outbox, db) -> None:
    ...  # cancel → cancelled ; restore → planned ; done → done

def test_the_office_corrects_a_clock(make_client, outbox, db) -> None:
    ...  # PUT clock avec arrivée 07:00 et départ 09:10 → corrected True, worked_minutes 130 ;
    ...  # départ avant l'arrivée → 422 ; agent non affecté → 404

def test_usages(make_client, outbox, db) -> None:
    ...  # ajout « Détergent » 2,5 → quantity "2.5" ; produit archivé → 422 ; 31e ligne → 422 ; retrait → 204

def test_week_range_and_agent_filter(make_client, outbox, db) -> None:
    ...  # ?from&to sur 7 jours → passages de la semaine ; ?agent_id → ceux de l'agent ; 63 jours → 422

def test_visits_stay_in_their_company(make_client, outbox, db) -> None:
    ...  # c2 : GET, PUT, cancel, clock, usages sur le passage de c → 404 ; /crm/visits/today → 0 passage
```

- [ ] **Étape 2 : les lancer, ils échouent** — `uv run pytest tests/api/test_crm_visits.py -q`.

- [ ] **Étape 3 : écrire les routes et le service**

- `VisitOut.address` : adresse du site (`address_line`, `postal_code city`), sinon celle du client.
- `VisitOut.title` : objet du contrat ou du chantier ; `client_name` : son client.
- `state` : `visit_state(...)` avec `now = _now()` (fonction du module, remplaçable en test).
- Un agent ne figure qu'une fois sur un passage ; au plus 10 agents (422 « 10 agents au plus. »).

- [ ] **Étape 4 : relancer** — attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : planning des passages (API)"`.

---

### Task 7: la page de l'agent — API publique

**Fichiers :**
- Créer : `apps/api/app/services/crm_agent_link.py`, `apps/api/app/routers/agent_link.py` ; modifier `main.py`
- Test : `apps/api/tests/api/test_crm_agent_link.py`

**Interfaces :**
- Consomme : `agent_link` (aide, tâche 3) ; `close_if_done`, `project_started` (tâche 6).
- Produit :
  - `GET /agent/{token}` → `AgentPageOut(agent_name: str, days: list[AgentDayOut], products: list[AgentProductOut])` ;
    `AgentDayOut(day, visits: list[AgentVisitOut])` ; `AgentVisitOut(id, day, start_time, end_time, client_name,
    title, address, colleagues: list[str], office_note, my_arrived_at, my_left_at, agent_note, usages:
    list[AgentUsageOut], can_arrive: bool, can_leave: bool, can_note: bool)` ; `AgentProductOut(id, name, unit)` ;
    `AgentUsageOut(id, product_name, unit, quantity)` ;
  - `POST /agent/{token}/visits/{id}/arrive` et `/leave` (corps facultatif `{"at": datetime}` : l'heure de
    l'appui gardée hors ligne) → `AgentVisitOut` ;
  - `PUT /agent/{token}/visits/{id}/note` (`{"note": str}`) ; `POST /agent/{token}/visits/{id}/usages`
    (`UsageIn`) ; `DELETE /agent/{token}/visits/{id}/usages/{usage_id}` ;
  - service : `agent_by_token(db, token) -> CrmAgent` (recherche par `hash_token` sur la session non cloisonnée,
    puis `scope_session` sur son entreprise ; 404 `link_closed` « Ce lien ne fonctionne plus. Demandez un nouveau
    lien à votre responsable. » si inconnu, agent archivé, entreprise suspendue ou sans CRM).

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
def test_the_agent_sees_his_week_without_prices(make_client, outbox, db) -> None:
    ...  # deux passages (aujourd'hui, dans 3 jours) pour Karim, un pour Nadia seule, un dans 8 jours pour Karim
    page = public_client().get(f"/agent/{token}").json()
    assert page["agent_name"] == "Karim Benali"
    assert [v["day"] for d in page["days"] for v in d["visits"]] == [today, in_3_days]
    text = json.dumps(page)
    for word in ("price", "cost", "margin", "phone", "email", "cents"):
        assert word not in text

def test_arrive_then_leave_once(make_client, outbox, db) -> None:
    ...  # arrive → my_arrived_at posé, can_leave True ; second arrive → même heure ;
    ...  # leave → my_left_at ; seul agent du passage → status done ; chantier → in_progress au premier arrive

def test_only_today_can_be_clocked(make_client, outbox, db) -> None:
    ...  # passage de demain : arrive → 409 `not_today` ; passage d'hier arrivé sans départ : leave accepté

def test_note_and_usages(make_client, outbox, db) -> None:
    ...  # note « porte fermée » ; produit 2 ; retrait ; produit d'une autre entreprise → 404

def test_a_visit_of_someone_else_is_404(make_client, outbox, db) -> None:
    ...  # passage de Nadia avec le jeton de Karim → 404 ; passage d'une autre entreprise → 404

def test_a_clock_sent_late_keeps_the_time_of_the_press(make_client, outbox, db) -> None:
    ...  # arrive avec at = il y a 40 min (aujourd'hui) → arrived_at == at ; at dans le futur ou d'un autre jour
    ...  # ou de plus de 24 h → heure de réception

def test_closed_links(make_client, outbox, db) -> None:
    ...  # jeton inconnu, lien coupé, agent archivé, entreprise suspendue (suspension du lot 2 admin),
    ...  # entreprise sans CRM : GET /agent/{token} → 404 et error.code == "link_closed" dans tous les cas
```

`public_client()` : un `TestClient(app)` sans cookie (aide dans `crm_helpers.py`).

- [ ] **Étape 2 : les lancer, ils échouent** — `uv run pytest tests/api/test_crm_agent_link.py -q`.

- [ ] **Étape 3 : écrire le service et les routes**

- Fenêtre : `today` (Paris) à `today + 6`, plus hier pour un passage arrivé sans départ ; passages `cancelled`
  exclus ; tri par jour puis heure.
- `can_arrive` : jour = aujourd'hui, état `planned`, pas encore d'arrivée. `can_leave` : arrivé, pas parti.
  `can_note` : arrivé (aujourd'hui ou hier).
- `arrive` / `leave` : 409 `not_today` « Ce passage n'est pas aujourd'hui. » ; 409 `not_arrived` pour un départ
  sans arrivée. Heure prise côté serveur (`_now()`).
- `colleagues` : noms des autres agents du passage. `end_time` = début + durée.
- Aucune adresse e-mail ni téléphone du client dans la réponse ; schémas dédiés (jamais `VisitOut`).

- [ ] **Étape 4 : relancer** — attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : page de l'agent (API publique)"`.

---

### Task 8: le suivi (heures, marge réelle) et le tableau de bord

**Fichiers :**
- Créer : `apps/api/app/services/crm_follow_up.py`
- Modifier : `apps/api/app/routers/crm_planning.py`, `apps/api/app/routers/crm_projects.py`,
  `apps/api/app/services/crm_dashboard.py`, `apps/api/app/schemas/crm.py`
- Tests : `apps/api/tests/api/test_crm_follow_up.py`, `apps/api/tests/api/test_crm_dashboard.py`

**Interfaces :**
- Consomme : `monthly_planned_minutes`, `worked_minutes`, `period_revenue_cents`, `margin_bp` (tâche 2) ;
  `pricing.labour_cost`, `pricing.bid_hours` (existants) ; `quote_margin_bp` (lot 1).
- Produit :
  - `GET /crm/contracts/{id}/follow-up` → `ContractFollowUpOut(planned_minutes_per_month, worked_minutes_month,
    worked_minutes_12m, period_start: date, period_days, revenue_cents, cost_cents: int | None, margin_bp: int |
    None, costs_missing: bool, quote_margin_bp: int | None, bid_hours: str | None)` ;
  - `GET /crm/projects/{id}/figures` → `ProjectFiguresOut(sold_minutes: int | None, worked_minutes, cost_cents:
    int | None, amount_ht_cents: int | None, margin_bp: int | None, costs_missing: bool)` ;
  - tableau de bord : `DashboardCardsOut.today_count`, `today_done` ; `TodoOut.kind` reçoit `visit_not_clocked`
    et `visit_without_agent` (href `/crm/planning?passage={id}`).

- [ ] **Étape 1 : écrire les tests qui échouent**

```python
def test_contract_real_margin(make_client, outbox, db) -> None:
    ...  # contrat 36 500 € / an commencé il y a 100 jours ; coût chargé 22 € ; un passage de 2 h pointé par
    ...  # Karim (sans coût propre) et un passage de 2 h pointé par Nadia (25 €) ; un produit 4,50 € × 2
    ...  # → worked 240 ; revenue = 36500 × 100 ÷ 365 = 10 000 € ; cost = 44 + 50 + 9 = 103 € ; margin_bp 9897

def test_costs_missing_without_labour_cost(make_client, outbox, db) -> None:
    ...  # aucun coût chargé ni coût d'agent → cost None, margin None, costs_missing True

def test_bid_hours_for_a_contract_of_a_won_bid(make_client, outbox, db) -> None:
    ...  # contrat depuis un marché gagné dont le chiffrage a des heures → bid_hours == total de bid_hours

def test_project_figures(make_client, outbox, db) -> None:
    ...  # devis : 10 h à 30 € et un forfait ; chantier depuis ce devis ; 9 h pointées → sold 600, worked 540,
    ...  # amount = total HT du devis, margin calculée

# tests/api/test_crm_dashboard.py
def test_visits_to_handle(make_client, outbox, db) -> None:
    ...  # passage d'hier non pointé → visit_not_clocked ; passage dans 3 jours sans agent →
    ...  # visit_without_agent ; passage d'il y a 8 jours ignoré ; cartes today_count / today_done
```

- [ ] **Étape 2 : les lancer, ils échouent.**

- [ ] **Étape 3 : écrire le suivi**

- Période du contrat : des 365 derniers jours, sans remonter avant `starts_on` ; `period_days` = jours jusqu'à
  hier inclus (au moins 1).
- Coût d'un pointage : `worked_minutes × (agent.hourly_cost_cents ou labour_cost) ÷ 60`, arrondi au centime ;
  si l'un manque → `costs_missing`, `cost_cents` et `margin_bp` à `None`.
- Produits : `quantity × cost_cents`.
- `quote_margin_bp` : marge du devis d'origine si ses coûts sont complets.
- Chantier : `sold_minutes` = somme des quantités des lignes `heure` du devis × 60 (`None` sans devis) ;
  `amount_ht_cents` = total HT du devis.

- [ ] **Étape 4 : relancer** — `uv run pytest tests/api/test_crm_follow_up.py tests/api/test_crm_dashboard.py -q`.

- [ ] **Étape 5 : commit** — `git commit -m "crm : heures, marge réelle et tableau de bord"`.

---

### Task 9: l'écran Équipe et le menu

**Fichiers :**
- Modifier : `apps/web/lib/modules.ts`, `apps/web/components/icon.tsx`, `apps/web/lib/types.ts`
- Créer : `apps/web/lib/crm-execution.ts`, `apps/web/lib/crm-execution.test.ts`,
  `apps/web/app/(app)/crm/equipe/page.tsx`, `apps/web/components/crm/agent-link.tsx`
- Test : `apps/web/lib/crm-execution.test.ts`, `apps/web/lib/modules.test.ts`

**Interfaces :**
- Produit (`lib/crm-execution.ts`) : `durationText(minutes: number): string` (« 45 min », « 2 h », « 1 h 30 ») ;
  `parseDuration(text: string): number | null` (« 1,5 » → 90, « 1h30 » → 90, « 45 min » → 45) ;
  `smsHref(phone: string | null, text: string): string` ; `whatsappHref(text: string): string` ;
  `mapsHref(address: string): string` (`https://www.google.com/maps/search/?api=1&query=…`) ;
  `linkMessage(name: string, url: string): string` ; `VISIT_STATE_LABELS` ; `PROJECT_STATUS_LABELS` ;
  `PROJECT_FILTERS` ; `projectsPath(filter: string): string` ; `mondayOf(day: string): string` ;
  `weekDays(monday: string): string[]` ; `WEEKDAY_LABELS` (Lundi … Dimanche).
- Icônes : `planning`, `projects`, `team`. Menu : Planning après Tableau de bord ; Chantiers après Contrats ;
  Équipe à la fin.

- [ ] **Étape 1 : tests vitest qui échouent** — chaque fonction ci-dessus avec les exemples donnés, plus :
  `linkMessage("Karim", "https://app.pilao.pro/a/x")` contient « Bonjour Karim » et l'URL ;
  `smsHref("06 12 34 56 78", "t")` commence par `sms:0612345678?&body=` ; `mondayOf("2027-01-14") ===
  "2027-01-11"` ; `weekDays("2027-01-11").length === 7` ; `menuGroups` du CRM liste les 7 entrées dans l'ordre de
  la conception.

- [ ] **Étape 2 : `pnpm test` échoue.**

- [ ] **Étape 3 : écrire la page Équipe**

- Onglets « Agents » et « Produits » (`?onglet=produits`).
- Agents : tableau (nom, qualification, téléphone, coût horaire « coût chargé » s'il est vide, lien « Actif » /
  « Aucun »), « Ajouter un agent » (formulaire en ligne), « Modifier », « Archiver » (confirmation).
- `AgentLinkPanel` : « Créer le lien » / « Nouveau lien » (avec la phrase « L'ancien lien ne marchera plus. »),
  le lien affiché une fois avec « Copier », « Envoyer par SMS », « Envoyer par WhatsApp », puis « Couper le
  lien ».
- Produits : tableau nom, unité, coût unitaire HT ; ajout, modification, archivage.
- Textes d'aide : « Le lien ouvre la page de l'agent sur son téléphone, sans application ni mot de passe. Il n'y
  voit que ses passages, jamais un prix. »

- [ ] **Étape 4 : `pnpm test && pnpm lint && pnpm typecheck`** — attendu : tout passe.

- [ ] **Étape 5 : commit** — `git commit -m "crm : écran Équipe et menu de l'exécution"`.

---

### Task 10: les passages sur la fiche contrat et les écrans Chantiers

**Fichiers :**
- Créer : `apps/web/components/crm/contract-schedule.tsx`, `apps/web/components/crm/follow-up.tsx`,
  `apps/web/components/crm/visit-list.tsx`, `apps/web/app/(app)/crm/chantiers/page.tsx`,
  `apps/web/app/(app)/crm/chantiers/nouveau/page.tsx`, `apps/web/app/(app)/crm/chantiers/[id]/page.tsx`
- Modifier : `apps/web/app/(app)/crm/contrats/[id]/page.tsx`, `apps/web/components/crm/quote-stage.tsx`,
  `apps/web/lib/types.ts`

**Interfaces :**
- Consomme : routes des tâches 4, 5, 8 ; helpers de la tâche 9.
- Produit : `ScheduleCard({ contractId })`, `ContractFollowUpCard({ contractId })`, `ProjectFiguresCard({ projectId })`,
  `VisitList({ visits, onOpen? })` (lignes jour, heure, agents, état ; lien vers `/crm/planning?passage=`).

- [ ] **Étape 1 : tests vitest** — si une règle d'affichage nouvelle apparaît (par exemple `scheduleSummary(slots,
  everyWeeks)` → « Lun. et jeu. à 07:00, 2 h »), elle va dans `lib/crm-execution.ts` avec son test d'abord.

- [ ] **Étape 2 : écrire les écrans**

- Fiche contrat : carte « Passages » (résumé du rythme ; « Modifier le rythme » ouvre les plages : jour, heure,
  durée, agents en cases à cocher ; « Toutes les N semaines » ; jours fériés « Pas de passage » / « Passage
  maintenu » ; « Enregistrer »), liste des 10 prochains passages, « Ajouter un passage » ; carte « Suivi »
  (heures prévues par mois, heures pointées ce mois et sur la période, coût réel, marge réelle « pour vous
  seulement », marge prévue au devis, « Heures du chiffrage » pour un marché ; « coûts à compléter » avec lien
  vers Équipe et Profil).
- Panneau d'étape d'un devis accepté : « Planifier le chantier » (POST `/crm/quotes/{id}/project` puis
  `/crm/chantiers/{id}`), à côté de « Créer le contrat ».
- `/crm/chantiers` : filtres (À venir = `planned`, En cours, Terminés, Tous), tableau client, objet, prochaine
  date, heures pointées, état ; « Nouveau chantier ».
- `/crm/chantiers/nouveau` : client (`?client=`), adresse, objet, notes.
- `/crm/chantiers/[id]` : en-tête, dates (`VisitList`) avec « Ajouter une date », chiffres (`ProjectFiguresCard`),
  « Terminer le chantier », « Annuler le chantier » (confirmations), lien vers le devis d'origine.

- [ ] **Étape 3 : `pnpm test && pnpm lint && pnpm typecheck && pnpm format:check`** — attendu : tout passe.

- [ ] **Étape 4 : commit** — `git commit -m "crm : passages des contrats et écrans Chantiers"`.

---

### Task 11: l'écran Planning et le tableau de bord

**Fichiers :**
- Créer : `apps/web/app/(app)/crm/planning/page.tsx`, `apps/web/components/crm/visit-panel.tsx`
- Modifier : `apps/web/app/(app)/crm/page.tsx`, `apps/web/lib/crm.ts` (libellés des nouvelles lignes « À
  traiter »), `apps/web/lib/types.ts`

**Interfaces :**
- Consomme : routes de la tâche 6 et 8 ; `weekDays`, `mondayOf`, `durationText`, `parseDuration`.
- Produit : `VisitPanel({ visitId, onClose, onChanged })`.

- [ ] **Étape 1 : tests vitest** — toute fonction de mise en forme ajoutée (par exemple `groupByAgent(visits,
  agents)` pour la grille) d'abord testée dans `lib/crm-execution.test.ts`.

- [ ] **Étape 2 : écrire l'écran**

- Onglets « Aujourd'hui » (par défaut) et « Semaine » (`?vue=semaine&semaine=YYYY-MM-DD`).
- Aujourd'hui : résumé (passages, faits, en cours, en retard), liste par heure, badge d'état (`VISIT_STATE_LABELS`,
  tons : à venir neutral, en cours info, fait ok, en retard danger, annulé neutral).
- Semaine : grille agents × 7 jours sur ordinateur (ligne « Sans agent »), liste par jour sous 768 px ;
  « Semaine précédente » / « Semaine suivante » / « Cette semaine » ; filtre agent.
- `?passage={id}` ouvre `VisitPanel` : date, heure, durée, agents, note du bureau → « Enregistrer » ;
  « Annuler ce passage » / « Rétablir » / « Marquer comme fait » ; pointages par agent (arrivée, départ en heure
  de Paris, « corrigé » affiché) ; note de l'agent ; produits utilisés (ajout, retrait).
- Tableau de bord : carte « Aujourd'hui » (n passages, dont n faits, lien vers le planning) ; lignes « À traiter »
  `visit_not_clocked` (« Passage non pointé ») et `visit_without_agent` (« Passage sans agent »).

- [ ] **Étape 3 : `pnpm test && pnpm lint && pnpm typecheck && pnpm format:check`** — attendu : tout passe.

- [ ] **Étape 4 : commit** — `git commit -m "crm : écran Planning et passages du tableau de bord"`.

---

### Task 12: la page de l'agent (écran)

**Fichiers :**
- Créer : `apps/web/app/(agent)/layout.tsx`, `apps/web/app/(agent)/a/[token]/page.tsx`,
  `apps/web/components/crm/agent-visit.tsx`
- Modifier : `apps/web/lib/types.ts`

**Interfaces :**
- Consomme : routes de la tâche 7 ; `mapsHref`, `durationText`.

- [ ] **Étape 1 : tests vitest** — `agentDayTitle(day, today)` (« Aujourd'hui · mardi 17 décembre », « Demain ·
  mercredi 18 décembre », « jeudi 19 décembre ») et `clockText(iso)` (« 07:02 », heure de Paris) dans
  `lib/crm-execution.ts`, tests d'abord.

- [ ] **Étape 2 : écrire la page**

- Layout sans menu ni lien vers l'application, fond clair, largeur téléphone ; `metadata.robots = { index: false,
  follow: false }`.
- En-tête « Bonjour {prénom} » ; un bloc par jour ; une carte par passage : heures, client, objet, adresse avec
  « Itinéraire », collègues, note du bureau ; bouton plein largeur « J'arrive » puis « Je pars » ; après l'arrivée,
  « Ajouter une note » et « Produits utilisés » (liste + quantité) ; heures pointées affichées (« Arrivé à 07:02 »).
- Erreur `link_closed` : la phrase de l'API seule, sans autre lien.
- Appels `fetch` sans cookie (`credentials: "omit"`).
- Hors ligne : un appui qui échoue faute de réseau est gardé dans `localStorage` (clé par jeton) avec l'heure de
  l'appui, la carte affiche « En attente d'envoi », et l'envoi est retenté à l'événement `online` et toutes les
  30 secondes ; fonctions pures `queuePress` / `pendingFor` / `dropSent` dans `lib/crm-execution.ts`, testées
  d'abord. La page déjà chargée reste affichée sans réseau.

- [ ] **Étape 3 : `pnpm test && pnpm lint && pnpm typecheck && pnpm format:check`.**

- [ ] **Étape 4 : commit** — `git commit -m "crm : page de l'agent"`.

---

### Task 13: documentation, parcours dans le navigateur et contrôles complets

**Fichiers :**
- Modifier : `docs/12-decisions.md` (ADR-059), `docs/04-specifications-fonctionnelles.md` (US-7.6 à US-7.9),
  `docs/06-modele-de-donnees.md`, `docs/10-roadmap-taches.md` (CRM-2 [x]), `CLAUDE.md` §6,
  `apps/web/e2e/journey.cjs`, `apps/web/e2e/README.md`

- [ ] **Étape 1 : documentation** — ADR-059 « CRM, lot 2 : exécution » reprend les décisions de la section 13 de
  la conception ; US-7.6 Équipe et lien, US-7.7 Rythme et passages, US-7.8 Planning et chantiers, US-7.9 Page de
  l'agent, chacune avec ses critères d'acceptation ; tables du lot 2 dans le modèle de données ; CLAUDE.md : une
  ligne « Module CRM, lot 2 fait (ADR-059) : … ».

- [ ] **Étape 2 : le parcours** (après la section CRM du lot 1) :
  1. Équipe : ajouter « Karim Benali », créer son lien (lu dans la page) ; ajouter le produit « Détergent » ;
  2. contrat du lot 1 : rythme lundi et jeudi 07:00, 2 h, Karim → la carte montre des passages ;
  3. planning « Aujourd'hui » et « Semaine » ; un passage ajouté aujourd'hui à l'heure qu'il est, ouvert dans le
     panneau ;
  4. page de l'agent dans un contexte sans cookie, sur téléphone : « J'arrive », « Je pars », une note, un
     produit ; aucun « € » dans la page ;
  5. retour au planning : le passage est « Fait » ; la carte « Suivi » du contrat montre les heures ;
  6. chantier depuis le devis accepté du lot 1, une date ajoutée ;
  7. captures `crm-equipe.png`, `crm-planning.png`, `crm-semaine.png`, `crm-agent-telephone.png`,
     `crm-chantier.png`.

- [ ] **Étape 3 : toutes les vérifications**

```bash
cd apps/api && uv run pytest -q && uv run ruff check . && uv run black --check . && uv run mypy app
cd apps/web && pnpm test && pnpm lint && pnpm typecheck && pnpm format:check
```

Puis le parcours, selon `apps/web/e2e/README.md`. Attendu : tout passe, et le parcours se termine par
« déconnexion ».

- [ ] **Étape 4 : commit** — `git commit -m "crm : ADR-059, US-7.6 à 7.9, parcours navigateur"`.

- [ ] **Étape 5 : présenter le lot à l'utilisateur** (captures) et **attendre son « go »** avant
  `git push origin claude/nouveau-projet-5gm1zc`. Après l'envoi, suivre CI puis Deploy.
