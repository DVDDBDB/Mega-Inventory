from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..db import db, next_number
from ..security import admin_only, get_current_user, new_id, now_iso, require
from ..utils import admin_ids, clean, diff, log, notify

router = APIRouter(tags=["inventory"])


# ---------------- Categories ----------------
class CategoryIn(BaseModel):
    name: str
    active: bool = True


@router.get("/categories")
async def list_categories(user: dict = Depends(get_current_user)):
    return await db.categories.find({}, {"_id": 0}).sort("name", 1).to_list(100)


@router.post("/categories")
async def create_category(body: CategoryIn, user: dict = Depends(admin_only)):
    if await db.categories.find_one({"name": body.name}):
        raise HTTPException(400, "This category already exists.")
    doc = {"id": new_id(), "name": body.name, "active": body.active, "created_at": now_iso()}
    await db.categories.insert_one(dict(doc))
    await log(user, "create", "settings", f"Added product category {body.name}", body.name)
    return clean(doc)


@router.delete("/categories/{cid}")
async def delete_category(cid: str, user: dict = Depends(admin_only)):
    c = await db.categories.find_one({"id": cid})
    if not c:
        raise HTTPException(404, "Category not found.")
    await db.categories.delete_one({"id": cid})
    await log(user, "delete", "settings", f"Deleted category {c.get('name')}", c.get("name"))
    return {"ok": True}


# ---------------- Products ----------------
class ProductIn(BaseModel):
    name: str
    sku: str
    category: str
    description: Optional[str] = ""
    purchase_cost: float = 0
    selling_price: Optional[float] = None
    tax_rate: float = 18
    uom: str = "Nos"
    min_stock: int = 5
    barcode: Optional[str] = ""
    image: Optional[str] = ""
    active: bool = True


@router.get("/products")
async def list_products(user: dict = Depends(get_current_user), q: Optional[str] = None,
                        category: Optional[str] = None):
    f = {}
    if category and category != "all":
        f["category"] = category
    if q:
        f["$or"] = [{k: {"$regex": q, "$options": "i"}} for k in ("name", "sku", "barcode", "category")]
    return await db.products.find(f, {"_id": 0}).sort("name", 1).to_list(500)


async def _markup():
    s = await db.settings.find_one({"_id": "app"}) or {}
    return float((s.get("pricing") or {}).get("markup_percent", 40))


@router.get("/products/next-sku")
async def next_sku(category: str = "", user: dict = Depends(get_current_user)):
    """Auto-generate the next SKU for a category, e.g. Robusto Cases -> RBC-0004."""
    words = [w for w in (category or "GEN").replace("-", " ").split() if w]
    if not words:
        prefix = "GEN"
    elif len(words) == 1:
        w = words[0]
        prefix = (w[:2] + "".join(c for c in w[2:] if c.lower() not in "aeiou") + w[2:])[:3]
    else:
        prefix = words[0][:2] + words[1][0]
    prefix = (prefix.upper() + "GEN")[:3]
    n = await db.products.count_documents({"sku": {"$regex": f"^{prefix}-"}})
    while True:
        n += 1
        sku = f"{prefix}-{str(n).zfill(4)}"
        if not await db.products.find_one({"sku": sku}):
            return {"sku": sku, "prefix": prefix}


@router.post("/products")
async def create_product(body: ProductIn, user: dict = Depends(admin_only)):
    if await db.products.find_one({"sku": body.sku}):
        raise HTTPException(400, "A product with this SKU already exists.")
    mk = await _markup()
    doc = body.model_dump()
    doc["selling_price"] = body.selling_price or round(body.purchase_cost * (1 + mk / 100))
    doc["barcode"] = body.barcode or f"890{abs(hash(body.sku)) % 10000000000:010d}"
    doc.update({"id": new_id(), "created_at": now_iso(), "created_by": user["name"]})
    await db.products.insert_one(dict(doc))
    await db.inventory.insert_one({
        "id": new_id(), "product_id": doc["id"], "product_name": doc["name"], "sku": doc["sku"],
        "category": doc["category"], "barcode": doc["barcode"], "qty": 0, "reserved": 0,
        "min_stock": doc["min_stock"], "purchase_cost": doc["purchase_cost"],
        "selling_price": doc["selling_price"], "supplier": "", "created_at": now_iso(),
        "updated_at": now_iso(),
    })
    await log(user, "create", "settings", f"Added product {body.name}", body.sku)
    return clean(doc)


