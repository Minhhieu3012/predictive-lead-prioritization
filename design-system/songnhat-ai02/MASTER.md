# Design System Master File — SongNhat AI-02

> **Single Source of Truth:** Generated from `ui-ux-pro-max` (`--design-system --density 8`) and refined for SongNhat B2B Industrial Precision (electric motors, inverters, gearboxes).
> **Token Architecture:** 3-Layer CSS Custom Properties (`Primitive → Semantic → Component`) inlined directly in [`frontend/styles.css`](../../frontend/styles.css).
> **Offline Compliance (SEC 04 / OPS 08):** 100% Vanilla CSS, zero external CDNs, zero Google Fonts imports, zero third-party runtime assets.

---

## Metadata

| Field | Value |
|---|---|
| **Project** | SongNhat AI-02 — Predictive Lead Prioritization Sales Workspace |
| **Visual Direction** | B2B Industrial Precision (Data-Dense Operations Dashboard) |
| **Density Dial** | `8 / 10` (Dense / Operations Dashboard: `2px`–`32px` spacing scale) |
| **Layout Pattern** | Full-Width Top Shell (`.container` `max-width: 1520px`) + 2-Tier Navigation + KPI Strip + Sticky Data Table |
| **Theme Support** | Light Mode (`:root`, `[data-theme="light"]`) & Dark Mode (`[data-theme="dark"]`) |
| **Accessibility Target** | WCAG 2.2 AA (`>= 4.5:1` text contrast, visible `:focus-visible`, `focus-not-obscured`, `prefers-reduced-motion`) |

---

## 1. Three-Layer Token Architecture

```
Layer 1: Primitive Tokens   (--p-navy-*, --p-slate-*, --p-sky-*, --p-amber-*, --p-red-*, --p-emerald-*, --space-*, --radius-*)
            ↓
Layer 2: Semantic Tokens    (--bg-*, --text-*, --border-*, --brand-*, --status-*, --focus-ring, --console-*)  [Switched by data-theme]
            ↓
Layer 3: Component Tokens   (--topbar-*, --nav-*, --kpi-*, --card-*, --btn-*, --input-*, --table-*, --badge-*, --modal-*, --progress-*)
```

**Rule:** Never hardcode raw hex values inside component rules. Always reference Semantic or Component tokens via `var(...)`.

---

## 2. Color System & Verified WCAG AA Contrast

Amber (`#B45309` / `#D97706`) and Red (`#B91C1C` / `#DC2626`) are reserved strictly for operational warnings (`TIER 0`, `QUÁ HẠN 2BD`, `HOLD_STALE_DATA`, `CAPACITY_EXCEEDED`, `Emergency Block`, and `Drift Spike >= +10 pp`).

### Light Mode (Default `:root` & `[data-theme="light"]`)

| Semantic Token | Value | Purpose | Verified Contrast |
|---|---|---|---|
| `--bg-canvas` | `#F8FAFC` | Application viewport background | — |
| `--bg-surface` | `#FFFFFF` | Cards, topbar, nav bar, modals | — |
| `--bg-surface-subtle` | `#F1F5F9` | Table headers, secondary pills, metric cards | — |
| `--bg-surface-hover` | `#EEF2F7` | Table row & ghost control hover | — |
| `--border-subtle` | `#E2E8F0` | Hairline dividers & card borders | — |
| `--border-default` | `#CBD5E1` | Form controls & tabs | — |
| `--border-strong` | `#94A3B8` | Input hover & strong dividers | — |
| `--text-primary` | `#0F172A` | Headings, table body, KPI values | `17.85:1` on surface, `17.06:1` on canvas |
| `--text-secondary` | `#334155` | Labels, subheadings, secondary buttons | `10.35:1` on surface |
| `--text-muted` | `#475569` | Captions, timestamps, helper text | `7.58:1` on surface, `6.92:1` on subtle |
| `--brand-primary` | `#0F2942` | Primary CTA, active tab, brand mark | `14.83:1` with `#FFFFFF` (`--brand-on-primary`) |
| `--brand-primary-hover` | `#1E3A5F` | Primary CTA hover, interactive links | `11.50:1` with `#FFFFFF` |
| `--focus-ring` | `#1D4ED8` | `2px` keyboard focus indicator | `6.70:1` on `#FFFFFF` |
| `--status-ok-bg` / `--status-ok-fg` | `#DCFCE7` / `#14532D` | OK status badges & feedback | `8.30:1` |
| `--status-info-bg` / `--status-info-fg` | `#E0F2FE` / `#0C4A6E` | Info badges & compliance banners | `8.24:1` (`8.87:1` on `#F0F9FF`) |
| `--status-warn-bg` / `--status-warn-fg` | `#FEF3C7` / `#92400E` | `TIER 0`, Quarantine, Overload | `6.37:1` |
| `--status-danger-bg` / `--status-danger-fg` | `#FEE2E2` / `#991B1B` | `QUÁ HẠN 2BD`, Hold, Errors | `6.80:1` (`7.60:1` on `#FEF2F2` drift row) |
| `--status-danger-solid` | `#B91C1C` | Emergency Block & destructive CTAs | `6.47:1` with `#FFFFFF` |
| `--console-bg` / `--console-fg` | `#0F172A` / `#E2E8F0` | Sprint 2–5 JSON/pytest console output | `14.48:1` |

