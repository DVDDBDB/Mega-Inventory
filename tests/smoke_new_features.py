import json, os, sys, datetime as dt
import requests

API = "https://erp-crm-megatronix.preview.emergentagent.com/api"
s = requests.Session()
tok = s.post(f"{API}/auth/login", json={"email": "ai.jaineel@gmail.com", "password": "Admin@123"}).json()["token"]
H = {"Authorization": f"Bearer {tok}"}
ok = lambda t, c=True: print(("PASS " if c else "FAIL ") + t)

# ---------- 1. invoice auto stock-out + unknown product negative stock ----------
uniq = dt.datetime.now().strftime("%H%M%S")
inv = s.post(f"{API}/documents/invoices", headers=H, json={
    "customer_name": "Stock Test Buyer", "phone": "9999900000",
    "items": [{"name": f"Mystery Widget {uniq}", "qty": 3, "price": 1000, "tax_rate": 18}],
}).json()
print("invoice:", inv.get("number"), json.dumps(inv.get("stock_out"), default=str))
so = inv.get("stock_out") or {}
ok("invoice created stock-out line", so.get("lines") == 1)
ok("unknown product auto-created", len(so.get("created_products") or []) == 1)
ok("negative stock recorded", (so.get("negative") or [{}])[0].get("qty") == -3)

invrows = s.get(f"{API}/inventory", headers=H, params={"q": f"Mystery Widget {uniq}"}).json()
ok("negative row in inventory", invrows and invrows[0]["qty"] == -3)
pid = invrows[0]["product_id"]
mv = s.get(f"{API}/inventory/moves", headers=H, params={"product_id": pid}).json()
ok("stock out movement references invoice", mv and mv[0]["direction"] == "out" and mv[0]["reference"] == inv["number"])

notes = s.get(f"{API}/notifications", headers=H).json()["items"]
ok("admin notified", any("negative" in (n.get("title", "") + n.get("body", "")).lower() for n in notes[:6]))

# ---------- 2. stock audit ----------
a = s.post(f"{API}/stock-audits", headers=H, json={
    "remarks": "Rack A recount", "items": [{"product_id": pid, "physical_qty": 5, "remarks": "found in box"}]}).json()
print("audit:", a.get("number"), a.get("items"))
ok("audit variance computed", a["items"][0]["variance"] == 8)
appr = s.post(f"{API}/stock-audits/{a['id']}/approve", headers=H, json={"remarks": "verified", "adjust_stock": True}).json()
ok("audit approved", appr.get("status") == "Approved" and appr.get("stock_adjusted"))
after = s.get(f"{API}/inventory", headers=H, params={"q": f"Mystery Widget {uniq}"}).json()
ok("stock corrected to counted qty", after[0]["qty"] == 5)
rej = s.post(f"{API}/stock-audits/{a['id']}/reject", headers=H, json={"remarks": "x"})
ok("already-decided audit blocked", rej.status_code == 400)

a2 = s.post(f"{API}/stock-audits", headers=H, json={"items": [{"product_id": pid, "physical_qty": 4}]}).json()
r2 = s.post(f"{API}/stock-audits/{a2['id']}/reject", headers=H, json={"remarks": "miscount"}).json()
ok("audit rejected", r2.get("status") == "Rejected")
ok("rejected audit did not touch stock",
   s.get(f"{API}/inventory", headers=H, params={"q": f"Mystery Widget {uniq}"}).json()[0]["qty"] == 5)
ok("reject needs remarks", s.post(f"{API}/stock-audits/{a2['id']}/reject", headers=H, json={"remarks": ""}).status_code == 400)

# ---------- 3. converted lead ----------
lead = s.post(f"{API}/leads", headers=H, json={
    "customer_name": f"Convert Test {uniq}", "phone": f"98765{uniq}", "product": "Robusto Case"}).json()
fu = s.post(f"{API}/followups", headers=H, json={
    "lead_id": lead["id"], "date": dt.date.today().isoformat(), "remarks": "call back"}).json()
s.patch(f"{API}/leads/{lead['id']}", headers=H, json={"status": "Converted"})
leads = s.get(f"{API}/leads", headers=H, params={"q": f"Convert Test {uniq}", "limit": 100}).json()
ok("converted lead hidden from CRM list", len(leads["items"]) == 0)
inc = s.get(f"{API}/leads", headers=H, params={"q": f"Convert Test {uniq}", "include_converted": "true"}).json()
ok("still reachable with include_converted", len(inc["items"]) == 1)
cust = s.get(f"{API}/customers", headers=H, params={"q": f"Convert Test {uniq}"}).json()
ok("shows in Customers", cust["total"] == 1 and cust["items"][0].get("customer_no"))
fus = s.get(f"{API}/followups", headers=H, params={"status": "all"}).json()
mine = [f for f in fus if f["id"] == fu["id"]]
ok("open follow-up auto-closed", mine and mine[0]["status"] == "Completed")

# ---------- 4. add stock against a PO ----------
sup = s.get(f"{API}/suppliers", headers=H).json()
po = s.post(f"{API}/documents/purchase-orders", headers=H, json={
    "supplier_id": sup[0]["id"], "supplier_name": sup[0]["name"],
    "items": [{"product_id": pid, "name": f"Mystery Widget {uniq}", "qty": 10, "price": 800, "tax_rate": 18}],
}).json()
res = s.post(f"{API}/inventory/move", headers=H, json={
    "product_id": pid, "direction": "in", "qty": 4, "reason": "Purchase order received",
    "po_id": po["id"], "reference": po["number"]}).json()
ok("PO partially received from add-stock", res.get("po_status") == "Partially Received")
res2 = s.post(f"{API}/inventory/move", headers=H, json={
    "product_id": pid, "direction": "in", "qty": 1, "po_id": po["id"], "mark_fully_received": True}).json()
ok("mark fully received works", res2.get("po_status") == "Fully Received")
ok("stock added", s.get(f"{API}/inventory", headers=H, params={"q": f"Mystery Widget {uniq}"}).json()[0]["qty"] == 10)

# ---------- 5. OCR endpoint reachable ----------
print("OCR endpoint check:", s.post(f"{API}/inventory/ocr-invoice", headers=H,
      files={"file": ("empty.png", b"", "image/png")}).status_code, "(expect 400 for empty file)")
