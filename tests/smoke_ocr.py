import datetime as dt, json
import requests
from PIL import Image, ImageDraw

API = "https://erp-crm-megatronix.preview.emergentagent.com/api"
s = requests.Session()
tok = s.post(f"{API}/auth/login", json={"email": "ai.jaineel@gmail.com", "password": "Admin@123"}).json()["token"]
H = {"Authorization": f"Bearer {tok}"}

prods = s.get(f"{API}/products", headers=H).json()[:2]
print("using products:", [p["name"] for p in prods])

lines = [
    "SHREE PLASTICS PVT LTD",
    "GSTIN: 24AABCS1429B1ZQ    Ahmedabad, Gujarat",
    "TAX INVOICE   No: SP/2026/1184    Date: 12-05-2026",
    "-" * 78,
    "Sr  Description                          Qty   Rate      GST%   Amount",
    "-" * 78,
]
sub = 0
for i, p in enumerate(prods, 1):
    qty, rate = 10 * i, 500 * i
    sub += qty * rate
    lines.append(f"{i}   {p['name'][:32]:<34} {qty:>4}  {rate:>8.2f}   18    {qty*rate:>9.2f}")
lines.append(f"3   Unlisted Foam Insert Sheet         {5:>4}  {120:>8.2f}   18    {600:>9.2f}")
sub += 600
freight = 850
tax = round(sub * 0.18, 2)
total = round(sub + tax + freight, 2)
lines += [
    "-" * 78,
    f"Taxable value {sub:>12.2f}",
    f"Freight & packing {freight:>8.2f}",
    f"IGST 18% {tax:>17.2f}",
    f"GRAND TOTAL {total:>14.2f}",
]

img = Image.new("RGB", (900, 60 + 26 * len(lines)), "white")
d = ImageDraw.Draw(img)
for i, t in enumerate(lines):
    d.text((25, 25 + 26 * i), t, fill="black")
img.save("/tmp/bill.png")

with open("/tmp/bill.png", "rb") as fh:
    r = s.post(f"{API}/inventory/ocr-invoice", headers=H, files={"file": ("bill.png", fh, "image/png")},
               data={"po_id": ""}, timeout=180)
print(r.status_code)
data = r.json()
print(json.dumps(data, indent=2)[:2600])
print("EXPECTED total:", total, "freight:", freight)
print("SUMMARY:", [(i["bill_name"], i["is_new"], i["match_score"]) for i in data["items"]])

# now against a purchase order with a deliberately different total
po = s.post(f"{API}/documents/purchase-orders", headers=H, json={
    "supplier_id": "", "supplier_name": "Shreeji Polymers",
    "items": [{"product_id": prods[0]["id"], "name": prods[0]["name"], "qty": 10, "price": 500, "tax_rate": 18}],
}).json()
with open("/tmp/bill.png", "rb") as fh:
    r2 = s.post(f"{API}/inventory/ocr-invoice", headers=H, files={"file": ("bill.png", fh, "image/png")},
                data={"po_id": po["id"]}, timeout=180).json()
print("PO:", po["number"], po["total"], "-> mismatch:", r2["total_mismatch"])
print("WARNINGS:", json.dumps(r2["warnings"], indent=1))
print("PO matched lines:", [(i["bill_name"], i["po_matched"], i["po_ordered_qty"]) for i in r2["items"]])
