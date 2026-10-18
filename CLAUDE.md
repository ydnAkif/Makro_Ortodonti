# Makro Ortodonti — Codebase Guide (v8.0.0)

## What this application is

**Makro Ortodonti** is a private-clinic operations application for a Turkish orthodontic lab. It manages the monthly billing cycle between the lab and its referring dentist customers: work orders (iş emirleri) for orthodontic appliances, **Aylık Hesap Özeti** (monthly account statement, stored as `Makbuz`), carried-over debt, collections (tahsilat), KDV reporting, and WhatsApp delivery of those statements.

It is not a generic clinic or hospital system. There are no appointment slots, no patient scheduling, and no insurance workflows. The primary actors are:

- **Diş hekimleri (dentists)** — `Party` rows with `party_type = DENTIST`; the lab's paying customers
- **Ortodonti hastası (orthodontic patient)** — `patient_name` text field on `WorkOrder`; the dentist's patient, not the lab's direct customer
- **Admin / Staff** — internal users operating the system

> **Deployment & go-live.** Production runs on a **Windows PC in the lab** (development happens on macOS). The lab starts using the system on **1 January 2027**: opening debts and existing work orders are imported from the owner's Excel, daily work orders are entered, statements go out via WhatsApp on the 1st of each month, then doctors' e-mail / TCKN / VKN / tax office are completed and official invoices are issued through an e-Fatura integrator. Anything platform-specific (paths, locks, schedulers, servers, fonts) must work on Windows.

> **Documents are NOT official invoices.** Statements are informational ("Aylık Hesap Özeti"); official e-fatura is planned through an external provider API selected by the owner, and is not connected yet. The owner's API request means consuming that provider API, not offering this application as an API service or issuing access tokens. UI, PDF and WhatsApp text must say so and must not call them "makbuz"/"fatura" in user-facing copy (the class/table is still named `Makbuz` for history). In everything a **doctor reads** (cari ekstre page/PDF, payment receipt PDF, WhatsApp captions) money in is "Ödeme" / "Ödenen", never "Alacak" or "Tahsilat" — those read as the lab's debt. Internal staff actions keep "Tahsilat".

> **Desktop only.** This is a desktop application (lab Windows PC, a wide browser window). There is no mobile layout: no phone top bar/bottom nav, no 390 px card views, no mobile e2e tests (`body` has `min-width: 1024px`). Do not add mobile CSS or mobile tests. The only phone-facing page is the doctor portal (`.portal-*`). An APK may come much later and will be planned separately.

## Testing policy (read before running or writing tests)

The full suite takes minutes; running it after every small step wastes the owner's time.

