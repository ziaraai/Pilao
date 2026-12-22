# Droit « voit les prix », recherche, filtres : plan

> **For agentic workers:** REQUIRED SUB-SKILL: superpowers:executing-plans (inline, no sub-agents: the user's rule).

**Goal:** a per-user right « voit les prix » enforced by the server, a search by name and date, list filters in the URL.

**Architecture:** `users.sees_prices` + dependency `require_prices` on the price routes + an ASGI middleware that nulls
`*_cents` / `*_bp` in JSON answers of accounts without the right. Search: `domain/crm.matches`, `q`/`from`/`to` on lists,
`GET /crm/search`. Front: `useListFilters` (URL state), `<ListFilters>`, `<PricesOnly>`.

**Spec:** docs/superpowers/specs/2026-12-22-droit-prix-recherche-design.md

## Global Constraints

- Error: 403 `prices_hidden`, « Réservé aux comptes qui voient les prix. Demandez à un administrateur. »
- Default true everywhere; an `org_admin` always sees prices. Migration 0046, ADR-066.
- Every route tested; `org_id` scoping unchanged; French UI; nothing pushed.

## Review Focus

- A blind account edits an agent/article/bid: the stored amounts survive. (T2)
- A blind account uses a file id of a quote, invoice, order or filled price file: 403. (T2)
- An amount inside a text (`detail`, `title`), not in a key. (T2: walk every GET with distinctive amounts)
- Demoting an administrator whose box was off: the box applies again; promoting: prices at once. (T1)
- A query made of punctuation, or a date range upside down: no crash, a clear answer. (T3)

### Task 1: the right
Files: `alembic/versions/0046_sees_prices.py`, `app/db/models/user.py`, `app/core/deps.py`, `app/routers/members.py`,
`app/routers/auth.py`, `app/schemas/{auth,members}.py`, `app/services/members.py`; test `tests/api/test_price_right.py`.
Produces: `User.sees_prices: bool`, `User.can_see_prices -> bool`, `deps.require_prices(ctx) -> None`,
`deps.PRICES_HIDDEN()`, `MeOut.sees_prices`, `MemberOut.sees_prices`, `InviteIn.sees_prices = True`,
`MemberPatchIn{role?, sees_prices?}`, `members.set_sees_prices(db, actor, user_id, value)`.
Tests: default true in /auth/me; invite with false → accepted account has false; PATCH false/true; admin target → 409
`admin_sees_prices`; member caller → 403; audit row; promoted sees, demoted falls back to the box.

### Task 2: closed routes, mask, kept amounts, files
Files: `app/core/price_mask.py`, `app/main.py`, routers crm_quotes, crm_invoices, crm_orders, crm_stats, crm_contracts,
crm_projects, pricing, surfaces, quotes, bids, files, crm_team, crm_clients; `app/services/{crm_dashboard,crm_team,files}.py`;
test `tests/api/test_price_right_routes.py`.
Produces: `price_mask.mask(value, path) -> value`, `PriceMaskMiddleware`, `files.price_file_ids(db) -> set[UUID]`.
Tests: OpenAPI walk — every non-admin route is either in CLOSED (answers 403 `prices_hidden`) or its JSON holds none of
the seeded amounts; list of CLOSED written in the test; admin account unchanged; agent/product/bid keep amounts.

### Task 3: search and dates
Files: `app/domain/crm.py` (`matches(q, texts) -> bool`), `app/services/{crm_quotes,crm_contracts,crm_projects,crm_orders,
crm_invoices,crm_clients}.py`, routers, `app/services/crm_search.py`, `app/schemas/crm_search.py`,
`app/routers/crm_search.py`; tests `tests/domain/test_crm_matches.py`, `tests/api/test_crm_search.py`.
Produces: `GET /crm/search?q=&limit=` → `{items: [{kind, id, title, detail, href}]}`.

### Task 4: front, filters in the URL
Files: `lib/list-filters.ts` (+ test), `components/crm/list-filters.tsx`, the six lists, statistics, stock,
`components/crm/crm-search.tsx` on the dashboard.

### Task 5: front, the right
Files: `lib/types.ts`, `lib/modules.ts`, `lib/guide.ts` (+ tests), `components/prices-only.tsx`, layouts of devis,
factures, commandes, statistiques; members, dashboard, clients, contracts, projects, team, stock, payroll, dossier, profile.

### Task 6: docs (ADR-066, CLAUDE.md § 6, docs 04, 06, 09, 10), browser journey, all checks, self-review, local commit.
