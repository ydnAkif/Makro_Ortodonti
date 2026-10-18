# Design System: Makro Ortodonti — Kontur for Google Stitch

> A screen-generation brief for a Turkish orthodontic laboratory's daily work and accounts. Use this document when generating or extending screens in Google Stitch.
>
> **Source and scope:** Derived from the local V7 templates, `app/static/css/v6.css`, `CLAUDE.md`, and the desktop/mobile references in `docs/images/v7-*.png`. No remote Stitch project was inspected. The existing interface uses warm stone surfaces, indigo accents, and system fonts. The neutral Zinc palette, muted teal accent, and Geist pairing below are a **proposed Stitch direction**, not a description of CSS already implemented. This document does not change the application.

> **How to use:** Supply this file with the requested screen name and fictional source data in Stitch. Use it as the visual contract for generated screens; use `CLAUDE.md` and `docs/V7.md` for domain behaviour. Existing screenshots explain the workflows and information hierarchy. Apply the proposed palette and typography consistently instead of mixing them with the screenshots' indigo theme. Generate only the requested screens; do not invent backend capabilities or rewrite accounting rules.

## 1. Visual Theme & Atmosphere

Kontur should feel like a carefully arranged laboratory ledger: precise, quiet, dependable, and immediately useful. Fine rules, aligned figures, restrained surface depth, and generous separation between tasks establish its character. Clinical clarity comes from order and typography rather than medical stock imagery.

Design for staff who repeatedly enter work orders, review dentist balances, record collections, and close the month. Dentists are the laboratory's customers; patient names belong to work orders. This is an operations workspace with financial records, not an appointment calendar or hospital system.

- **Density: 6/10 — Daily App Balanced.** Compact records inside comfortably separated work areas. Put useful information above the fold without crowding controls.
- **Variance: 5/10 — Offset Asymmetric.** A broad working column and narrow account rail; unequal panels organized by task priority. Keep records themselves predictable.
- **Motion: 4/10 — Restrained Fluid CSS.** Small, weighted responses and brief entrances. Working indicators may loop softly while an operation is active.
- **Visual signature:** a thin active-navigation rule, a disciplined ledger rhythm, and a prominent account balance with its explanatory period.

All visible product copy is Turkish, including empty states, tooltips, validation, and chart labels. Use direct phrases such as “İş emri ekle”, “Tahsilat al”, “Ekstreyi incele”, and “Bilgileri tamamla”.

Preserve these domain distinctions in every generated screen:

- Internal collection actions use **Tahsilat**. Dentist-facing money received uses **Ödeme / Ödenen**.
- Monthly documents are **Aylık Hesap Özeti**. Include “Bu belge bilgilendirme amaçlıdır; resmi fatura değildir.” on statement views and documents.
- Show the breakdown in order: this month's work, this month's KDV, this month's total, carried-over debt, total payable. Do not imply KDV is applied to carried-over debt.
- An invoice preparation view must distinguish preparation, missing information, and actual provider results. A mockup must not imply an official invoice was issued or WhatsApp was connected without supporting state.

## 2. Color Palette & Roles

Use one neutral family throughout: Zinc. Light and dark themes are semantic counterparts of the same palette. **Muted Laboratory Teal is the only brand accent**, with saturation below 80% in both themes. Its hover and soft variants are shades of that accent, not additional accents.