- **While working, run no tests by default.** Make the change, check it in the browser (demo DB) when it is visible there.
- **At the end of a task, run only the tests for the files you touched:** `pytest -n auto tests/test_x.py -k keyword`. Do not run e2e unless the change is about browser behaviour.
- **Full suite only before a release/commit the owner asks for:** `pytest -n auto -m "not e2e"` (parallel, about 1 min), e2e only if UI changed.
- **Do not write a new test for every change.** Add a test only for money/balance/KDV/receipt rules, data-loss risks or a bug that actually happened. No tests for copy, CSS, markup structure or coverage padding. Prefer extending an existing test file over creating `test_vXX_*.py`.
- A scratch randomized check of the money rules (work orders, edits, payments, voids, KDV toggles; invariants: `party_balance == balances_for == ledger closing`, receipt = sum of parts, billed − paid = balance) is a better use of time than many small tests.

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
| `app/services/makbuz_account_service.py` | Statement maths: carried-over balance, KDV, `record_payment` / `record_opening_balance_payment` (each creates one numbered `Receipt`), doctor-level `record_party_payment` + `party_open_accounts` / `allocate` (preview in the same order), `void_receipt`, reference `party_balance` and grouped single-query `balances_for(party_ids)` |
| `app/services/ledger_service.py` | Doctor cari ekstre: dated debit/credit lines (work orders, monthly KDV, receipts) with running balance; closing balance equals `party_balance`. The monthly KDV line is dated on that month's **last work order date** (not month end), otherwise a range ending mid-month shows the payment without the KDV |
| `app/services/month_close_service.py` | Ay kapanışı: missing statements, pre-send checks (no phone, > 2× 3-month average, ₺0 with work, KDV doctor without KDV), drafts, last failed send per statement |
| `app/services/migration_import_service.py` | Go-live Excel import: header-alias column detection per sheet, `build_plan` (dry run, duplicate key = doctor+date+patient+total) → `apply_plan` (one `generate_makbuz` per doctor-month); `template_workbook` |
| `app/services/cashflow_service.py` | Cash-flow board: monthly collections, target, receivables aging and 30-day forecast from the lab's own historical collection rates |
| `app/services/document_pdf_service.py` | Receipt (tahsilat fişi) and ledger PDFs |
| `app/services/work_order_items.py` | `line_items(wo)`: frozen itemised TRY lines first; legacy fallback uses stored rates and explicit price adjustments. New/changed pricing captures the lines once. Used by every doctor-facing PDF and the statement page — never show separate Aparey/Ekstra columns to doctors |
| `app/services/http_utils.py` | `content_disposition` / `pdf_response` — RFC 5987 filenames; **never write a raw Turkish filename into a header** (latin-1 only) |
| `app/services/makbuz_send_queue.py` / `bulk_message_queue.py` | Background WhatsApp batch sending (inter-doctor delay) |
| `app/services/whatsapp_service.py` | Neonize integration, QR connect flow, message formatting |
| `app/services/reports_service.py` / `reports_pdf_service.py` | Period receivables, aging, KDV doctors report |
| `app/services/scheduler_service.py` | APScheduler jobs (monthly statements, auto-send, reminders, backup, purges) |
| `app/services/backup_service.py` | Verified SQLite backups into `data/backups/` (keeps 30) |
| `app/services/exchange_service.py` | Frankfurter/ECB + TCMB fallback rate fetch |
| `app/services/search_service.py` | `tr_fold` / `tr_sort_key` Turkish-aware search & sorting |
| `app/static/css/v6.css` | **Design system** — the only stylesheet; all tokens live in its `:root` / `[data-bs-theme="dark"]`. Since v8.1 every component is defined in exactly one of 24 numbered sections listed in the header index: edit the existing rule there, never add a second copy or a "vX overrides" block at the end |

Routes: `parties.py` (doctor CRUD, workspace tabs, notes, selected export), `work_orders.py` (work orders, copy, undo and exports), `party_imports.py` (doctor import, go-live import and doctor-info preview/confirmation), `ledger.py` (cari ekstre + PDF/WhatsApp), `makbuzlar.py` (statements/month close), `payments.py` (collections/receipts/void), `notifications.py` (persistent centre/read state), `einvoices.py` (provider-free preparations), `whatsapp.py`, `reports.py`, `treatments.py`, `settings.py`, `privacy.py`, `api.py`, `health.py`, `portal.py`. Public URLs under `/parties` remain unchanged. Removed in v6.1 as unreachable: the other `/api/v1/*` endpoints and PDF job queue, `/patients/*` redirects, bulk statement generate/delete, settings reset/purge.

---

## V7.5 daily workflow contracts