@router.patch("/products/{pid}")
async def update_product(pid: str, body: ProductIn, user: dict = Depends(admin_only)):
    old = await db.products.find_one({"id": pid}, {"_id": 0})
    if not old:
        raise HTTPException(404, "Product not found.")
    mk = await _markup()
    upd = body.model_dump()
    upd["selling_price"] = body.selling_price or round(body.purchase_cost * (1 + mk / 100))
    await db.products.update_one({"id": pid}, {"$set": upd})
    await db.inventory.update_one({"product_id": pid}, {"$set": {
        "product_name": upd["name"], "sku": upd["sku"], "category": upd["category"],
        "min_stock": upd["min_stock"], "purchase_cost": upd["purchase_cost"],
        "selling_price": upd["selling_price"]}})
    await log(user, "update", "settings", f"Updated product {old.get('name')}", old.get("sku"), diff(old, upd))
    return await db.products.find_one({"id": pid}, {"_id": 0})


@router.delete("/products/{pid}")
async def delete_product(pid: str, user: dict = Depends(admin_only)):
    p = await db.products.find_one({"id": pid})
    if not p:
        raise HTTPException(404, "Product not found.")
    await db.products.update_one({"id": pid}, {"$set": {"active": False}})
    await log(user, "delete", "settings", f"Deactivated product {p.get('name')}", p.get("sku"))
    return {"ok": True}


# ---------------- Suppliers ----------------
class SupplierIn(BaseModel):
    name: str
    company: Optional[str] = ""
    contact_person: Optional[str] = ""
    email: Optional[str] = ""
    phone: Optional[str] = ""
    gstin: Optional[str] = ""
    address: Optional[str] = ""
    bank_details: Optional[str] = ""
    payment_terms: Optional[str] = ""
    categories: Optional[List[str]] = []
    notes: Optional[str] = ""
    active: bool = True


@router.get("/suppliers")
async def list_suppliers(user: dict = Depends(get_current_user), q: Optional[str] = None):
    f = {}
    if q:
        f["$or"] = [{k: {"$regex": q, "$options": "i"}} for k in ("name", "company", "email", "phone")]
    return await db.suppliers.find(f, {"_id": 0}).sort("name", 1).to_list(300)


@router.post("/suppliers")
async def create_supplier(body: SupplierIn, user: dict = Depends(admin_only)):
    doc = body.model_dump()
    doc.update({"id": new_id(), "created_at": now_iso()})
    await db.suppliers.insert_one(dict(doc))
    await log(user, "create", "settings", f"Added supplier {body.name}", body.name)
    return clean(doc)


@router.patch("/suppliers/{sid}")
async def update_supplier(sid: str, body: SupplierIn, user: dict = Depends(admin_only)):
    old = await db.suppliers.find_one({"id": sid}, {"_id": 0})
    if not old:
        raise HTTPException(404, "Supplier not found.")
    await db.suppliers.update_one({"id": sid}, {"$set": body.model_dump()})
    await log(user, "update", "settings", f"Updated supplier {old.get('name')}", old.get("name"),
              diff(old, body.model_dump()))
    return await db.suppliers.find_one({"id": sid}, {"_id": 0})


@router.delete("/suppliers/{sid}")
async def delete_supplier(sid: str, user: dict = Depends(admin_only)):
    s = await db.suppliers.find_one({"id": sid})
    if not s:
        raise HTTPException(404, "Supplier not found.")
    await db.suppliers.delete_one({"id": sid})
    await log(user, "delete", "settings", f"Deleted supplier {s.get('name')}", s.get("name"))
    return {"ok": True}


