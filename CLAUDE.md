# Makro Ortodonti — Codebase Guide

## What this application is

**Makro Ortodonti** is a private-clinic operations application for a Turkish orthodontic lab. It manages the monthly billing cycle between the lab and its referring dentist customers: work orders (iş emirleri) for orthodontic appliances, **Aylık Hesap Özeti** (monthly account statement, stored as `Makbuz`), carried-over debt, collections (tahsilat), KDV reporting, and WhatsApp delivery of those statements.

It is not a generic clinic or hospital system. There are no appointment slots, no patient scheduling, and no insurance workflows. The primary actors are:

- **Diş hekimleri (dentists)** — `Party` rows with `party_type = DENTIST`; the lab's paying customers
- **Ortodonti hastası (orthodontic patient)** — `patient_name` text field on `WorkOrder`; the dentist's patient, not the lab's direct customer
- **Admin / Staff** — internal users operating the system

> **Documents are NOT official invoices.** Statements are informational ("Aylık Hesap Özeti"); official e-fatura is planned through an external provider API selected by the owner, and is not connected yet. The owner's API request means consuming that provider API, not offering this application as an API service or issuing access tokens. UI, PDF and WhatsApp text must say so and must not call them "makbuz"/"fatura" in user-facing copy (the class/table is still named `Makbuz` for history).

---

## Project layout

```
app/
  models/        SQLAlchemy models (models.py), seeds, db helpers
  routes/        Flask blueprints (one file per domain area) + JSON API (/api/v1)
  services/      Makbuz/account logic, PDF, WhatsApp, reports, scheduler, backup, exchange rate
  templates/     Jinja2 views
  static/        Design system CSS, JS, brand SVG, self-hosted vendor assets
tests/           Pytest unit + integration + Playwright e2e tests (tests/e2e)
migrations/      Alembic/Flask-Migrate schema history
data/            SQLite DB, WhatsApp session DB, backups/   (git-ignored; contains real PII)
run.py           Application entry point
```

---

## Critical files

| File | Role |
|---|---|
| `run.py` | Entry point (dev server on `127.0.0.1:5001`) |
| `app/__init__.py` | Application factory; blueprints, CSRF, Login, Migrate, security headers, `__version__` |
| `app/config.py` | All environment-variable configuration |
| `app/cli.py` | `flask db-tools seed / reset-password / backup` |
| `app/models/models.py` | **All domain models** (see below) |
| `app/constants.py` | `MONTHS`, `MONTH_NAMES`, `VAT_RATE`, `MAKBUZ_STATUS_LABELS`, `TREATMENT_CATALOG` (single source for the treatment catalogue) |
| `app/authz.py` | Central permission matrix (`admin = *`; `staff` limited) |
| `app/services/makbuz_service.py` | Generates/syncs a monthly `Makbuz` from work orders |
| `app/services/makbuz_account_service.py` | Statement maths: carried-over balance, KDV, `record_payment`, excess allocation |
| `app/services/makbuz_send_queue.py` / `bulk_message_queue.py` | Background WhatsApp batch sending (inter-doctor delay) |
| `app/services/whatsapp_service.py` | Neonize integration, QR connect flow, message formatting |
| `app/services/reports_service.py` / `reports_pdf_service.py` | Period receivables, aging, KDV doctors report |
| `app/services/scheduler_service.py` | APScheduler jobs (monthly statements, auto-send, reminders, backup, purges) |
| `app/services/backup_service.py` | Verified SQLite backups into `data/backups/` (keeps 30) |
| `app/services/exchange_service.py` | Frankfurter/ECB + TCMB fallback rate fetch |
| `app/services/search_service.py` | `tr_fold` / `tr_sort_key` Turkish-aware search & sorting |
| `app/static/css/style.css` | **Design system** — all CSS custom properties live here |