- Preserve animations, the alert/activity notification centre, command palette and keyboard shortcuts: the owner explicitly likes them.
- Daily activity is a business feed, not raw ORM output. Never show catalogue JSON, internal setting keys or technical entity names. Keep the complete AuditLog in the admin privacy view.
- Audit creation identities are filled after flush; human context is saved in `_context` within changes_json. Old logs use the surviving source record as a fallback; missing history is never fabricated.
- Same-request receipt allocations and order-triggered summary changes collapse into their primary business action. Independent requests remain separate.
- Notification read POSTs retain CSRF and per-user state; JSON responses update both visible/hidden docks. Successful refresh stores `notifications_last_checked_at`; no timestamp means no completed check.
- Payments default to doctor rows; expanded periods show their own outstanding only, plus opening debt once. Period bulk operations remain under a disclosure. Year filters describe displayed balances; the doctor collection form retains its full-account allocation rules.
- 7.5 added no migration. v8 adds `20261019_01` (`feature_usage`, the usage counter); run `flask --app run:app db upgrade`.

## V8 contracts (read `docs/V8.md`; next steps in `docs/V8_1_PROMPTS.md`)

- **Usage counter** (`app/services/usage_service.py`, `/settings/kullanim`, admin only): every successful authenticated GET/POST counts per endpoint/method/day in memory and is flushed to `feature_usage` at most once a minute on its own connection (never inside the request transaction; not audited). `app.js` posts allowlisted UI events (`ui:palette`, `ui:shortcut`, `ui:theme`, `ui:columns`, `ui:notifications`, `ui:shortcuts-help`) to `/settings/kullanim/olay`. The report lists every registered route, so never-used screens show up with 0. Use it before removing features; no personal data is stored. Setting `usage_tracking` (`true` default / `false`, Ayarlar > Sistem) turns all counting off; `tracking_enabled()` caches it for 30 s.
- **Notifications:** overdue debt is one summary alert (`overdue:summary`, all active doctors, not just the top 10 debtors); missing statements use kind `makbuz`; a re-activated alert gets a new `created_at`. The bell sound plays only when the unread count rises above the last count heard (localStorage per user), never on every page load.
- **E-mail (SMTP):** `email_service._settings()` reads the Settings screen and falls back to `.env` `SMTP_*`; port 465 uses `SMTP_SSL`, 587/25 use STARTTLS; spaces are stripped from Gmail app passwords; SMTP errors are shown in Turkish (Gmail needs a 16-character app password, not the account password); an undecryptable stored password gives a clear message instead of a crash. Settings → E-posta has "Test e-postası gönder" (`settings.send_test_email`). Only monthly statements are e-mailed.
- **Invoice drafts:** Faturalanacaklar has a draft preview page (`einvoices.draft`, rendered from the stored JSON) and "Tümü için taslak hazırla" (`einvoices.prepare_all` → `prepare_many`, one savepoint per period, skips doctors with missing info and lists them). Setting `einvoice_auto_mode` = `manual` (default) / `monthly` (scheduler prepares the previous month after generating statements on the 1st) / `payment` (`record_payment` prepares drafts for the periods a receipt touched; never blocks the payment). Drafts only; no integrator.
- **Payment allocation (v8):** doctor-level collections (`record_party_payment` → `record_payment(..., oldest_first=True)`) pay opening debt first, then the oldest open month up to the newest; `party_open_accounts` previews the same order. The period-specific legacy flow (`mark_paid`) keeps "this period → older months → opening debt".
- **Tahsilat screen:** `payments/_overview.html` = one search (filters the list), three KPIs, debtor list (`.debtor` wrapper: `<details>` row + the "Tahsilat al" link outside `<summary>`, no nested interactive controls) and receipts tab. The period bulk table and `/payments/pending/bulk` were removed. The doctor collect form lists "Ödenecek işlemler" (`_open_work`).
- **Confirm dialogs:** `prepareConfirmModal` derives the kind from the action/button (danger button or delete/void URL → delete; email → send; WhatsApp/send → whatsapp), never from words in the message. Use `data-confirm-kind`/`-title`/`-btn` to override.
- **Settings:** `settings_service.NUMBER_SETTINGS` (`overdue_alert_days`, `reminder_after_days`, `reminder_cooldown_days`, Jinja `setting_days()`), `notification_sound`, alerts/system/reset sections. Restore always takes a safety backup first and runs `flask_migrate.upgrade()` afterwards (`restore_with_safety`); `/settings/backup/upload-restore` accepts a `.db`; `/settings/klasorler` lists folders only for the mirror-folder picker. `reset_service` wipes operational data after a verified backup (confirm phrase SIFIRLA).
- Removed from forms: work-order KPI boxes and the "Tamir / Garanti" switch (`update_work_order` keeps the stored `is_remake` when the field is absent); doctor list pages show 24 cards.
- **Received vs allocated (v8.0.1):** "Bu ay alınan ödeme" / doctor "Dönem tahsilatı" use `received_between` (receipt dates), not period allocation. Invoice drafts can belong to a receipt (`EInvoiceDocument.receipt_id`, migration `20261019_02`): `prepare_receipt_document` invoices the paid amount as KDV-inclusive (`receipt_split`); `einvoice_auto_mode=payment` uses it; voiding a receipt marks its draft stale.
- **Work order list (v8.1):** the default table view has a delete action; delete/edit from the list carry `return_url=request.full_path` so the user lands on the exact view (defter/tablo, day/month/year/all, sort, search). Cross-document view transitions only run under `prefers-reduced-motion: no-preference`, and `pageswap`/`pagereveal` swallow aborted transitions. QA log: `docs/V8_1_QA.md`.
- **Go-live import (v8.1):** `migration_import_service.doctor_key` matches names ignoring case, Turkish letters, "Dr./Dt./Diş Hekimi", punctuation and spaces; a key shared by two doctors is an error; a doctor twice in the opening sheet is an error; Excel serial and "dd.mm.yyyy hh:mm" dates parse; worded amounts are errors (never 0); the preview warns when a doctor has both opening debt and imported work (double-count risk). Checklist: `docs/GECIS.md`.
- **Collected periods:** work orders in a period with collections can still have patient name and notes corrected; date, items and prices stay locked. `generate_makbuz` keeps a collected period's saved KDV choice and rate even if the doctor's `applies_kdv` changed later.

