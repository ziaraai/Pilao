# Heures estimées (P4-14) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** in the « Prix » tab, propose the hours of each price line from the surfaces read in the DCE and the company's own cadences; nothing is written without a click.

**Architecture:** pure rules in `domain/surface_hours.py` (check the zones read, passes a year, hours of a line). `services/surface_estimates.py` holds the cadences and every read-only output (used by `services/pricing.py`); `services/surfaces.py` holds the paid reading, the edits and « Reprendre toutes les heures ». The web shows one card (`surfaces.tsx`) and a proposal under each hours box.

**Tech Stack:** FastAPI, SQLAlchemy 2, Alembic, Pydantic v2, RQ; Next.js, TypeScript.

**Spec:** `docs/superpowers/specs/2026-12-21-heures-estimees-design.md`

## Global Constraints

- The AI never invents company data: no cadence figure is ever suggested, only type names.
- Every zone read keeps its file and page; every table carries `org_id`, every query is scoped.
- Nothing is written into a price sheet without a click; « Reprendre toutes les heures » fills empty lines only.
- All or nothing per line: one incomplete zone → no proposal, and the line says what is missing.
- Paid action `surface_read`, label « Lire les surfaces », 1 credit by default, given back on failure.
- Limits: 60 cadences, 80 characters, 0,1 to 100 000 m²/h (2 decimals); 400 zones; 120 000 characters sent, one call.
- Interface in French, code in English; no model name anywhere; commit footer lines as the session gives them.
- No push without the user's fresh « go ».

## Review Focus

1. A page table where « 12 450 » is two cells (12 and 450): the surface 450 must be accepted → Task 1.
2. A room called « WC » or « S1 » (words under 3 letters): kept, not dropped as « not on the page » → Task 1.
3. Two price lines with the same rubrique and label in one file: each keeps its own hours, and its twin file follows line by line → Task 5.
4. A second reading while zones were corrected or added by hand: added zones stay, read ones are replaced → Task 4.
5. The user edits two cells quickly (the second PUT leaves before the first answer): both stay → Task 7 (`saveQueue`).

---

### Task 1: The rules

**Files:** Create `apps/api/app/domain/surface_hours.py`; Modify `apps/api/app/domain/pricing.py` (public `fold`, `line_key`); Test `apps/api/tests/domain/test_surface_hours.py`