Routes: `parties.py` (dentist CRUD, work orders, live search), `makbuzlar.py` (generate/send/delete statements), `payments.py` (collections, opening-balance collections, admin-only deletes), `whatsapp.py`, `reports.py` (incl. KDV doctors + PDF), `treatments.py` (catalogue + Excel import), `settings.py` (clinic info, SMTP, backups, reset), `privacy.py` (KVKK audit/export/anonymise), `api.py` (read-only JSON), `health.py`.

---

## Domain model quick reference

### Core flow (current — v3)

```
Party (DENTIST)
  ├─ previous_balance            opening debt ("devreden borç" seed)
  ├─ PartyPayment                collection applied directly to opening debt
  └─► WorkOrder                  appliance built for a patient; price in TRY
        └─► Makbuz               monthly statement per dentist (unique party+year+month)
              ├─ MakbuzPayment   each collection movement (cash/transfer/…)
              └─ MakbuzSendLog   each WhatsApp delivery attempt
```

- Money is **TRY-primary** in the active flow: `WorkOrder.total_price`, `Makbuz.subtotal/vat_amount/grand_total`. `exchange_rate_applied` records the rate used when pricing from the EUR/USD catalogue. Rates (`ExchangeRate`) come from Frankfurter/ECB with TCMB fallback.
- **KDV rule (critical):** KDV (`VAT_RATE`, 10 %) applies **only to the current month's `subtotal`**. Carried-over balance and opening debt never get KDV added again. `Party.applies_kdv` marks doctors for whom KDV is applied (used by the KDV doctors report).
- Statement breakdown shown everywhere (UI, PDF, WhatsApp): this month's work → this month's KDV → this month's total → carried-over debt → total payable.
- No draft/approval step: work orders hit the balance immediately. `Makbuz.STATUS_DRAFT` still exists as the initial value; `sent` = delivered via WhatsApp (does **not** lock editing); `paid` = fully collected. A statement with `MakbuzPayment` rows cannot be deleted until those movements are removed.

### Legacy EUR invoice design (removed)

`Invoice`, `InvoiceItem`, `Payment`, `Patient`, `PatientTreatment`, `app/services/invoice_service.py` and `app/services/pdf_service.py` belonged to the pre-v3 EUR invoice design and have been **removed**: migration `20261016_02` drops the tables and `Base.metadata` no longer defines the models. Patient-like records are now `Party` rows with `party_type = PATIENT`; `/patients/*` only redirects old bookmarks to `/parties`. Reports read `Makbuz`/`WorkOrder`/`Party` only. Do not reintroduce these models.

### Key enums / constants

| Symbol | Values |
|---|---|
| `PartyType` | `DENTIST`, `PATIENT`, `DENTIST_CUSTOMER`, `COMPANY_CUSTOMER` (stored as lowercase **values**, e.g. `dentist`) |
| `TreatmentCategory` | `ana_islemler`, `ekstra_islemler` |
| `Makbuz.STATUS_*` | `draft`, `sent`, `paid` |
| `PaymentMethod` | `cash`, `card`, `transfer`, `check`, `other` |
| `MONEY_SCALE` | `Decimal("0.01")` — all monetary values quantized here |
| `RATE_SCALE` | `Decimal("0.0001")` — exchange rates |

**Enum storage gotcha:** `SQLEnum(..., values_callable=...)` stores lowercase values. Databases created before that change hold member *names* (`DENTIST`); migration `20261016_01` rewrites them. Always run `flask --app run:app db upgrade` after pulling.

### `Settings` keys of note

`clinic_*`, `tax_id`, `whatsapp_session_id`, `whatsapp_phone_number`, `whatsapp_auto_send_makbuz` (monthly auto-send toggle), `whatsapp_payment_reminders` (daily overdue reminders toggle), `makbuz_auto_run_date` / `makbuz_auto_send_run_date` (once-per-day claim guards).

---

## Background jobs (APScheduler, in-process)