## V7.3 integrity contracts

- Read `docs/V7_3.md` before editing pricing, collections or delivery. Migration `20261018_05` adds frozen pricing, separate EUR/USD rates, receipt sequence/void metadata, preparation source digests and dispatch leases.
- Opening an order never reprices it. Only explicit recalculation or user pricing/date edits change its snapshot. Preserve old text-based prices.
- Cancelling a receipt removes allocation effects but keeps its number, amounts and cancellation metadata. Cash totals and last-payment views exclude `voided_at` rows; history/PDF label them cancelled.
- The main collection form uses `record_party_payment(request_key=...)` to reject duplicate requests.
- Saved period VAT is authoritative. New periods still default to 10%. Unknown FX is not 1:1; USD pricing rates are not EUR reporting rates.
- Monthly delivery state lives in `DispatchRun`. Busy/failed batches retry; sent summaries are excluded; expired leases recover within the seven-day window.
- E-invoice preparations require a matching source digest. No real provider is configured.
- Paginate orders in SQL; only downloads load all filtered rows.

## Domain model quick reference

### Core flow (current — v3)

```
Party (DENTIST)
  ├─ previous_balance            opening debt ("devreden borç" seed)
  ├─ PartyPayment                part of a collection applied to opening debt
  ├─ Receipt (TF-YYYY-NNNNN)     one row per money-in event; its MakbuzPayment /
  │                              PartyPayment parts share receipt_id and are voided together
  └─► WorkOrder                  appliance built for a patient; price in TRY
        └─► Makbuz               monthly statement per dentist (unique party+year+month)
              ├─ MakbuzPayment   the part of a collection applied to this month
              └─ MakbuzSendLog   each WhatsApp delivery attempt
```

