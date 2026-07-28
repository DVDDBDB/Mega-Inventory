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

## Known limitation
- SMTP credentials are not configured yet, so every outgoing email is stored in
  **Admin Settings -> Email outbox** instead of being delivered. Adding host/user/password in
  Admin Settings -> Email switches real delivery on with no code change.
- PDF generation uses the browser print dialog (Print / Save as PDF).

## Seeded accounts
- Admin: ai.jaineel@gmail.com / Admin@123
- Sales: rohan.sales@megatronixvision.com / Staff@123, ayesha.sales@... / Staff@123
- Telecaller: nikhil.tele@megatronixvision.com / Staff@123
- Store: priya.store@megatronixvision.com / Staff@123