### Dark Mode (`[data-theme="dark"]`)

Desaturated deep industrial slate surfaces paired with luminous sky primary (`#38BDF8` with dark ink `#0B1120`) and high-contrast status tones.

| Semantic Token | Value | Purpose | Verified Contrast |
|---|---|---|---|
| `--bg-canvas` | `#0B1120` | Application viewport background | — |
| `--bg-surface` | `#111827` | Cards, topbar, nav bar, modals | — |
| `--bg-surface-subtle` | `#1E293B` | Table headers, inputs, secondary buttons | — |
| `--bg-surface-hover` | `#263449` | Table row & interactive hover | — |
| `--border-subtle` | `#1F2D42` | Hairline dividers & card borders | — |
| `--border-default` | `#334155` | Form controls & tabs | — |
| `--border-strong` | `#475569` | Input hover & strong dividers | — |
| `--text-primary` | `#F1F5F9` | Headings, table body, KPI values | `16.19:1` on surface, `13.35:1` on elevated |
| `--text-secondary` | `#CBD5E1` | Labels, subheadings, secondary controls | `11.95:1` on surface |
| `--text-muted` | `#94A3B8` | Captions, timestamps, helper text | `6.92:1` on surface, `5.71:1` on elevated |
| `--brand-primary` | `#38BDF8` | Primary CTA & active tab fill | `8.79:1` with `#0B1120` (`--brand-on-primary`) |
| `--brand-primary-hover` | `#7DD3FC` | Primary CTA hover | `11.29:1` with `#0B1120` |
| `--brand-link` | `#60A5FA` | `<details>` summary links & accents | `6.98:1` on `#111827` |
| `--focus-ring` | `#38BDF8` | `2px` keyboard focus indicator | `8.28:1` on `#111827` |
| `--status-ok-bg` / `--status-ok-fg` | `#063B2C` / `#6EE7B7` | OK status badges & feedback | `8.25:1` |
| `--status-info-bg` / `--status-info-fg` | `#0C2D48` / `#7DD3FC` | Info badges & compliance banners | `8.48:1` (`11.81:1` banner `#BAE6FD`/`#0F2537`) |
| `--status-warn-bg` / `--status-warn-fg` | `#3B2306` / `#FCD34D` | `TIER 0`, Quarantine, Overload | `10.19:1` |
| `--status-danger-bg` / `--status-danger-fg` | `#3B1116` / `#FECACA` | `QUÁ HẠN 2BD`, Hold, `.row-drift-spike` | `11.36:1` |
| `--status-danger-solid` | `#DC2626` | Emergency Block & destructive CTAs | `4.83:1` with `#FFFFFF` (`6.47:1` hover `#B91C1C`) |
| `--console-bg` / `--console-fg` | `#070B14` / `#E2E8F0` | Sprint 2–5 JSON/pytest console output | `15.96:1` |

---

## 3. Typography (Offline Vietnamese-Optimized System Stack)