- Money is **TRY-primary** in the active flow: `WorkOrder.total_price`, `Makbuz.subtotal/vat_amount/grand_total`. `exchange_rate_applied` records the rate used when pricing from the EUR/USD catalogue. Rates (`ExchangeRate`) come from Frankfurter/ECB with TCMB fallback.
- **KDV rule (critical):** KDV (`VAT_RATE`, 10 %) applies **only to the current month's `subtotal`**. Carried-over balance and opening debt never get KDV added again. `Party.applies_kdv` marks doctors for whom KDV is applied (used by the KDV doctors report).
- Statement breakdown shown everywhere (UI, PDF, WhatsApp): this month's work → this month's KDV → this month's total → carried-over debt → total payable.
- **Receipts (v6):** a payment is allocated current month → older open months (oldest first) → opening debt, and every part points at one `Receipt`. Undo is always per receipt (`void_receipt`); never delete a single part. Since v7.3 the Receipt itself is retained as voided, with immutable allocation history. Rows created before v6 were linked by migration `20261018_01` (v5 split rows grouped by doctor/date/method/created_at).
- **Paid periods are locked:** `generate_makbuz` refuses to lower a period's total below what was collected, and changing `Party.applies_kdv` only re-prices periods without collections. Otherwise the capped `collected_amount` silently drops money.
- No draft/approval step: work orders hit the balance immediately. `Makbuz.STATUS_DRAFT` still exists as the initial value; `sent` = delivered via WhatsApp (does **not** lock editing); `paid` = fully collected. A statement with `MakbuzPayment` rows cannot be deleted until those movements are removed.

### Legacy EUR invoice design (removed)

`Invoice`, `InvoiceItem`, `Payment`, `Patient`, `PatientTreatment`, `app/services/invoice_service.py` and `app/services/pdf_service.py` belonged to the pre-v3 EUR invoice design and have been **removed**: migration `20261016_02` drops the tables and `Base.metadata` no longer defines the models. Patient-like records are now `Party` rows with `party_type = PATIENT`; `/patients/*` redirects were removed in v6.1. Reports read `Makbuz`/`WorkOrder`/`Party` only. Do not reintroduce these models.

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

`clinic_*`, `tax_id`, `whatsapp_session_id`, `whatsapp_phone_number`, `whatsapp_auto_send_makbuz` (monthly auto-send toggle), `whatsapp_payment_reminders` (daily overdue reminders toggle), `makbuz_auto_run_date` (monthly draft-generation guard, value `YYYY-MM`); `makbuz_auto_send_run_date` is legacy-only; monthly send leases now live in `DispatchRun`, `payment_reminder_run_date` (daily), `monthly_collection_target` (cash-flow target, TL), `backup_mirror_dir` (second backup folder, e.g. iCloud Drive), `portal_enabled`.

---

## Background jobs (APScheduler, in-process)

| When | Job |
|---|---|
| 1st of month 06:00 (+ catch-up) | Generate previous month's statements, once per month |
| 1st of month 09:30 (+ catch-up until day 7) | Auto-send via WhatsApp (toggle on and WhatsApp connected), once per month |
| Daily 10:00 (+ catch-up after 10:00) | Payment reminders (toggle; statements `sent` ≥ 15 days, 7-day cooldown), once per day |
| Daily 02:00 (+ catch-up when newest backup > 26 h) | `scheduled_backup` → `data/backups/`, then copied to `backup_mirror_dir` if set |
| Every 15 min, first run 90 s after start | `_catch_up`: re-runs the guarded jobs above so a closed desktop app does not miss them |
| Daily 08:30 | Exchange-rate refresh |
| Sunday 03:00 | Purge old `LoginAttempt` rows |
| 1st of month 03:30 | Purge `AuditLog` older than `AUDIT_RETENTION_DAYS` |