| When | Job |
|---|---|
| 1st of month 06:00 | Generate previous month's statements for active doctors with work orders |
| 1st of month 09:30 | Auto-send via WhatsApp (only if toggle on and WhatsApp connected) |
| Daily 10:00 | Payment reminders (toggle; statements `sent` ≥ 15 days, 7-day cooldown) |
| Daily 02:00 | `scheduled_backup` → `data/backups/` |
| Sunday 03:00 | Purge old `LoginAttempt` rows |
| 1st of month 03:30 | Purge `AuditLog` older than `AUDIT_RETENTION_DAYS` |

The scheduler only runs while the app process is up. For guaranteed backups also schedule `flask --app run:app db-tools backup` via cron/launchd. On macOS, `bash scripts/install_backup_schedule.sh` installs a LaunchAgent that runs it daily at 02:15 even when the app is closed (`--uninstall` removes it).

---

## Design system

All tokens live in `app/static/css/style.css` `:root`.

**Colours**
| Token | Hex | Usage |
|---|---|---|
| `--ink-950` | `#102e3a` | Primary text, headings |
| `--ink-800` | `#244653` | Secondary text |
| `--ink-600` / `--ink-400` | `#58717b` | Muted / label text |
| `--canvas` | `#f4f7f7` | Page background |
| `--surface` | `#ffffff` | Cards, topbar |
| `--line` | `#dce8e9` | Borders |
| `--aqua-700` | `#0b6f70` | Primary action, active nav, icons |
| `--aqua-600` | `#20a6a2` | Hover |
| `--aqua-500` | `#39bfb3` | Focus ring fill, gradient |
| `--aqua-100` | `#def5f1` | Tint backgrounds |
| `--sky-500` | `#35afd0` | Exchange-rate strip, secondary accent |
| `--coral-500` | `#e27c67` | Aging bar, destructive |
| `--amber-500` | `#d8a03b` | Warnings |
| `--success-500` | `#176a4a` | Success states |
| `--danger-500` | `#cf5b62` | Error states |
| `--report-invoice` | `#39758c` | Report bar — issued |
| `--report-collected` | `#278468` | Report bar — collected |

**Layout**
- `--sidebar-width: 224px` (fixed left, desktop)
- `--topbar-height: 64px` (fixed top)
- `--radius-sm: 8px` / `--radius-md: 12px` / `--radius-lg: 18px`
- `--shadow-sm` / `--shadow-md`

**Typography**
- Body: `Manrope` (variable, 200–800), self-hosted at `vendor/fonts/manrope-variable.ttf`
- Display / headings / brand: `Familjen Grotesk` (variable, 400–700), self-hosted
- Bootstrap primary overridden to `--aqua-700`

**Component patterns**
- `.metric-card` — KPI tiles with decorative circle `::after`, `.metric-icon`, `.metric-label`, `.metric-value`
- `.rate-strip` — exchange-rate context strip with `.rate-strip-icon`
- `.page-eyebrow` — uppercased aqua section label above page titles
- `.report-trend-row` — 3-column grid: label / bar / value
- `.aging-row` — receivables aging rows with coral progress bar

---

## Technology stack

- **Python 3.13 / 3.14** (CI runs 3.13)
- **Flask + Flask-Login + Flask-WTF + Flask-SQLAlchemy**, APScheduler
- **SQLite** via SQLAlchemy 2, Alembic/Flask-Migrate; `Numeric` columns for all money
- **Jinja2 + Bootstrap 5** (self-hosted) + custom design system
- **fpdf2** for Turkish PDF output
- **OpenPyXL** for Excel import of treatment catalogue and doctors
- **Neonize** for WhatsApp Web protocol (no paid API)
- **Gunicorn** production server — **must run with `--workers 1`** (WhatsApp session + APScheduler are in-process)
- **Pytest + branch coverage ≥ 90 %**, **ruff** (lint + format) and **mypy** are CI gates, Playwright Chromium e2e

