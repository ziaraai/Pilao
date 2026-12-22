# « Tous les DCE » Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** the administration's library of every open notice's DCE: robot at night, quick queue by hand, one ZIP.

**Architecture:** a global table `tender_dces` beside `tenders`; pure rules in `domain/dce_library.py`; one service for
the page and the deposits, one for the robot's chain (one DCE per job, then the next); one admin page.

**Tech Stack:** FastAPI, SQLAlchemy, RQ, Playwright (existing robot), openpyxl, Next.js.

**Spec:** `docs/superpowers/specs/2026-12-22-tous-les-dce-design.md`

## Global Constraints

- Never a captcha solved, robots.txt respected, 10 s between two pages of a site, known Atexo hosts only, anonymous.
- No company route reads `tender_dces`; no credit taken; admin routes behind `CurrentAdmin`, writes in the admin journal.
- Max 250 MB per DCE; antivirus on every file; files never unpacked.
- Night window: starts 20:10 UTC, ends 05:00 UTC; by hand: 2 hours; 3 attempts when the site is unavailable.
- Files removed 30 days after the deadline (90 days after the retrieval without a deadline).

## Review Focus

- A title starting with « = » in `liste.xlsx` is text, never a formula; a title with `/ : ?` makes a valid Windows folder.
- Two notices with the same title and buyer get two folders.
- Two chains started at once do not fetch the same DCE twice.
- A deposit while the robot is fetching the same notice: the deposit stays, the robot's file is dropped.
- A file missing from the storage does not break « Tout télécharger ».

## Tasks

- [ ] **T1 Rules and tables.** `app/domain/dce_library.py`: `trades_of(cpv, title) -> set[Trade]`,
  `folder_name(deadline, buyer, title, used) -> str`; model `TenderDce`, `Tender.buyer_reference`, migration 0043.
  Tests: `tests/domain/test_dce_library.py`.
- [ ] **T2 Reference in the readers.** BOAMP eForms `cac:ProcurementProject/cbc:ID`, TED `internal-identifier-proc`
  (check the real API); `TenderIn.buyer_reference`; ingest. Tests: reader tests.
- [ ] **T3 The page's service and routes.** `app/services/admin/dce_library.py` (`library`, `deposit`, `skip`, `restore`,
  `download`, `set_trades`), `app/routers/admin/dce_library.py`, `app/schemas/admin.py`; settings
  `dce_library.cleaning|works|others`. Tests: `tests/api/test_admin_dce_library.py`.
- [ ] **T4 The robot's chain.** `app/services/dce_collect.py` (`collect_next`, `purge`), queue
  `enqueue_collect_dce(until, delay)`, jobs, cron; `POST …/collect`. Tests: `tests/api/test_dce_collect.py`.
- [ ] **T5 « Tout télécharger ».** `app/exports/dce_library_zip.py`, streamed; `exported_at`. Tests in T3's file.
- [ ] **T6 Search by reference and new Atexo sites**, on the real pages: `AtexoRobot.find(src, reference)`,
  `ATEXO_SITES`; the fake platform learns the search. Tests: `tests/integrations/test_atexo_robot.py`.
- [ ] **T7 The page** `/admin/dce`: `components/admin/dce-library.tsx`, `lib/dce-library.ts` with tests, menu.
- [ ] **T8 Docs (US-6.x, ADR-063, `docs/06`, `07`, `10`, `13`, CLAUDE.md rule 5), browser journey, full checks, review.**