`SCHEDULER_ENABLED=false` disables all jobs — use it whenever the app runs against a demo/copy database, otherwise catch-up backups of that database land in the real `data/backups/` and push real backups out of the 30-file window. On macOS the launchd agent (`bash scripts/install_backup_schedule.sh`) guarantees a nightly backup while the app is closed; **the Windows equivalent is in `scripts/windows/`**: Waitress startup at login and an independent 02:00 backup task. Follow `docs/WINDOWS.md`; target-machine acceptance is still required.

## Design system (v7 workspaces; stylesheet name remains v6.css)

The deployed UI uses neutral white/cool-gray surfaces and an indigo accent. An unadopted Stitch design proposal is archived in `docs/arsiv/DESIGN_onerisi.md`. The only stylesheet is `app/static/css/v6.css` (Bootstrap 5 stays for grid, modals, dropdowns). Every colour is a token; components never use raw colours. Dark mode redefines the same tokens under `[data-bs-theme="dark"]`; with no stored preference the theme follows the OS.

**Colour tokens (light)**
| Token | Hex | Usage |
|---|---|---|
| `--bg` / `--bg-sidebar` | `#f8fafc` / `#f1f5f9` | Neutral page and sidebar |
| `--surface` / `--surface-sunken` | `#ffffff` / `#f8fafc` | Cards / table heads, inset areas |
| `--line` / `--line-strong` | `#e2e8f0` / `#cbd5e1` | Borders |
| `--ink` / `--ink-2` / `--muted` / `--faint` | `#0f172a` / `#334155` / `#64748b` / `#94a3b8` | Text scale |
| `--accent` (+ `-hover`, `-soft`, `-ink`) | `#4b3fdc` | The single brand accent: primary actions, active nav, focus |
| `--pos` / `--pos-soft` | `#0f7a57` | Money in (tahsilat, alacak), healthy states |
| `--neg` / `--neg-soft` | `#bf3a2b` | Open balance, overdue, destructive |
| `--warn` / `--warn-soft` | `#a8640a` | Attention chips |
| `--chart-1..4`, `--chart-track` | | Charts (bars, Chart.js reads them via `getComputedStyle`) |

PDFs mirror the palette in `app/services/base_pdf.py` (the `AQUA*` attribute names are kept for compatibility; their values are the accent).

**Type & layout**
- System font stack (`-apple-system` / SF Pro on macOS); no web fonts are downloaded. All money uses tabular numerals.
- Fixed left sidebar `--sidebar-width: 252px` holding brand, ⌘K search, navigation, user menu and theme toggle; no top bar, no mobile navigation.
- Radii `--radius-xs/sm/md/lg` = 5/8/11/16 px; shadows `--shadow-xs/sm/md`.