| Semantic role / token | Light theme | Dark theme | Visual description and use |
| --- | --- | --- | --- |
| Canvas / `--bg` | `#FAFAFA` | `#18181B` | Zinc canvas; the quiet background behind all work areas. |
| Surface / `--surface` | `#FFFFFF` | `#27272A` | Paper White / Raised Graphite; panels, menus, and account summaries. |
| Sidebar / `--bg-sidebar` | `#FFFFFF` | `#18181B` | A stable navigation rail separated by a fine structural rule. |
| Inset / `--surface-sunken` | `#F4F4F5` | `#202023` | Recessed fields, table headings, and grouped background areas. |
| Hover / `--surface-hover` | `#E4E4E7` | `#3F3F46` | Quiet row and secondary-control feedback. |
| Structural rule / `--line` | `#D4D4D8` | `#52525B` | One-pixel separators between records and sections. |
| Control boundary / `--line-strong` | `#71717A` | `#71717A` | Identifiable input and interactive boundaries; avoid using it around every panel. |
| Primary ink / `--ink` | `#18181B` | `#FAFAFA` | Charcoal Ink / Chalk; headings, record names, amounts. |
| Secondary ink / `--ink-2` | `#3F3F46` | `#D4D4D8` | Supporting labels and table content. |
| Muted ink / `--muted` | `#52525B` | `#A1A1AA` | Descriptions, dates, helper text, and metadata. |
| Laboratory Teal / `--accent` | `#2E6961` | `#8CC5BA` | The sole brand accent: primary actions, active navigation, selected tabs, focus. |
| Pressed Teal / `--accent-hover` | `#24554F` | `#A4D4CA` | Primary-button hover and active link emphasis. |
| Teal Wash / `--accent-soft` | `#E8F2EF` | `#213833` | Selected rows and small accent chips; never a full-page wash. |
| Teal Ink / `--accent-ink` | `#24554F` | `#B9DDD4` | Text on Teal Wash. |
| On accent / `--on-accent` | `#FFFFFF` | `#18181B` | Button text and icons on the solid accent fill. |
| Positive / `--pos` | `#0B6A4B` | `#4CC490` | Confirmed collections and successful operations. |
| Positive wash / `--pos-soft` | `#E2F3EB` | `#12291F` | A small success badge or payment-row marker. |
| Negative / `--neg` | `#B0321F` | `#F27B6B` | Outstanding amounts, overdue items, errors, and destructive actions. |
| Negative wash / `--neg-soft` | `#FBE8E5` | `#331B17` | Inline errors and small balance or overdue badges. |
| Attention / `--warn` | `#8A5206` | `#E7A843` | Missing information, disconnected services, and review-required states. |
| Attention wash / `--warn-soft` | `#FBF0DB` | `#2E2311` | Localized warning backgrounds. |

Positive, negative, and attention colors encode operational meaning; they are not decorative accents. Always pair them with a label and, where useful, an icon. Distinguish an ordinary open balance from an overdue balance in words.

Use neutral chart marks and one teal highlight for the selected period. Use semantic colors only when a series represents that exact state. Label series directly; use stroke or pattern differences when color alone would be ambiguous. Heatmaps use steps of the same teal hue. Missing observations show “Veri yok”, not a zero.

Use no pure black, neon, purple glow, rainbow KPI washes, or warm/cool gray mixtures. Dark mode uses surface separation and rules rather than heavy shadows. Keep normal text at a minimum 4.5:1 contrast and meaningful controls/focus indicators at least 3:1 against adjacent surfaces; verify the actual rendered combinations.

## 3. Typography Rules

Use **Geist** for headings and body, with **Geist Mono** for money, dates, receipt identifiers, and numerical comparisons. Self-host font files with Turkish glyph coverage when implementing; the proposed fonts are not currently bundled. While unavailable, use the repository's existing Windows/macOS system sans and monospace stacks. Do not introduce a runtime font-CDN dependency.

| Role | Size | Weight / leading | Treatment |
| --- | --- | --- | --- |
| Page title | `clamp(1.5rem, 1.1rem + 1.4vw, 2rem)` (24–32 px) | 650 / 1.15 | Tight tracking of `-0.025em`; left aligned. |
| Section title | `1.125rem` (18 px) | 650 / 1.35 | Weight establishes hierarchy; keep headings brief. |
| Key balance / KPI | `clamp(1.5rem, 1.2rem + 1vw, 2rem)` (24–32 px) | 650 / 1.2 | Geist Mono; stable tabular numerals. |
| Body / table record | `0.875rem` (14 px) | 400–500 / 1.5 | Primary or secondary ink; never shrink records to fit more columns. |
| Form label / button | `0.875rem` (14 px) | 600 / 1.4 | Sentence case; clear action verbs. |
| Helper / metadata | `0.75rem` (12 px) | 450–500 / 1.5 | Muted ink; supporting information only. |
| Eyebrow / group label | `0.75rem` (12 px) | 650 / 1.4 | Up to `0.06em` tracking; reserve uppercase for short groups. |