| Role | Token | Font Stack |
|---|---|---|
| **UI Sans** | `--font-sans` | `"Segoe UI", "Inter", system-ui, -apple-system, BlinkMacSystemFont, "Roboto", "Helvetica Neue", Arial, sans-serif` |
| **Monospace / IDs** | `--font-mono` | `"Cascadia Code", "Consolas", ui-monospace, SFMono-Regular, monospace` |

- **Tabular Figures (`font-variant-numeric: tabular-nums`):** Mandatory on `.kpi-value`, `.kpi-sub`, `.mono`, `.cell-rank`, `.cell-order`, `.score-num`, `.cell-sla`, `.metric-bar-header`, `.pagination-bar`, and numeric table columns so values align vertically and prevent layout jitter.
- **Type Scale:** `11px` (`--font-size-2xs`, uppercase micro-labels/badges), `12px` (`--font-size-xs`, timestamps/helper/compact buttons), `13px` (`--font-size-sm`, dense table body & controls), `14px` (`--font-size-base`, inputs & primary body), `16px` (`--font-size-md`, section titles), `18px` (`--font-size-lg`, modal/panel headings), `20px` (`--font-size-xl`, topbar title & KPI headline).
- **Long Token Wrapping:** IDs, JSON paths, and factor values use `overflow-wrap: anywhere` inside shrinkable flex/grid containers (`min-width: 0`) rather than `word-break: break-all` on Vietnamese prose.

---

## 4. Spacing, Radii, Elevation & Z-Index (Density 8/10)

| Token | Value | Usage |
|---|---|---|
| `--space-1` (`--space-xs`) | `2px` | Hairline stack gaps |
| `--space-1-5` (`--space-sm`) | `4px` | Icon gaps, micro-spacing |
| `--space-2` (`--space-md`) | `8px` | Compact control & badge gaps |
| `--space-3` (`--space-lg`) | `12px` | Grid gaps, toolbar & KPI padding |
| `--space-4` (`--space-xl`) | `16px` | Card padding, section spacing |
| `--space-5` | `20px` | Modal padding, desktop outer gutter |
| `--space-6` (`--space-2xl`) | `24px` | Major section separation |
| `--space-8` (`--space-3xl`) | `32px` | Login card breathing space |

- **Border Radii:** `--radius-sm: 4px` (status chips), `--radius-md: 6px` (inputs, buttons, pills), `--radius-lg: 10px` (cards, topbar, toolbar), `--radius-xl: 14px` (modals, login card), `--radius-full: 9999px` (badges, progress tracks).
- **Z-Index Scale:** `--z-base: 0`, `--z-sticky: 10` (sticky table headers), `--z-overlay: 40`, `--z-modal: 50` (modal backdrops & dialogs).

---

## 5. Layout & Shared CSS Class Contract

- **App Shell & Login:** `.container` (`max-width: 1520px`), `.login-shell`, `.login-card`, `.login-brand`, `.login-brand-badge`, `.login-title`, `.login-subtitle`, `.login-hint`, `.workspace-screen`.
- **Topbar:** `.topbar`, `.topbar-brand`, `.brand-mark`, `.brand-text`, `.title`, `.brand-subtitle`, `.topbar-actions`, `.role-chip`, `.theme-toggle-btn`.
- **2-Tier Navigation:** `.workspace-nav`, `.nav-group`, `.nav-group-label`, `.nav-group-sales`, `.nav-group-ops`, `.tab-btn`, `.tab-btn.active`, `.tab-count` (+ legacy `.tabs`).
- **KPI Strip:** `.kpi-strip` (6 cols `>=1280px` → 3 cols `768–1279px` → 2 cols `480–767px` → 1 col `<480px`), `.kpi-card`, `.kpi-card-alert`, `.kpi-card-warn`, `.kpi-label`, `.kpi-value`, `.kpi-sub`, `.mono`.
- **RFP Compliance & Alerts:** `.compliance-grid` (2 cols desktop → 1 col `<=900px`), `.banner-disclaimer`, `.banner-disclaimer-icon`, `.banner-hold`, `.supervisor-aging-panel`, `.supervisor-aging-list`, `.msg`, `.msg.ok`, `.msg.err`, `.feedback-bar`.
  - *Compatibility note:* `.msg.ok` and `.msg.err` are fully self-contained (do not depend on `.feedback-bar`) because `showMessage()` sets `className = "msg ok"` / `"msg err"`.