**Component patterns**
- `.page-head` (+ `.page-eyebrow`, `.page-title`, `.page-lede`, `.page-actions`) — page header
- `.stat-strip` — KPI row; cell modifiers `.is-positive`, `.is-balance`, `.is-accent`; `.summary-line` is the older equivalent
- `.panel`, `.work-panel` (+ `__header`) — surfaces; `.toolbar-panel` for filter bars
- `.segmented` / `.list-tabs` / `.period-switch` — segmented controls
- `.today-chip` (`.is-warn`, `.is-ok`) — dashboard agenda
- `.bar-chart`, `.meter`, `.bucket-row` — CSS charts (cash flow)
- `.ledger-table` — cari ekstre rows by kind (`.is-work`, `.is-vat`, `.is-payment`, `.is-opening`)
- `.party-card-item` with `.party-card-balance-band` — doctor cards (hover lift −3 px is asserted by e2e)
- Money is Turkish-formatted everywhere: `app/services/formatting.py` (`format_tl` → `₺1.234,56`, `-₺280,00`; `format_number`). Jinja: `|tl`, `|tl(0)`, `|num(4)`; globals `pct_change`, `wo_vat`, `line_items`; `has_permission(user, perm)`. Never write `"{:,.2f}"` or `f"{x:,.2f}"` for display
- `components/stats.html` → `stat(label, value, note, icon, href, tone, trend, ...)` is the only KPI cell; tones `positive|balance|accent|warn`, other cells rotate `--tint-1..4`. `[data-tip]` shows a tooltip bubble
- `.wo-day` / `.wo-item` / `.wo-chip` — day-grouped work order book; `.btn-icon` — quiet icon buttons
- `.collect-grid`, `.allocation-list`, `.quick-amount` — collect screen; `.receipt-totals` — statement-style totals
- `.close-steps` (`.is-current`, `.is-done`, `.is-warn`) — month close stepper; `tr.is-flagged`, `.close-issue`
- `[data-party-picker]` (app.js) — reusable Turkish-folded doctor combobox fed by a `<script type="application/json">`
- Motion (end of v6.css + `window.MakroMotion` in app.js): entrance `rise-in`/`fade-in` on `main > *`, cards, rows; count-up on `.stat-strip strong`; `[data-celebrate="payment|connected"]` confetti; success alerts auto-close (6 s), flash category `undo` renders a "Geri al" form; POST submit buttons get `.is-busy` and block double submit. All of it is off under `prefers-reduced-motion` (e2e runs with `reduced_motion="reduce"`). Static assets are versioned `?v={{ asset_version }}` (version + file mtime) — keep it so changes are not hidden by the browser cache

## V7 workspace contracts

- Read `docs/V7.md`, `docs/V7_QA.md` and `docs/WINDOWS.md` for shipped behaviour and untested go-live checks.
- Domain blueprints: `parties.py` owns doctor CRUD/workspace/notes; `work_orders.py`, `party_imports.py`, `ledger.py` own extracted routes. Endpoint namespaces changed; all public URL paths stay the same. Templates/API use the new namespaces.
- Doctor tabs are `?sekme=ozet|isler|ekstre|odemeler|bilgiler`; old year/month/search links default to the work tab. A sticky account card shows global balance and latest receipt. Do not put a second unscoped collection link beside it.
- `components/data_table.html` is the shared doctor/order/statement table: allowlisted server sorting with `?sirala=`, browser column preferences, row selection and a bulk bar. Order table is default; `?gorunum=defter` retains the daily book.
- Dashboard columns must not stack two right-side panels and leave an empty left column. Charts follow the orders/receivables row; recent receipts are a separate compact grid. An e2e geometry check protects this.
- `Notification` + `NotificationRead` persist operational alerts and per-user reads. `refresh_notifications()` runs with scheduler catch-up or explicit POST refresh; no notification state goes into Settings.
- `Party.quick_note` (280 chars) and `reminder_date` are cleared on anonymisation. Doctor-info Excel uses header aliases, preview + explicit confirmation and a digest to reject stale previews. No actual doctor data belongs in fixtures or screenshots.
- Prepared e-invoices use only current-month subtotal + KDV. `EInvoiceDocument` is an unsent JSON preparation; it is not an official invoice, XML validation or integrator. Taxpayer registration must be queried, never guessed from identifier length.
- Fresh-database adoption uses current metadata in the original migration. New migrations must tolerate already-present current columns/tables as well as upgrading old production schemas. Test both fresh installation and a backup-copy round trip.
- Demo/test startup must isolate `DATABASE_URL`, `BACKUP_DIR` and `WHATSAPP_SESSION_DIR`, with `SCHEDULER_ENABLED=false` and `WHATSAPP_AUTO_CONNECT=false`. The factory creates only the configured SQLite parent directory.

## Technology stack