Paragraphs have a maximum line length of `65ch`; form instructions should usually stay under `55ch`. Body and input text never drop below 14 px; use 16 px inputs on phones to avoid focus zoom. At density above 7/10, all numbers must use the mono face.

Right-align comparable money columns. Use Turkish money formatting, for example `₺1.234,56` and `-₺280,00`; use `18.10.2026` for compact dates and Turkish month names in headings. Format through the existing `|tl` and `|num` helpers when implementing. Allow long figures and dentist names to wrap without hiding their meaning.

Inter, serif faces, oversized promotional headlines, gradient text, and decorative type inside data tables are excluded.

## 4. Component Stylings

**Shape and depth.** Preserve Kontur's compact radius ladder: 5 px for small details, 8 px for controls, 11 px for work panels, and 16 px for the account summary or modal. Panel padding is 20–28 px on desktop and 16–20 px on mobile. Use a one-pixel rule by default. Reserve elevation for menus, dialogs, or a summary whose hierarchy needs emphasis. A light-theme panel may use `0 1px 2px rgba(24,24,27,0.05)`; a floating menu may use `0 12px 32px -12px rgba(24,24,27,0.20)`. Dark panels rely on tonal separation.

**Buttons.** One solid teal primary action per page header or active form. Use outline or quiet text treatments for other actions. Controls are at least 44 × 44 px, with 12–16 px horizontal padding, an 8 px radius, and an optional 16 px line icon. Hover uses Pressed Teal; press moves the control down 1 px or scales to `0.98`. Destructive buttons use Negative only in their relevant context. Disabled and busy states remain readable; busy copy explains the operation, such as “Kaydediliyor…”.

**Navigation.** Keep the compact outlined brand mark and text identity. Active items have a 3 px leading teal rule, Teal Wash, and a stronger label. Collapsed navigation retains accessible names and focus tooltips. Use one consistent family of 16–20 px line icons; the repository already provides Bootstrap Icons. Decorative icons are hidden from assistive technology.

**Panels and KPI strips.** Group related financial measures within one ruled strip rather than separate colorful tiles. Neutral surfaces hold labels, a dominant figure, and a short period or source note. Semantic color belongs on the amount or a small status marker. Use border-top divisions for dense records. A whole panel is clickable only if it has one unambiguous destination and no nested interactive controls.

**Tables and ledgers.** Use a single shared pattern: caption and count, search/filter toolbar, sortable headings, optional column visibility, selection controls, sticky desktop headings, and a bulk-action bar when rows are selected. Use roughly 52–64 px record rows, 12–16 px cell padding, and restrained separators. Align text left and money right. Row hover uses Hover; selection uses Teal Wash plus a checked control. Show sort direction and selected count in text or accessible labels. Keep receipts and statement periods identifiable when a row wraps.

**Tabs and segmented controls.** Dentist workspace tabs are “Özet”, “İş emirleri”, “Ekstre”, “Ödemeler”, and “Bilgiler”. Use a 3 px underline for the active tab and preserve the tab in `?sekme=`. Period controls use “Bu ay”, “Geçen ay”, and “Yıl”, with a quiet inset track. Wrap controls on narrow screens instead of adding horizontal scrolling.

**Inputs and forms.** Place a persistent label above each input, 8 px from the field. Fields are at least 44 px tall, with a Surface fill, Control Boundary border, and 8 px radius. Separate related fields by 16 px and groups by 24–32 px. Focus uses a solid 2 px teal outline with a 2 px offset. Put actionable errors beneath the field and link them programmatically. Preserve entered values after validation. Dentist and appliance pickers support keyboard search and a visible selection; placeholders never replace labels.