# ---------------- Inventory ----------------
@router.get("/inventory")
async def list_inventory(user: dict = Depends(require("inventory", "view")),
                         q: Optional[str] = None, category: Optional[str] = None,
                         low_only: bool = False):
    f = {}
    if category and category != "all":
        f["category"] = category
    if q:
        f["$or"] = [{k: {"$regex": q, "$options": "i"}} for k in
                    ("product_name", "sku", "barcode", "supplier")]
    items = await db.inventory.find(f, {"_id": 0}).sort("product_name", 1).to_list(500)
    if low_only:
        items = [i for i in items if i.get("qty", 0) <= i.get("min_stock", 0)]
    return items


class StockIn(BaseModel):
    product_id: str
    direction: str = "in"  # in | out
    qty: float = 1
    reason: str = "Manual stock entry"
    reference: Optional[str] = ""
    supplier: Optional[str] = ""
    invoice_file: Optional[str] = ""


@router.post("/inventory/move")
async def stock_move(body: StockIn, user: dict = Depends(require("inventory", "edit"))):
    inv = await db.inventory.find_one({"product_id": body.product_id}, {"_id": 0})
    if not inv:
        raise HTTPException(404, "Product not found in inventory.")
    prev = inv.get("qty", 0)
    delta = body.qty if body.direction == "in" else -body.qty
    new_qty = prev + delta
    if new_qty < 0:
        raise HTTPException(400, f"Not enough stock. Available quantity is {prev}.")
    await db.inventory.update_one({"product_id": body.product_id}, {"$set": {
        "qty": new_qty, "updated_at": now_iso(),
        **({"supplier": body.supplier} if body.supplier else {})}})
    stk = await next_number("stock")
    move = {"id": new_id(), "number": stk, "product_id": body.product_id,
            "product_name": inv.get("product_name"), "sku": inv.get("sku"),
            "direction": body.direction, "qty": body.qty, "reason": body.reason,
            "reference": body.reference, "supplier": body.supplier,
            "invoice_file": body.invoice_file, "prev_qty": prev, "new_qty": new_qty,
            "staff": user["name"], "staff_id": user["id"], "created_at": now_iso()}
    await db.stock_moves.insert_one(dict(move))
    await log(user, "stock", "inventory",
              f"Stock {body.direction.upper()} {body.qty} x {inv.get('product_name')}", stk,
              [{"field": "qty", "from": prev, "to": new_qty}])
    if new_qty <= inv.get("min_stock", 0):
        await notify(await admin_ids(), "Low stock alert",
                     f"{inv.get('product_name')} is down to {new_qty} {''}units (minimum {inv.get('min_stock')}).",
                     "warning", "/app/inventory")
    return clean(move)


@router.get("/inventory/moves")
async def list_moves(user: dict = Depends(require("inventory", "view")),
                     product_id: Optional[str] = None, q: Optional[str] = None):
    f = {}
    if product_id:
        f["product_id"] = product_id
    if q:
        f["$or"] = [{k: {"$regex": q, "$options": "i"}} for k in ("product_name", "sku", "reference", "number")]
    return await db.stock_moves.find(f, {"_id": 0}).sort("created_at", -1).to_list(300)


# ---------------- Goods receipt against a purchase order ----------------
@router.get("/purchase-orders/open")
async def open_pos(user: dict = Depends(require("inventory", "view"))):
    """Purchase orders still awaiting goods, with what is already received."""
    from ..security import scope_filter
    q = scope_filter(user, {"status": {"$in": ["Draft", "Sent", "Approved", "Partially Received"]}})
    out = []
    async for po in db.purchase_orders.find(q, {"_id": 0}).sort("date", -1):
        items = []
        for it in po.get("items", []):
            rec = float(it.get("received_qty") or 0)
            items.append({**it, "received_qty": rec, "pending_qty": max(0, float(it.get("qty", 0)) - rec)})
        out.append({
            "id": po["id"], "number": po["number"], "supplier_id": po.get("supplier_id"),
            "supplier_name": po.get("supplier_name"), "date": po.get("date"),
            "expected_delivery": po.get("expected_delivery"), "status": po.get("status"),
            "total": po.get("total"), "items": items,
            "fully_received": all(i["pending_qty"] <= 0 for i in items) if items else False,
        })
    return out