- **Collapsible Emergency Block Panel:** `.block-panel`, `.block-panel-header`, `.block-panel-toggle`, `.block-panel-body`, `.block-panel-body.is-collapsed`, `.block-form`.
- **Queue Toolbar & Sticky Table:** `.queue-toolbar`, `.toolbar-left`, `.toolbar-right`, `.overflow-select`, `.search-wrap`, `.search-input`, `.table-scroll`, `.queue-table`, `.cell-rank`, `.cell-order`, `.cell-lead`, `.cell-score`, `.cell-sla`, `.cell-factors`, `.cell-actions`, `.score-num`, `.score-unit`, `.factor-list`, `.factor-item`, `.factor-ts`, `.consent-box`, `.action-stack`, `.action-group`, `.action-group-primary`, `.action-group-secondary`, `.empty-state`, `.loading-state`, `.row-blocking`, `.row-drift-spike`, `.pagination-bar`.
- **Progress Bars (Pilot 20BD & Monitoring Drift):** `.pilot-panel`, `.pilot-header`, `.progress-track`, `.progress-fill`, `.progress-fill-ok`, `.progress-fill-warn`, `.progress-fill-danger`, `.monitoring-visuals`, `.metric-bar-card`, `.metric-bar-header`.
- **Modals:** `.modal-overlay`, `.modal-card`, `.modal-header`, `.modal-title`, `.modal-close`, `.modal-subtitle`, `.modal-actions`, `.field`, `.field-spaced`, `.field-spaced-sm`, `.field-error`.
- **Shared Sprint 2–5 Console Classes:** `.card`, `.card-title-sm`, `.header`, `.meta`, `.badge`, `.badge-ok`, `.badge-hold`, `.badge-warn`, `.badge-info`, `.tier0`, `.overdue`, `.btn-primary`, `.btn-secondary`, `.btn-danger`, `.btn-ghost`, `.btn-sm`, `.icon`, `.pipeline-panel`, `.pipeline-header`, `.pipeline-header-actions`, `.pipeline-title`, `.pipeline-subtitle`, `.pipeline-step-title`, `.kpi-row`, `.kpi-pill`, `.btn-row`, `.pipe-details`, `.console-pre`, `.cf-grid`, `.cf-pill`, `.product-family`.

---

## 6. Accessibility, Motion & RFP Guardrails

1. **Focus States:** Every interactive control displays `2px solid var(--focus-ring)` with `outline-offset: 2px` on `:focus-visible`.
2. **Focus Not Obscured (WCAG 2.2 AA):** Scrollable queue table containers apply `scroll-padding-top: 48px` so sticky `thead th` never conceals focused row controls.
3. **Interactive Target Sizing:** Minimum interactive height `>= 36px` on desktop; automatically raised to `>= 44px` under `@media (pointer: coarse)` for touch devices.
4. **Reduced Motion:** `@media (prefers-reduced-motion: reduce)` eliminates transitions, transforms, and loading animations cleanly.
5. **No Emoji Icons:** All UI icons are crisp inline SVGs (`class="icon"`, `aria-hidden="true"` alongside visible labels).
6. **Non-Causal & Permission Integrity (USR 04 / USR 07):** Priority score never carries `%`; non-causal disclaimer and authoritative CRM contact permission reminder remain persistently visible above the fold.

---

## 7. Pre-Delivery Checklist

- [x] Zero external URLs, CDNs, or webfont `@import` statements (SEC 04 / OPS 08)
- [x] Three-layer CSS Custom Properties (`Primitive → Semantic → Component`) with zero raw hex in component rules
- [x] All 38 Light Mode and Dark Mode foreground/background pairs verified `>= 4.5:1` WCAG AA
- [x] Dark Mode `.row-drift-spike`, modals, inputs, disabled controls, badges, and `.console-pre` verified high contrast
- [x] Sticky `.queue-table thead th` with `scroll-padding-top` and `border-collapse: separate`
- [x] `.msg.ok` / `.msg.err` fully styled independently of `.feedback-bar`
- [x] Responsive breakpoints covered (`1440px+`, `1024px`, `768px`, `375px`) with zero horizontal page overflow
- [x] `@media (prefers-reduced-motion: reduce)` and `@media (pointer: coarse)` supported