**Account summary.** A narrow panel presents total open balance, last payment and date, a primary “Tahsilat al” action, a quieter “Ekstreyi incele” action, and a separate note/reminder area. State the balance scope explicitly: selected period or all periods. Keep the actual amount legible before adding trend or status decoration.

**Loading, empty, and error states.** Use skeletons that match the final rows or summary dimensions. A static label accompanies long-running activity; do not use generic circular spinners. Empty states contain a small ledger or document line illustration, one explanation, and one relevant action, for example “Henüz iş emri yok” with “İş emri ekle”. Search-empty states offer to clear filters. Inline failures explain what failed and offer a relevant retry; success messages describe the completed action. Expose async updates through a polite live region. An undo message keeps its action usable long enough to activate.

## 5. Layout Principles

**Application shell.** At widths of 992 px and above, use the existing 244 px sidebar rhythm, collapsible to 76 px. Constrain the main content to 1440 px, with 32–40 px desktop gutters. Below 992 px, use a compact mobile header, an accessible navigation drawer, and the existing five-item bottom navigation. Reserve bottom padding equal to that navigation's height plus the device safe area so it cannot cover content or focused controls.

Group desktop navigation by workflow:

- **Günlük:** Genel bakış, İş emirleri, Tahsilat al, Doktorlar.
- **Ay sonu:** Ay kapanışı, Hesap özetleri, Tahsilatlar, Faturalanacaklar.
- **Analiz:** Nakit akışı, Raporlar.
- **Ayarlar:** Katalog, WhatsApp, Ayarlar, according to user permissions.

**Opening composition.** Treat the page header as the application's hero: eyebrow or breadcrumb, compact left-aligned title, one useful context line, and one primary action. Keep its silhouette asymmetric, with actions in their own spatial zone. Use no photographic or inline-image headline in this data-heavy workspace. If a separate public landing screen is later requested, inline appliance imagery may punctuate a split headline and must move below the text on mobile; it is not part of operational screens.

**Dashboard.** Begin with “Bugün yapılacaklar”: unsent statements, debt older than 60 days, incomplete dentist information, verified backup, and WhatsApp state. Compose this as an unequal two-column task area with ruled rows or one larger priority panel, rather than five competing cards. Follow with the selected-period financial strip, a wide recent-work ledger alongside a narrower receivables list, then charts and recent receipts. Every warning leads to its resolution. Counts and trends must come from supplied data.

**Dashboard flow — required.** Due reminders, when present, sit between the task area and financial strip. The recent-work ledger and receivables list share one row. The six-month chart and daily-work heatmap start in the next row, 24–48 px below the bottom of the taller panel. Recent receipts occupy a separate compact section after the charts. Never stack receipts beneath receivables in the right column while leaving the left column empty. Do not assign large fixed heights, viewport-height panels, invisible placeholders, or excessive padding to equalize these sections. With the standard five work orders and six receivables, the gap before charts must stay below 80 px. On phones, preserve the same section order in a single column and use 20–24 px gaps.

**Dentist workspace.** Place identity and actions above the financial summary and tabs. Use `minmax(0, 1fr) 264px` for the main workspace and account rail, with a 24 px gap. The account rail may be sticky with a 24 px top offset on desktop. On mobile, put the account summary in normal flow before the detailed working section.

**Spacing and grid.** Use CSS Grid for major structure, with a spacing ladder of 4, 8, 12, 16, 20, 24, 32, and 48 px. Related controls use 8–12 px gaps; panels use 24 px gaps; major sections use 32–48 px. Build asymmetry with explicit grid tracks, never percentage `calc()` hacks. Every element has its own spatial area; sticky controls and intentional dialogs must not obscure working content.

**Responsive contract.** These are target rules for Stitch output; they tighten the current app's mobile arrangements.