---

## Authorization model

Defined in `app/authz.py`. Two roles:

- `admin` — full access (`*`)
- `staff` — `clinical.view/edit`, `billing.view/edit`, `reports.view`, `messaging.use`

Admin-only: deleting parties, makbuz and individual payment entries, un-marking paid (`billing.cancel_makbuz`), all settings, KVKK export/anonymise, `settings.manage`.

---

## Goals and non-goals

**Goals:**
1. Complete monthly cycle for a Turkish orthodontic lab: work order entry → monthly account statement → WhatsApp delivery → collection recording → carried-over debt
2. TRY statements with correct KDV/carried-over maths; EUR/USD catalogue pricing with live rates
3. KVKK compliance: audit log on all mutations, data export per person, anonymisation with open-balance guard
4. Operate reliably for a small team on SQLite; preserve doctor debt entry, partial collection, and the existing card interactions
5. Integrate e-fatura through the owner-selected external provider API once its documentation is supplied. Internal `/api/v1` calls require a browser session; no public token service.

**Non-goals:**
- Multi-clinic / multi-tenant
- PostgreSQL / high-concurrency scale
- Appointment scheduling or clinical workflow beyond treatment cataloguing
- Paid WhatsApp Business API
- Issuing application access tokens or selling a public API service

---

## Key operational commands

```bash
# Dev
FLASK_DEBUG=true python run.py            # http://127.0.0.1:5001

# Schema upgrade (run after every pull)
flask --app run:app db upgrade

# Admin / maintenance
flask --app run:app db-tools seed
flask --app run:app db-tools reset-password --username admin
flask --app run:app db-tools backup       # verified backup -> data/backups/
flask --app run:app refresh-exchange-rate
flask --app run:app purge-expired-audit-logs

# Quality gates (same as CI)
ruff check app/ tests/ migrations/ run.py
ruff format --check app/ tests/ migrations/ run.py
mypy app
pytest -m "not e2e" --cov=app --cov-fail-under=90
pytest -m e2e --browser chromium

# Production
gunicorn --workers 1 --bind 0.0.0.0:8000 "run:app"
```

---

## Turkish-language specifics

- All UI text, navigation labels, flash messages, and form labels are in **Turkish**.
- Search uses `tr_fold`: İ/ı→i, Ş/ş→s, Ğ/ğ→g, Ü/ü→u, Ö/ö→o, Ç/ç→c (registered as `tr_fold` SQLite function).
- Sorting uses `tr_sort_key` for correct Turkish alphabet order.
- Live search on the doctor list uses `?partial=1` to return only the `parties/_results.html` fragment.

---

## Security & data protection

- CSRF on all forms; bcrypt passwords; SMTP password Fernet-encrypted with `ENCRYPTION_KEY`
- Login lockout on failed attempts (`LoginAttempt`); `AuditLog` on every ORM create/update/delete
- CSP / `X-Content-Type-Options` / Referrer-Policy / Permissions-Policy on every response; HSTS only when `FORCE_HSTS=true`
- No third-party CDN calls at runtime
- Production refuses to start if `SECRET_KEY` or `ENCRYPTION_KEY` is missing, < 32 chars, or a placeholder
- **`data/` holds real doctor names and phone numbers. It is git-ignored and must never be committed or pushed.** Backups in `data/backups/` are equally sensitive.
- **No real customer data in source, ever.** `app/models/seeds.py` and all tests must use fictional data only: phone numbers in the fictional `+90 555` range, invented names. This applies to the whole git history — a value that was committed once is leaked permanently and only removable by rewriting history.
- `pre-commit` enforces this. `scripts/check_no_pii.py` rejects a commit containing a Turkish mobile number outside `+90 555`, a bcrypt hash, or a SQLite file. Run `pre-commit install` once per clone. Tests and fixtures put real-looking numbers in files; that is the rule being enforced.