- **Python 3.13 / 3.14** (CI runs 3.13)
- **Flask + Flask-Login + Flask-WTF + Flask-SQLAlchemy**, APScheduler
- **SQLite** via SQLAlchemy 2, Alembic/Flask-Migrate; `Numeric` columns for all money
- **Jinja2 + Bootstrap 5** (self-hosted) + custom design system
- **fpdf2** for Turkish PDF output
- **OpenPyXL** for Excel import of treatment catalogue and doctors
- **Neonize** for WhatsApp Web protocol (no paid API)
- **Single process only** — WhatsApp session and APScheduler are in-process. Gunicorn (`--workers 1`) works on Linux/macOS but **not on Windows**; the lab PC uses `serve.py` with Waitress (one process, four threads). Neonize/WhatsApp and PDF fonts have not been verified on Windows yet.
- **Pytest + branch coverage ≥ 80 %**, **ruff** (lint + format) and **mypy** are CI gates, Playwright Chromium e2e

---

## Authorization model

Defined in `app/authz.py`. Two roles:

- `admin` — full access (`*`)
- `staff` — `clinical.view/edit`, `billing.view/edit`, `reports.view`, `messaging.use`

Admin-only: deleting parties and monthly statements (`billing.delete_makbuz`), voiding receipts / payment parts (`billing.delete_payment`), un-marking paid (`billing.cancel_makbuz`), all settings incl. the cash-flow target, KVKK export/anonymise, `settings.manage`. Templates hide these controls with `has_permission`; routes enforce them.

---

## Goals and non-goals

**Goals:**
1. Complete monthly cycle for a Turkish orthodontic lab: work order entry → monthly account statement → WhatsApp delivery → collection recording → carried-over debt
2. TRY statements with correct KDV/carried-over maths; EUR/USD catalogue pricing with live rates
3. KVKK compliance: audit log on all mutations, data export per person, anonymisation with open-balance guard
4. Operate reliably for a small team on SQLite; preserve doctor debt entry, partial collection, and the existing card interactions
5. Integrate e-fatura through an owner-selected integrator (özel entegratör; the app never talks to GİB directly). Internal `/api/v1` calls require a browser session; no public token service.

**e-Fatura decisions so far (2026-10-17):**
- Official invoices only for doctors with `Party.applies_kdv`; others keep receiving the informational statement.
- Integrator not chosen yet; it **must work from a dynamic IP** (API key/token auth, no static-IP whitelist). Turkcell e-Şirket was recommended (public REST + OpenAPI, self-service test key); Paraşüt is the alternative if the accountant already uses it.
- Architecture: a provider-neutral core (UBL-TR document, numbering, ETTN/status storage, e-Fatura vs e-Arşiv decision via mükellef query, which doctors/months to invoice) plus one thin adapter per integrator. **Never ship an adapter that has not issued a real invoice in that integrator's test environment** (v5 removed an unverified Luca adapter for this reason). Migration `20261018_04` renames the `makbuzlar.luca_*` fields to `einvoice_*`, preserving values. `einvoice_service.py` contains a UBL-TR preparation model, atomic annual numbering and the `EInvoiceProvider` protocol; no real adapter or signed/schema-validated XML exists.
- Owner confirmed (2026-10-18): KDV is 10 % and monthly batch invoicing is acceptable.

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
pytest -n auto -m "not e2e" --cov=app --cov-fail-under=80   # parallel, only before release
pytest -m e2e --browser chromium                              # only when UI behaviour changed

# Production (Linux/macOS; Windows uses serve.py and scripts/windows/)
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

---

## Working with the owner

- The owner uses the app daily and gives feedback in Turkish as short requests ("şurası şöyle olsun"). Treat each as a concrete change: reproduce or locate it, fix it, verify it (tests + a look in the browser/PDF), and say plainly what changed and what was not verified. Reply in Turkish.
- Visual or data checks never run against `data/makroortodonti.db`: use a scratch demo DB (`DATABASE_URL=...`, `SCHEDULER_ENABLED=false`, fictional seed data). Try migrations on a `.backup` copy of the real DB and compare balances before/after. The owner runs `db-tools backup` + `db upgrade` on the real DB themselves.
- Commit or push only when asked; there is a single branch, `main`.