- Below 768 px, every multi-column content layout becomes one column: agenda, KPI strip, forms, charts, workspace, and portal. Keep compact utility controls in a wrapping row where they fit.
- Use 16 px phone gutters and 20–24 px section gaps. Keep all actions at least 44 px in each touch dimension.
- Reformat desktop table rows as single-column labeled records, keeping sort, selection, totals, and essential row actions accessible. Preserve table semantics or supply an equivalent accessible record list.
- No page or component horizontal scrolling. Use `min-width: 0`, wrapping labels, and responsive records; do not hide overflow as a substitute for layout repair.
- Side panels and sticky summaries return to normal flow on phones. Tabs wrap; navigation labels stay understandable.
- Full-height shells use `min-height: 100dvh`, never a fixed `100vh` height. Support 200% zoom without clipped text or lost actions.
- Review at 1440 px desktop and 390 px phone in both themes, plus 768/992 px breakpoints and a 320 px reflow check. These are acceptance targets, not claims of completed implementation testing.

## 6. Motion & Interaction

Use movement to confirm navigation, input, selection, and progress. The motion should feel weighted and settle quickly.

- **Spring reference:** stiffness `100`, damping `20`. When no spring engine is present, approximate with the existing `cubic-bezier(0.2, 0.7, 0.2, 1)`; no framework migration is required.
- **Immediate feedback:** button presses and control responses take 120–180 ms. A clickable dentist card may lift 3 px on hover over roughly 180 ms; surrounding content does not move.
- **Entrances:** use 180–240 ms opacity/4 px translate reveals, staggered by 25–35 ms for the first few visible rows. Cap the whole reveal at 300 ms. Do not delay keyboard access, restart animation after every filter change, or cascade through an entire long ledger.
- **Active micro-loops:** while connecting, saving, or sending, the component's small working indicator may breathe from opacity `0.65` to `1` over 2.4 seconds, repeating until completion. Skeleton shimmer uses a translated overlay. The enclosing button, text, and numbers remain still. Settled controls have a static resting state.
- **Performance:** animate only `transform` and `opacity`. Do not animate position, dimensions, borders, or blur. Pause loops outside the viewport. Avoid continuous JavaScript timers and decorative particle effects.
- **Reduced motion:** honor `prefers-reduced-motion: reduce`; remove loops, transforms, entrance staggering, count-ups, and celebration effects. Show final values and static progress text immediately. Meaning must survive without animation.
- **Keyboard:** visible focus, logical tab order, Escape to dismiss dialogs, focus return to the trigger, and keyboard-operable menus and pickers. Preserve Ctrl/⌘ K search, `/` list search, Alt N creation, Ctrl/⌘ Enter save, and the account action's Alt Enter where supported. Show platform-appropriate shortcut hints.

## 7. Anti-Patterns (Banned)

Never generate:

- Emojis, decorative custom cursors, or inconsistent icon families.
- Inter, generic serif faces, or any serif typography in this dashboard.
- Pure black (`#000000`), neon blue/purple aesthetics, glowing buttons, oversaturated accents, or large gradient headings.
- More than one brand accent, a separate hue for every KPI, or alternating warm and cool gray families.
- Centered marketing heroes, giant greetings, stock clinical photography, or decorative inline images inside operational headings.
- Three equal feature cards across a row, repetitive card-within-card shells, or oversized 40 px corner rounding on records.
- Overlapping content, clipped amounts, obscured focused elements, or mobile horizontal overflow.
- Fake precision, invented growth, sample “99.99%”/“50%” claims, or a zero displayed in place of missing data. Valid source-backed percentages remain valid.
- Generic placeholder brands such as “Acme” or “Nexus”, or names such as “John Doe”. Use explicitly fictional Turkish demo records; never copy real patient or dentist data into prompts.
- Promotional filler such as “Elevate”, “Seamless”, “Unleash”, or “Next-Gen”, or scroll prompts, bouncing chevrons, and “Scroll to explore”.
- Broken image URLs or remote stock-image dependencies. Prefer the local brand assets, small SVG line illustrations, and initials avatars; this workspace needs no stock photography.
- Color-only statuses, placeholder-only labels, hover-only actions, circular loading spinners, or animation required to understand a result.
- Appointment scheduling, insurance panels, or other unrelated clinic features.
- A statement labeled as an official invoice, a payment label with the wrong reader perspective, or a completion/connection state unsupported by application data.