class ReceiveItem(BaseModel):
    product_id: Optional[str] = ""
    name: str
    qty: float = 0
    price: float = 0
    tax_rate: float = 18
    category: Optional[str] = ""
    uom: Optional[str] = "Nos"


class ReceiveIn(BaseModel):
    po_id: Optional[str] = ""
    supplier_name: Optional[str] = ""
    supplier_invoice_no: Optional[str] = ""
    supplier_invoice_file: Optional[str] = ""
    items: List[ReceiveItem] = []


@router.post("/inventory/receive")
async def receive_goods(body: ReceiveIn, user: dict = Depends(require("inventory", "edit"))):
    """Receive stock against a PO (or standalone). Creates missing products and
    categories automatically, adds stock, and marks the PO received."""
    from ..security import scope_filter
    po = None
    if body.po_id:
        po = await db.purchase_orders.find_one(scope_filter(user, {"id": body.po_id}), {"_id": 0})
        if not po:
            raise HTTPException(404, "Purchase order not found or you do not have access to it.")
    if not body.items:
        raise HTTPException(400, "Add at least one product to receive.")

    mk = await _markup()
    supplier = body.supplier_name or (po or {}).get("supplier_name", "")
    reference = body.supplier_invoice_no or (po or {}).get("number", "")
    created_products, moves = [], []

    for it in body.items:
        if it.qty <= 0:
            continue
        product = None
        if it.product_id:
            product = await db.products.find_one({"id": it.product_id}, {"_id": 0})
        if not product:
            product = await db.products.find_one({"name": it.name}, {"_id": 0})
        if not product:
            # new item on the supplier bill -> create the product and its category
            category = (it.category or "Other Products").strip() or "Other Products"
            if not await db.categories.find_one({"name": category}):
                await db.categories.insert_one({"id": new_id(), "name": category, "active": True,
                                                "created_at": now_iso()})
            sku_base = "".join(c for c in it.name.upper() if c.isalnum())[:6] or "PROD"
            sku = sku_base
            i = 1
            while await db.products.find_one({"sku": sku}):
                i += 1
                sku = f"{sku_base}{i}"
            product = {
                "id": new_id(), "name": it.name, "sku": sku, "category": category,
                "description": f"Auto-created from supplier bill {reference}".strip(),
                "purchase_cost": it.price, "selling_price": round(it.price * (1 + mk / 100)),
                "tax_rate": it.tax_rate, "uom": it.uom or "Nos", "min_stock": 5,
                "barcode": f"890{abs(hash(sku)) % 10000000000:010d}", "image": "",
                "active": True, "created_at": now_iso(), "created_by": user["name"],
            }
            await db.products.insert_one(dict(product))
            await db.inventory.insert_one({
                "id": new_id(), "product_id": product["id"], "product_name": product["name"],
                "sku": product["sku"], "category": product["category"], "barcode": product["barcode"],
                "qty": 0, "reserved": 0, "min_stock": 5, "purchase_cost": product["purchase_cost"],
                "selling_price": product["selling_price"], "supplier": supplier,
                "created_at": now_iso(), "updated_at": now_iso(),
            })
            created_products.append(product["name"])
            await log(user, "create", "inventory",
                      f"Auto-created product {product['name']} from supplier bill", product["sku"])

        inv = await db.inventory.find_one({"product_id": product["id"]}, {"_id": 0})
        prev = (inv or {}).get("qty", 0)
        new_qty = prev + it.qty
        await db.inventory.update_one({"product_id": product["id"]}, {"$set": {
            "qty": new_qty, "supplier": supplier or (inv or {}).get("supplier", ""),
            "purchase_cost": it.price or (inv or {}).get("purchase_cost", 0),
            "updated_at": now_iso()}}, upsert=False)
        stk = await next_number("stock")
        move = {
            "id": new_id(), "number": stk, "product_id": product["id"],
            "product_name": product["name"], "sku": product["sku"], "direction": "in",
            "qty": it.qty, "reason": "Purchase order received" if po else "Supplier invoice entry",
            "reference": reference, "supplier": supplier,
            "invoice_file": body.supplier_invoice_file or "", "po_number": (po or {}).get("number", ""),
            "prev_qty": prev, "new_qty": new_qty, "staff": user["name"], "staff_id": user["id"],
            "created_at": now_iso(),
        }
        await db.stock_moves.insert_one(dict(move))
        moves.append(clean(move))

        if po:
            for pit in po.get("items", []):
                same = (pit.get("product_id") and pit["product_id"] == product["id"]) or pit.get("name") == it.name
                if same:
                    pit["received_qty"] = float(pit.get("received_qty") or 0) + it.qty
                    break

    status = None
    if po:
        pending = sum(max(0, float(i.get("qty", 0)) - float(i.get("received_qty") or 0)) for i in po.get("items", []))
        received_any = any(float(i.get("received_qty") or 0) > 0 for i in po.get("items", []))
        status = "Fully Received" if pending <= 0 else ("Partially Received" if received_any else po.get("status"))
        await db.purchase_orders.update_one({"id": po["id"]}, {"$set": {
            "items": po.get("items", []), "status": status, "updated_at": now_iso(),
            "supplier_invoice_no": body.supplier_invoice_no or po.get("supplier_invoice_no", ""),
            "supplier_invoice_file": body.supplier_invoice_file or po.get("supplier_invoice_file", ""),
            "received_at": now_iso(), "received_by": user["name"],
        }})
        await log(user, "update", "purchase_orders",
                  f"Goods received against {po['number']} - {status}", po["number"],
                  [{"field": "status", "from": po.get("status"), "to": status}])
        await notify([po.get("created_by")] + await admin_ids(),
                     f"Purchase order {status.lower()}",
                     f"{po['number']} from {supplier} was marked {status}.", "success", "/app/purchase-orders")

    for m in moves:
        i2 = await db.inventory.find_one({"product_id": m["product_id"]}, {"_id": 0})
        if i2 and i2.get("qty", 0) <= i2.get("min_stock", 0):
            await notify(await admin_ids(), "Low stock alert",
                         f"{i2.get('product_name')} is still at {i2.get('qty')} (minimum {i2.get('min_stock')}).",
                         "warning", "/app/inventory")

    return {"ok": True, "received": len(moves), "po_status": status,
            "created_products": created_products}