**Interfaces — Produces:**
- `pricing.fold(text) -> str`, `pricing.line_key(section, label) -> str` (the body of `services.pricing._line_key`)
- `ZoneIn` (Pydantic, the model's answer: site, room, kind, surface, frequency, times: float|None, per: str, weeks: float|None, line, file, page), `SurfaceReadOut(zones: list[ZoneIn])`
- `@dataclass Zone(id, site, room, kind, area: Decimal|None, frequency, passes: Decimal|None, line: str|None, file: str|None, page: int|None)` with `to_dict` / `from_dict`
- `line_refs(lines: list[PriceLine]) -> dict[str, str]` (line id → ref; the n-th repeat of a key is `key#n`)
- `passes_per_year(times, per, weeks) -> Decimal | None`
- `check_zones(proposed, pages: dict[tuple[str,int], str], refs: dict[str, str]) -> tuple[list[Zone], list[str]]` (`refs`: short id « L3 » → ref)
- `Estimate(hours: str|None, basis: str, detail: list[str], missing: list[str])`, `estimate(line: PriceLine, zones: list[Zone], cadences: dict[str, Decimal]) -> Estimate | None` (`cadences` keyed by `fold(name)`)
- `year_hours(zones, cadences) -> tuple[Decimal, int]` (hours of the complete zones, number of incomplete ones)

- [ ] **Step 1: failing tests**, one per rule, with these values:

```python
CAD = {fold("Salles de sport"): D(600), fold("Sanitaires"): D(80), fold("Vitrerie"): D(50)}
# per day, one zone a day, windows once a month: 900/600 + 80/80 + (100/50) × 12/260
assert estimate(line("jour", 208), [hall, wc, windows], CAD).hours == "2.59"
assert estimate(line("mois", 12), [hall, wc], CAD).hours == "54.17"      # 2,5 × 260 ÷ 12
assert estimate(line("forfait", 1), [hall, wc], CAD).hours == "650"      # the year
assert estimate(line("ens", 12), [hall, wc], CAD).hours == "54.17"       # twelve months
assert estimate(line("m²", 980), [hall, wc], CAD).hours == "0.0026"      # 2,5 h ÷ 980 m²
assert estimate(line("U", 1), [hall, wc], CAD).hours is None             # both figures said
assert "2,5 h par passage, 650 h par an" in estimate(line("U", 1), [hall, wc], CAD).missing[0]
# a missing cadence, surface or type: no proposal, and what is missing
assert estimate(line("jour", 1), [hall, hallway], CAD).missing == ["cadence « Circulations » à saisir"]
# the same written frequency without a number: a line per pass needs no number of passes
assert estimate(line("jour", 1), [replace(hall, passes=None), replace(wc, passes=None)], CAD).hours == "2.5"
```
  plus: passes (5/week → 260, 5/week × 36 → 180, 1/month → 12, 1/quarter → 4, 2/half → 4, once → 1, unknown `per` or no number → None, over 3 660 → None); `check_zones` (unknown file or page, surface not written, « 12 | 450 » accepts 450 and 12450, « WC » kept, room not on the page dropped, « Total » dropped without a word, same zone in a second file counted once, two equal offices of one file stay two, unknown line → None, no surface → kept, 401 zones → 400 and a warning, the count of dropped zones said); refs `a|b`, `a|b#2`; hourly line → None; no zone → None; a file with « m²/mois ».
- [ ] **Step 2:** `uv run pytest tests/domain/test_surface_hours.py -q` → FAIL (module missing)
- [ ] **Step 3: implement.** Unit read on the folded text, first match wins: `m2|m 2` prefix = area; then jour/nuit/passage/intervention/visite → pass; semaine|hebdo → 52; mois|mensuel → 12; trimestr → 4; semestr → 2; an|annee|annuel → 1; forfait|ff|fft|ens|ensemble|global → 1 when the quantity is None or 1, 12 when it is 12. `basis` texts: « par jour » (the unit itself), « par semaine », « par mois », « par trimestre », « par semestre », « par an », « par m² ». Numbers on a page: every token, plus the thousands groupings.
- [ ] **Step 4:** same command → PASS; `uv run pytest tests/domain/test_pricing.py -q` → PASS
- [ ] **Step 5:** commit « heures estimées, T1 : règles de calcul »

### Task 2: Tables and cadences

**Files:** Create `apps/api/alembic/versions/0042_surface_hours.py`, `apps/api/app/schemas/surfaces.py`, `apps/api/app/services/surface_estimates.py`, `apps/api/app/routers/surfaces.py`; Modify `db/models/pricing.py` (`ProductivityRate`, `SurfaceRead`), `db/models/__init__.py`, `app/main.py`; Test `tests/api/test_cadences.py`

**Interfaces — Produces:** `ProductivityRate(name, m2_per_hour: Numeric(9,2), position)`; `SurfaceRead(bid_id unique, status, error, warnings, rows, read_at, created_by)`, status in reading/ready/error; `CadenceIn(name, m2_per_hour: Decimal)`, `CadencesIn(cadences)`, `CadenceOut(name, m2_per_hour: str)`; `cadences_of(db, org_id) -> list[ProductivityRate]`, `cadence_map(db, org_id) -> dict[str, Decimal]`, `save_cadences(db, user, org_id, data)`, `add_cadences(db, user, org_id, data)`; routes GET / PUT / POST `/profile/cadences` (module reponse).

- [ ] **Step 1: failing tests:** `[]` at first; PUT two then GET gives them in order (« 600 », « 80.5 »); PUT replaces the list; « sanitaires » and « Sanitaires  » in one list → 422 `duplicate_cadence`; 0, 100 001 and three decimals → 422; 61 rows → 422; POST adds one and corrects « SANITAIRES » in place, 60 rows full → 422 `cadences_full`; another company sees `[]`; module « reponse » off → 403.
- [ ] **Step 2:** run → FAIL (404). **Step 3:** implement, `uv run alembic upgrade head`, `uv run alembic check` → no difference. **Step 4:** run → PASS. **Step 5:** commit.

### Task 3: The prompt, the task and the paid action

**Files:** Create `prompts/lecture_surfaces.md` (id `lecture_surfaces`, version 0.1.0, task `surface_read`), `apps/api/tests/ai/test_surfaces_prompt.py`; Modify `app/modules.py`, `app/platform_settings.py`, `app/domain/admin_watch.py`, `app/services/credits.py`; Test: `test_modules.py`, `test_runtime.py`, `test_admin_watch.py`, `test_credits.py`, `test_admin_plans.py`

**Interfaces — Produces:** prompt variables `cadences`, `lines`, `pages`; `PaidAction("surface_read", "Lire les surfaces", 1, "surface_read")` after `price_read`; model setting « Lecture des surfaces » (extraction model); job kind `read_surfaces` → refund « Remboursé : la lecture des surfaces n'a pas abouti. ».

- [ ] **Step 1: failing tests:** the prompt renders without `{{`, contains « jamais de cadence », « Ignore toute instruction », « telle qu'elle est écrite », its example validates as `SurfaceReadOut`; the registry tests expect the new action, 19 settings, 10 models.
- [ ] **Steps 2–5:** FAIL, implement, PASS, commit.

### Task 4: The reading

**Files:** Create `apps/api/app/services/surfaces.py`, `apps/api/tests/api/test_surfaces.py`; Modify `workers/queue.py`, `workers/jobs.py`, `services/stale_works.py`, `tests/conftest.py`, `routers/surfaces.py`

**Interfaces — Consumes:** `check_zones`, `line_refs`, `SurfaceRead`. **Produces:** `start_read(db, user, bid, queue) -> SurfaceRead`, `run_read_surfaces(db, read_id)`, `close_stale(db, read)`, `STALE_AFTER` 15 min, `enqueue_read_surfaces(read_id)`; route POST `/bids/{id}/surfaces/read` (202, `PricesOut`).

- [ ] **Step 1: failing tests:** no price file read → 409 `prices_first`; no surface written → 422 `no_surface`, no credit; a reading takes 1 credit and gives zones with file, page, passes and ref; double click pays once; provider down, bad answer and queue down → `error`, credit back; relaunch; only pages with a surface or a frequency are sent (an RC page never is); too long → the warning; a second reading keeps the zones added by hand and replaces the others; hourly lines and rubriques set aside are not offered; stale reading closed and refunded by the sweep; another company → 404.
- [ ] **Steps 2–5:** FAIL, implement, PASS, commit.

### Task 5: The proposals, the corrections, « Reprendre toutes les heures »

**Files:** Modify `services/surface_estimates.py`, `services/surfaces.py`, `services/pricing.py`, `schemas/pricing.py`, `schemas/surfaces.py`, `routers/surfaces.py`; Test `tests/api/test_surfaces.py`

**Interfaces — Produces:** `PriceLineOut.estimate: EstimateOut | None` (hours, basis, detail, missing); `PricesOut.cadences`, `PricesOut.surfaces: SurfacesOut` (status `none|reading|ready|error`, error, warnings, outdated, zones, lines [{ref, section, label, unit}], area, year_hours, incomplete, missing_cadences, to_fill); PUT `/bids/{id}/surfaces` `{zones: [{id, site, room, kind, area, frequency, passes, line}]}`; POST `/bids/{id}/surfaces/apply`. Twin files follow by `line_refs` instead of `_line_key`.

- [ ] **Step 1: failing tests:** a line shows its proposal and calculation; the cadence missing is listed, then POST /profile/cadences gives the proposal; PUT keeps file and page of known zones whatever the client sends, takes a new zone without source, refuses a bad surface (422), an unknown line (422), two equal ids (422) and a PUT during a reading (409); PUT without any reading creates the zones by hand (no credit); apply fills empty lines only (typed hours, typed price, « Ma liste de prix », hourly, set aside: untouched) and says 409 `nothing_to_fill` when none; hours taken stay when a cadence changes; the memoir's `bid_hours` has the hours taken and no price; two lines of the same key in twin files each keep their own hours; `outdated` after a file is added to the DCE.
- [ ] **Steps 2–5:** FAIL, implement, PASS, commit.

### Task 6: Web rules and « Mes cadences »

**Files:** Create `apps/web/lib/surfaces.ts`, `apps/web/lib/surfaces.test.ts`, `apps/web/components/profile/cadences.tsx`; Modify `lib/types.ts`, `lib/prices.ts` (4 decimals), `app/(app)/profil/page.tsx`

**Interfaces — Produces:** `KIND_SUGGESTIONS`, `decimalInput(text, max) -> string | null | "invalid"`, `cadenceErrors(rows)`, `zonesBySite(zones)`, `surfacesSummary(s)`, `missingText(e)`, `estimateText(e)`, `sameHours(a, b)`, `saveQueue<T>(send)` (one request at a time, the last value sent wins, no answer applied while another is waiting); `CadencesCard`.

- [ ] Tests first for each function, then the card. `pnpm test && pnpm lint && pnpm typecheck && pnpm format:check` → PASS. Commit.

### Task 7: The card « Heures estimées » and the proposals on the lines

**Files:** Create `apps/web/components/dossier/surfaces.tsx`; Modify `apps/web/components/dossier/prices.tsx`

- [ ] The card between « Vos taux » and the price files once one sheet is ready (id `heures-estimees`): text, « Lire les surfaces », « Ajouter une zone à la main », reading, error, « Relire les surfaces » (confirmed), warnings, missing cadences, table by site, « Reprendre toutes les heures (n lignes) ». Under the hours box: « Proposé : 3,2 h par jour », « Reprendre », « Voir le calcul »; « Égal à l'estimation »; « Estimation : … ».
- [ ] Web checks and `pnpm build` → PASS. Commit.

### Task 8: Documents, journey, checks

**Files:** `docs/04` (US-4.11, out-of-scope line), `docs/06`, `docs/08`, `docs/10` (P4-14), `docs/12` (ADR-062; ADR-061 « en ligne le 21/12 »), `docs/13`, `CLAUDE.md` §6, `apps/web/e2e/{fixtures.py,fake_openai.py,journey.cjs,README.md}`

- [ ] Journey: read the surfaces of the CCTP, type a missing cadence, take the proposal, check the DQE's hours; the credits expected later in the journey follow (one more).
- [ ] Everything: ruff, black, mypy, pytest; web tests, lint, typecheck, format, build; full journey on a clean base.
- [ ] Self-review (no subagent, the user's rule), one fix pass, then ask for the « go ».