## 8. Screen Contracts & Stitch Handoff

Generate a focused screen family using the same shell, spacing, tokens, and component states. These are existing product workflows to preserve, not a request to add every screen in one generation.

| Screen | Required content and behaviour |
| --- | --- |
| Genel bakış | Actionable daily tasks, optional due reminders, period switch, financial strip, recent work beside receivables, charts immediately below, then compact recent receipts. Follow the dashboard-flow rule above. |
| Doktorlar | Search, meaningful filters, card/table choice, sortable records, column visibility, selected-row actions, and a clear create action. Show the scope of each balance. |
| Doktor çalışma alanı | Identity, persistent account summary, five workspace tabs, quick note and reminder date. Keep global balance distinct from a filtered statement period. |
| İş emirleri | Date/doctor filters, shared sortable table, readable patient/appliance/amount details, and work-order creation. The daily-book view remains an alternative. Copying opens an editable, unsaved order with an empty patient field. |
| Tahsilat al | Doctor selection, open-account allocation preview, amount/date/method fields, and one explicit save action. Show what the payment will settle before submission. |
| Ay kapanışı / Hesap özetleri | Period selection, missing-information checks, statement preparation and delivery states, selected-row actions, and the informational-document disclaimer. Sent and paid are different states. |
| Faturalanacaklar | Current-period subtotal and KDV, missing billing details, preparation action, and a clearly labelled unsent preparation state. Do not present a provider send button or a successful official issue state. |
| Bildirim merkezi | Read/unread state, operational context, and a link to the affected record or corrective action. Reminders remain actionable without depending on colour. |
| Doktor portalı | A distinct doctor-facing shell, itemised TRY amounts, statement breakdown and “Ödeme / Ödenen” language. No internal navigation, staff shortcuts, settings, or collection controls. |

**State coverage.** For the requested screen include populated, empty, filtered-empty, loading, validation-error, and success states where applicable. Use disconnected WhatsApp and missing invoice details when no verified connection or complete record is supplied. Never turn a zero balance into missing data, or missing data into a fabricated zero. Preserve entered form values when showing an error. Include long Turkish names, long appliance labels, and large monetary values in responsive checks.

**Privacy.** Supply fictional dentist and patient names only, visibly marked as demo data. Do not copy `data/`, backup contents, credentials, phone numbers, tax identifiers, or WhatsApp QR/session material into Stitch. The repository's `docs/images/v7-*.png` references use fictional records; select the specific screenshots needed for the requested screen.

**Acceptance targets.** Review matching 1440 px desktop and 390 px phone frames in both themes, with additional 320 px reflow and 768/992 px breakpoint checks. Verify that all names, dates, amounts, focus indicators, validation messages, and primary actions remain visible. Confirm keyboard operation, 44 px touch targets, contrast, reduced motion, and the dashboard gap rule. These are requirements for new Stitch output; they do not claim that a new generated design has already passed testing.

**Implementation handoff.** Keep generated structure compatible with the existing Flask/Jinja templates, shared table macro, Bootstrap Icons, and CSS token system. A new framework, remote font dependency, provider integration, or accounting change is outside this visual handoff. Exported visuals should identify screen, width, theme, and state. List missing source data or unverified interactions instead of silently inventing them.

**Stitch prompt starter:**

> Generate [screen name] for Makro Ortodonti using the attached DESIGN.md as the visual contract. Use the Kontur laboratory-ledger atmosphere, Zinc surfaces, one muted teal accent, Geist with mono financial figures, Turkish labels, and the established workflow navigation. Produce matching 1440 px desktop and 390 px single-column mobile frames in light and dark themes. Include relevant populated, empty, loading, and error states with accessible keyboard behaviour. Preserve the account terminology and supplied fictional data. Follow the dashboard-flow rule: charts immediately after the recent-work/receivables row, receipts in a separate section, and no empty left-column gap. Do not invent financial results, integration success, or an official invoice state.
