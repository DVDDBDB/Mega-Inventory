# Megatronix Vision — ERP & CRM

Simple business management tool for Megatronix Vision (Robusto Cases, drones, accessories).
Real backend: FastAPI + MongoDB + JWT + bcrypt. Frontend: React, Tailwind, shadcn/ui.

## Design system
- Warm neutral canvas (cream) + burnt amber primary `24 88% 42%`, graphite sidebar rail.
- Fonts: Space Grotesk (display/numbers) + Manrope (body). All colors are HSL tokens in `index.css`.
- Light default, dark + system themes from My Profile.

## Implemented
1. Auth: signup + email verification code, login (remember me), forgot/reset password, logout, session mgmt, account activation/deactivation. Default avatar with initials keyed on user email.
2. Roles: admin, sales, telecaller, staff + custom roles. Per-module x per-action permission matrix (view/add/edit/delete/export/email/approve/assign/reassign), enforced server-side at the query level.
3. Staff Management: create logins, credentials email, reset password, activate/deactivate, revoke, per-user permission overrides, last login / created date.
4. CRM: leads with full field set, lead numbering, assignment + reassignment history, statuses, search/filters/export, lead detail sheet with Overview / Follow-ups / Timeline / Documents.
5. Follow-ups: today / overdue / upcoming / completed buckets, log + auto-schedule next follow-up, lead status transition.
6. Customers: leads auto-move here when an invoice is created (no duplicates, history preserved).
7. Documents: Quotations -> Proforma Invoices -> Invoices conversion, Purchase Orders, product presets, discount row hidden when zero, printable/PDF view, template-driven email with default CC rules, payments + payment history.
8. Inventory: stock table, low-stock alerts, stock in/out with full movement history, barcode/SKU lookup.
9. Admin Settings: company, bank, product presets + categories, suppliers, markup rule, tax rates, T&C per document, SMTP + CC rules, email templates with variables, document numbering, roles & permissions, activity log/audit trail, email outbox.
10. Analytics (admin only): funnel, conversion rates, monthly trends, source & product performance, employee performance table, date/employee/source filters.
11. Notifications, global search, CSV export, responsive mobile layout.