@router.get("/inventory/reorder")
async def reorder_suggestions(user: dict = Depends(require("inventory", "view"))):
    """What to buy, how much, and from whom - ready to turn into a purchase order."""
    out = []
    suppliers = {s["name"]: s async for s in db.suppliers.find({}, {"_id": 0})}
    async for it in db.inventory.find({}, {"_id": 0}):
        min_stock = it.get("min_stock", 0) or 0
        qty = it.get("qty", 0) or 0
        if qty > min_stock:
            continue
        target = max(min_stock * 2, min_stock + 5, 5)
        suggested = int(max(1, target - qty))
        sup = suppliers.get(it.get("supplier") or "")
        if not sup:
            sup = next((s for s in suppliers.values() if it.get("category") in (s.get("categories") or [])), None)
        out.append({
            "product_id": it["product_id"], "product_name": it.get("product_name"), "sku": it.get("sku"),
            "category": it.get("category"), "qty": qty, "min_stock": min_stock,
            "suggested_qty": suggested, "purchase_cost": it.get("purchase_cost", 0),
            "estimated_value": round(suggested * (it.get("purchase_cost") or 0), 2),
            "supplier_id": (sup or {}).get("id", ""), "supplier_name": (sup or {}).get("name", ""),
        })
    out.sort(key=lambda r: r["qty"] - r["min_stock"])
    return out


@router.get("/inventory/barcode/{code}")
async def find_by_barcode(code: str, user: dict = Depends(require("inventory", "view"))):
    inv = await db.inventory.find_one({"$or": [{"barcode": code}, {"sku": code}]}, {"_id": 0})
    if not inv:
        raise HTTPException(404, "No product matches this barcode or SKU.")
    return inv