## Team productivity additions (v2)
12. **Command palette (Ctrl/Cmd + K)** — search any record and jump to any page or quick action
    (new lead / quotation / invoice / PO, today's & overdue follow-ups) without touching the mouse.
13. **Pipeline Kanban board** — third tab in CRM. Drag a lead card into another column to change its
    stage; columns show lead count and total value. Read-only for roles without edit rights.
14. **Bulk actions on leads** — multi-select rows, then bulk change status, bulk reassign (admin only)
    or export just the selection. Assignment history and audit log are written for every lead touched.
15. **CSV lead import** — upload or paste a CSV (IndiaMART / exhibition lists), preview the parsed rows,
    optionally assign all of them to one salesperson, and skip rows whose phone number already exists.
16. **Duplicate enquiry detection** — while typing a phone or email in the New Lead form, the app warns
    if the same enquiry already exists and shows who is handling it. Phone matching ignores spaces,
    dashes and country code.
17. **WhatsApp quick message** — one tap from a lead opens WhatsApp with a pre-written opening line
    containing the customer name, staff name and interested product.
18. **Receivables page** — outstanding money bucketed by ageing (not due / 1-30 / 31-60 / 61-90 / 90+),
    total and overdue summary cards, and a one-click payment reminder that uses the saved
    payment-reminder template with the correct CC list.
19. **Reorder suggestions** — Inventory → Reorder lists every product at or below its minimum level with
    a suggested order quantity, preferred supplier and estimated cost. Tick items and the app starts a
    purchase order with supplier, products, cost and tax already filled in.
20. **"Going quiet" widget** on the dashboard — leads with no scheduled follow-up and no activity for a
    week, with an idle-day counter, so nothing dies silently.

## Operations upgrade (v3 — June 2026)
21. **Invoice OCR on Receive goods** — upload a photo or PDF of the supplier bill and a vision model
    (`gemini-3-flash-preview` via the Emergent LLM key, `POST /api/inventory/ocr-invoice`) reads the
    supplier, GSTIN, invoice number and date, every product line with qty/rate/GST, freight and other
    charges and the bill total. Lines are fuzzy-matched to the catalogue (auto-match at 0.82, "looks
    close" warning between 0.6 and 0.82) and to the selected purchase order, new items are flagged, and
    warnings are raised when the read lines or the PO total do not agree with the printed bill total.
    Every field stays editable, and each receipt is stored in `goods_receipts`.
22. **Auto stock-out on tax invoices** — creating an invoice (directly or by converting a proforma)
    issues stock for every line and writes a Stock Out movement that references the invoice number.
23. **Unknown products go negative** — a product on an invoice that is not in the catalogue is created
    automatically, goes to negative stock, is shown in red with a "Negative" badge and a banner in
    Inventory, and all admins plus the staff member who raised the invoice are notified in-app.
24. **PO matching in Add stock** — the manual add-stock dialog can book the quantity against an open
    purchase order (only POs that actually have that product pending) with a "Mark fully received" option.
25. **Converted leads leave the CRM** — moving a lead to Converted hides it from the Leads list and the
    Pipeline, closes every open follow-up automatically, and keeps the record only under Customers.
    `GET /api/leads?include_converted=true` still returns them for reporting.
26. **Stock audit module** — `/api/stock-audits`. Count by scanning barcodes (camera or USB/bluetooth
    scanner; every scan adds one piece, unreadable codes are kept in an unmatched list) or by searching
    and adding products manually. The whole batch is submitted at once, compared line by line with book
    stock, and an Admin approves (stock is corrected with audit-referenced movements) or rejects with
    remarks. Admins are notified on submission, the submitter on the decision.
27. **Accountant role + `stock_audit` permission module** — stock audits are limited to Admin and
    Accountant; approval and rejection remain Admin-only.
28. **Barcode sticker sheets** — "Print stickers" and "Download stickers" on Inventory and on
    Admin Settings -> Products produce an A4 grid of stickers for every (filtered) product with the
    company name, product name, price, barcode and the **model number printed below the barcode**.
    Products now carry an optional Model number field that falls back to the SKU.

## Mobile (v4 — June 2026)
29. **Installable PWA** — `public/manifest.json` (standalone, start_url `/app/dashboard`, amber shield
    icon set incl. maskable), `public/sw.js` (offline navigation fallback + asset cache, never caches
    `/api`), `public/offline.html`, registration in `src/index.js`, `src/lib/pwa.js` (`useInstallPrompt`)
    and a dismissible install banner (`components/common/InstallPrompt.jsx`) plus an install card on
    My Profile. Verified: service worker active and controlling, offline screen renders, manifest and all
    icons served. Android/desktop Chrome shows "Install app"; iOS uses Share -> Add to Home Screen.
    An APK can be generated for free from the deployed URL with pwabuilder.com if a store build is needed.

## Known limitation
- SMTP credentials are not configured yet, so every outgoing email is stored in
  **Admin Settings -> Email outbox** instead of being delivered. Adding host/user/password in
  Admin Settings -> Email switches real delivery on with no code change.
- PDF generation uses the browser print dialog (Print / Save as PDF).

## Backlog / next up
- P1: SMTP credentials so emails leave the outbox (host/user/password in Admin Settings -> Email).
- P2: sticker sheet as a real PDF (currently a print-ready HTML sheet + browser print).
- P2: audit history filters (by status, by counter, by date) and CSV export of variances.

## Seeded accounts
- Admin: ai.jaineel@gmail.com / Admin@123
- Accountant: accounts@megatronixvision.com / Staff@123
- Sales: rohan.sales@megatronixvision.com / Staff@123, ayesha.sales@... / Staff@123
- Telecaller: nikhil.tele@megatronixvision.com / Staff@123
- Store: priya.store@megatronixvision.com / Staff@123
