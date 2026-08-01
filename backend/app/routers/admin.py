import datetime as dt
from collections import defaultdict
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..db import db
from ..security import admin_only, get_current_user, now_iso, scope_filter
from ..utils import log

router = APIRouter(tags=["admin"])


def _own(user):
    return {} if user.get("role") == "admin" else {"$or": [{"created_by": user["id"]}, {"assigned_to": user["id"]}]}


# ---------------- Dashboard ----------------
@router.get("/dashboard")
async def dashboard(user: dict = Depends(get_current_user)):
    today = dt.date.today()
    role = user.get("role")
    f = _own(user)
    out = {"role": role, "cards": [], "recent": []}

    async def count(coll, extra=None):
        q = {**f, **(extra or {})} if f else (extra or {})
        if f and extra:
            q = {"$and": [f, extra]}
        return await db[coll].count_documents(q)

    if role == "telecaller":
        month_start = today.replace(day=1).isoformat()
        mine = {"created_by": user["id"]}
        out["cards"] = [
            {"key": "today", "label": "Leads Added Today", "value": await db.leads.count_documents(
                {**mine, "created_at": {"$gte": today.isoformat()}}), "tone": "primary", "icon": "UserPlus"},
            {"key": "month", "label": "Leads This Month", "value": await db.leads.count_documents(
                {**mine, "created_at": {"$gte": month_start}}), "tone": "info", "icon": "CalendarDays"},
            {"key": "unassigned", "label": "Unassigned Leads", "value": await db.leads.count_documents(
                {**mine, "assigned_to": {"$in": [None, ""]}}), "tone": "warning", "icon": "UserX"},
            {"key": "assigned", "label": "Assigned Leads", "value": await db.leads.count_documents(
                {**mine, "assigned_to": {"$nin": [None, ""]}}), "tone": "success", "icon": "UserCheck"},
        ]
        out["recent"] = await db.leads.find(mine, {"_id": 0}).sort("created_at", -1).to_list(8)
        return out

    fu_base = {} if role == "admin" else {"assigned_to": user["id"]}
    pending = await db.followups.count_documents(
        {**fu_base, "date": {"$gte": today.isoformat()}, "status": {"$ne": "Completed"}})
    overdue = await db.followups.count_documents(
        {**fu_base, "date": {"$lt": today.isoformat()}, "status": {"$ne": "Completed"}})

    inv_q = scope_filter(user, {})
    inv_total = 0
    async for i in db.invoices.find(inv_q, {"total": 1}):
        inv_total += i.get("total", 0)

    if role == "admin":
        low = 0
        async for it in db.inventory.find({}, {"qty": 1, "min_stock": 1}):
            if it.get("qty", 0) <= it.get("min_stock", 0):
                low += 1
        out["cards"] = [
            {"key": "leads", "label": "Total Leads", "value": await db.leads.count_documents({}), "tone": "primary", "icon": "Users"},
            {"key": "new", "label": "New Leads", "value": await db.leads.count_documents({"status": "New Inquiry"}), "tone": "info", "icon": "Sparkles"},
            {"key": "pending", "label": "Pending Follow-ups", "value": pending, "tone": "warning", "icon": "Clock"},
            {"key": "overdue", "label": "Overdue Follow-ups", "value": overdue, "tone": "danger", "icon": "AlarmClock"},
            {"key": "qt", "label": "Total Quotations", "value": await db.quotations.count_documents({}), "tone": "neutral", "icon": "FileText"},
            {"key": "pi", "label": "Proforma Invoices", "value": await db.proformas.count_documents({}), "tone": "neutral", "icon": "FileCheck2"},
            {"key": "inv", "label": "Total Invoices", "value": await db.invoices.count_documents({}), "tone": "neutral", "icon": "ReceiptIndianRupee"},
            {"key": "value", "label": "Total Invoice Value", "value": round(inv_total), "currency": True, "tone": "success", "icon": "TrendingUp"},
            {"key": "cust", "label": "Converted Customers", "value": await db.leads.count_documents({"is_customer": True}), "tone": "success", "icon": "Handshake"},
            {"key": "low", "label": "Low Stock Products", "value": low, "tone": "danger", "icon": "PackageMinus"},
            {"key": "po", "label": "Pending Purchase Orders", "value": await db.purchase_orders.count_documents(
                {"status": {"$in": ["Draft", "Sent", "Approved", "Partially Received"]}}), "tone": "warning", "icon": "Truck"},
        ]
    else:
        out["cards"] = [
            {"key": "leads", "label": "Assigned Leads", "value": await db.leads.count_documents(_own(user)), "tone": "primary", "icon": "Users"},
            {"key": "new", "label": "New Leads", "value": await db.leads.count_documents(
                {"$and": [_own(user), {"status": "New Inquiry"}]}), "tone": "info", "icon": "Sparkles"},
            {"key": "pending", "label": "Pending Follow-ups", "value": pending, "tone": "warning", "icon": "Clock"},
            {"key": "overdue", "label": "Overdue Follow-ups", "value": overdue, "tone": "danger", "icon": "AlarmClock"},
            {"key": "qt", "label": "Quotations Created", "value": await db.quotations.count_documents(inv_q), "tone": "neutral", "icon": "FileText"},
            {"key": "pi", "label": "Proforma Invoices", "value": await db.proformas.count_documents(inv_q), "tone": "neutral", "icon": "FileCheck2"},
            {"key": "inv", "label": "Invoices Created", "value": await db.invoices.count_documents(inv_q), "tone": "neutral", "icon": "ReceiptIndianRupee"},
            {"key": "value", "label": "Total Invoice Value", "value": round(inv_total), "currency": True, "tone": "success", "icon": "TrendingUp"},
        ]

    if role != "admin":
        mstart = today.replace(day=1).isoformat()
        achieved = 0
        async for i in db.invoices.find({"created_by": user["id"], "date": {"$gte": mstart}}, {"total": 1}):
            achieved += i.get("total", 0)
        target = float(user.get("monthly_target") or 0)
        out["target"] = {
            "target": round(target), "achieved": round(achieved),
            "percent": round(achieved / target * 100, 1) if target else 0,
            "month": today.strftime("%B %Y"),
            "days_left": (dt.date(today.year + (today.month == 12), (today.month % 12) + 1, 1) - today).days,
        }

    logf = {} if role == "admin" else {"user_id": user["id"]}
    out["recent"] = await db.activity_logs.find(logf, {"_id": 0}).sort("created_at", -1).to_list(10)
    out["followups"] = await db.followups.find(
        {**fu_base, "status": {"$ne": "Completed"}}, {"_id": 0}).sort("date", 1).to_list(8)
    pipeline = defaultdict(int)
    async for l in db.leads.find(_own(user), {"status": 1}):
        pipeline[l.get("status", "New Inquiry")] += 1
    out["pipeline"] = [{"status": k, "count": v} for k, v in pipeline.items()]
    return out


# ---------------- Analytics ----------------
@router.get("/analytics")
async def analytics(user: dict = Depends(admin_only), date_from: Optional[str] = None,
                    date_to: Optional[str] = None, employee: Optional[str] = None,
                    source: Optional[str] = None, status: Optional[str] = None,
                    product: Optional[str] = None):
    f = {}
    if date_from or date_to:
        rng = {}
        if date_from:
            rng["$gte"] = date_from
        if date_to:
            rng["$lte"] = date_to + "T23:59:59"
        f["created_at"] = rng
    if employee and employee != "all":
        f["assigned_to"] = employee
    if source and source != "all":
        f["source"] = source
    if status and status != "all":
        f["status"] = status
    if product and product != "all":
        f["product"] = product

    leads = await db.leads.find(f, {"_id": 0}).to_list(5000)
    lead_ids = [l["id"] for l in leads]
    quotes = await db.quotations.find({}, {"_id": 0}).to_list(5000)
    pis = await db.proformas.find({}, {"_id": 0}).to_list(5000)
    invs = await db.invoices.find({}, {"_id": 0}).to_list(5000)
    fus = await db.followups.find({}, {"_id": 0}).to_list(10000)

    q_leads = {q.get("lead_id") for q in quotes if q.get("lead_id") in lead_ids}
    p_leads = {p.get("lead_id") for p in pis if p.get("lead_id") in lead_ids}
    i_leads = {i.get("lead_id") for i in invs if i.get("lead_id") in lead_ids}
    total = len(leads) or 1
    contacted = len([l for l in leads if l.get("status") != "New Inquiry"])
    with_fu = len({fu["lead_id"] for fu in fus if fu.get("lead_id") in lead_ids})
    inv_value = sum(i.get("total", 0) for i in invs)
    today = dt.date.today().isoformat()
    overdue = len([fu for fu in fus if fu.get("date", "") < today and fu.get("status") != "Completed"])

    # stage counts also use lead status so seeded data reads sensibly
    stage_q = max(len(q_leads), len([l for l in leads if l.get("status") in (
        "Quotation Created", "Negotiation", "Proforma Invoice Created", "Invoice Created", "Converted")]))
    stage_p = max(len(p_leads), len([l for l in leads if l.get("status") in (
        "Proforma Invoice Created", "Invoice Created", "Converted")]))
    stage_i = max(len(i_leads), len([l for l in leads if l.get("status") in ("Invoice Created", "Converted")]))

    kpis = {
        "total_leads": len(leads), "contacted": contacted, "with_followups": with_fu,
        "stage_quotation": stage_q, "stage_proforma": stage_p, "stage_invoice": stage_i,
        "invoice_value": round(inv_value),
        "lead_to_quotation": round(stage_q / total * 100, 1),
        "quotation_to_invoice": round(stage_i / (stage_q or 1) * 100, 1),
        "lead_to_invoice": round(stage_i / total * 100, 1),
        "avg_followups": round(len(fus) / total, 1),
        "overdue_followups": overdue,
        "lost_leads": len([l for l in leads if l.get("status") == "Lost"]),
    }

    funnel = [
        {"stage": "Leads", "count": len(leads)},
        {"stage": "Contacted", "count": contacted},
        {"stage": "Follow-ups", "count": with_fu},
        {"stage": "Quotation", "count": stage_q},
        {"stage": "Proforma", "count": stage_p},
        {"stage": "Invoice", "count": stage_i},
    ]

    trend = defaultdict(lambda: {"leads": 0, "value": 0})
    for l in leads:
        trend[(l.get("created_at") or "")[:7]]["leads"] += 1
    for i in invs:
        trend[(i.get("date") or i.get("created_at") or "")[:7]]["value"] += i.get("total", 0)
    monthly = [{"month": k, "leads": v["leads"], "value": round(v["value"])}
               for k, v in sorted(trend.items()) if k]

    src = defaultdict(lambda: {"leads": 0, "converted": 0})
    for l in leads:
        s = l.get("source") or "Other"
        src[s]["leads"] += 1
        if l.get("is_customer"):
            src[s]["converted"] += 1
    sources = [{"source": k, **v} for k, v in src.items()]

    prod = defaultdict(lambda: {"qty": 0, "value": 0})
    for i in invs:
        for it in i.get("items", []):
            prod[it.get("name", "Other")]["qty"] += it.get("qty", 0)
            prod[it.get("name", "Other")]["value"] += it.get("qty", 0) * it.get("price", 0)
    if not prod:
        for l in leads:
            if l.get("product"):
                prod[l["product"]]["qty"] += 1
                prod[l["product"]]["value"] += l.get("value", 0)
    products = sorted([{"product": k, "qty": v["qty"], "value": round(v["value"])}
                       for k, v in prod.items()], key=lambda x: -x["value"])[:8]

    staff = await db.users.find({"role": {"$ne": "admin"}}, {"_id": 0, "password": 0}).to_list(200)
    perf = []
    for s in staff:
        sl = [l for l in leads if l.get("assigned_to") == s["id"]]
        created = [l for l in leads if l.get("created_by") == s["id"]]
        sfu = [fu for fu in fus if fu.get("assigned_to") == s["id"]]
        sinv = [i for i in invs if i.get("created_by") == s["id"]]
        conv = len([l for l in sl if l.get("is_customer")])
        perf.append({
            "id": s["id"], "name": s["name"], "role": s["role"],
            "assigned": len(sl), "created": len(created),
            "followups_done": len([f for f in sfu if f.get("status") == "Completed"]),
            "followups_missed": len([f for f in sfu if f.get("date", "") < today and f.get("status") != "Completed"]),
            "quotations": len([q for q in quotes if q.get("created_by") == s["id"]]),
            "proformas": len([p for p in pis if p.get("created_by") == s["id"]]),
            "invoices": len(sinv),
            "invoice_value": round(sum(i.get("total", 0) for i in sinv)),
            "conversion": round(conv / (len(sl) or 1) * 100, 1),
        })
    perf.sort(key=lambda x: -x["invoice_value"])

    fu_perf = [
        {"name": "Completed", "count": len([f for f in fus if f.get("status") == "Completed"])},
        {"name": "Scheduled", "count": len([f for f in fus if f.get("status") == "Scheduled"])},
        {"name": "Overdue", "count": overdue},
    ]
    return {"kpis": kpis, "funnel": funnel, "monthly": monthly, "sources": sources,
            "products": products, "performance": perf, "followup_performance": fu_perf}


# ---------------- Settings ----------------
@router.get("/settings")
async def get_settings(user: dict = Depends(get_current_user)):
    s = await db.settings.find_one({"_id": "app"}, {"_id": 0}) or {}
    if user.get("role") != "admin":
        return {"company": s.get("company"), "bank": s.get("bank"), "terms": s.get("terms"),
                "tax_rates": s.get("tax_rates"), "pricing": s.get("pricing")}
    if s.get("email", {}).get("smtp_password"):
        s["email"]["smtp_password"] = "********"
    return s


@router.patch("/settings")
async def update_settings(body: dict, user: dict = Depends(admin_only)):
    body.pop("_id", None)
    if body.get("email", {}).get("smtp_password") == "********":
        body["email"].pop("smtp_password")
        cur = await db.settings.find_one({"_id": "app"}) or {}
        body["email"]["smtp_password"] = (cur.get("email") or {}).get("smtp_password", "")
    await db.settings.update_one({"_id": "app"}, {"$set": body}, upsert=True)
    await log(user, "update", "settings", f"Updated settings: {', '.join(body.keys())}", "settings")
    s = await db.settings.find_one({"_id": "app"}, {"_id": 0})
    if s.get("email", {}).get("smtp_password"):
        s["email"]["smtp_password"] = "********"
    return s


# ---------------- Activity / Notifications / Outbox ----------------
@router.get("/activity")
async def activity(user: dict = Depends(get_current_user), module: Optional[str] = None,
                   q: Optional[str] = None, limit: int = 200):
    f = {} if user.get("role") == "admin" else {"user_id": user["id"]}
    if module and module != "all":
        f["module"] = module
    if q:
        f["$or"] = [{k: {"$regex": q, "$options": "i"}} for k in ("record", "ref", "user_name", "user_email")]
    return await db.activity_logs.find(f, {"_id": 0}).sort("created_at", -1).to_list(limit)


@router.get("/notifications")
async def notifications(user: dict = Depends(get_current_user)):
    items = await db.notifications.find({"user_id": user["id"]}, {"_id": 0}).sort("created_at", -1).to_list(60)
    return {"items": items, "unread": len([i for i in items if not i.get("read")])}


@router.post("/notifications/read")
async def mark_read(body: dict, user: dict = Depends(get_current_user)):
    if body.get("id"):
        await db.notifications.update_one({"id": body["id"], "user_id": user["id"]}, {"$set": {"read": True}})
    else:
        await db.notifications.update_many({"user_id": user["id"]}, {"$set": {"read": True}})
    return {"ok": True}


@router.get("/email-outbox")
async def outbox(user: dict = Depends(admin_only), limit: int = 100):
    return await db.email_outbox.find({}, {"_id": 0}).sort("created_at", -1).to_list(limit)


class TestEmailIn(BaseModel):
    to: str


@router.post("/email-test")
async def email_test(body: TestEmailIn, user: dict = Depends(admin_only)):
    from ..emailer import send_email
    return await send_email([body.to], "Megatronix Vision - test email",
                            "<p>This is a test email from your ERP. If you received it, SMTP is working.</p>",
                            kind="test")


# ---------------- Global search ----------------
@router.get("/search")
async def global_search(q: str, user: dict = Depends(get_current_user)):
    if not q or len(q) < 2:
        return {"results": []}
    rx = {"$regex": q, "$options": "i"}
    out = []
    from .crm import lead_scope
    async for l in db.leads.find(lead_scope(user, {"$or": [
            {"customer_name": rx}, {"company": rx}, {"phone": rx}, {"email": rx}, {"lead_no": rx}]}),
            {"_id": 0}).limit(6):
        out.append({"type": "Customer" if l.get("is_customer") else "Lead", "title": l["customer_name"],
                    "subtitle": f"{l.get('lead_no')} . {l.get('company')}",
                    "link": f"/app/{'customers' if l.get('is_customer') else 'crm'}?open={l['id']}"})
    for coll, kind, path in [("quotations", "Quotation", "quotations"), ("proformas", "Proforma Invoice", "proformas"),
                             ("invoices", "Invoice", "invoices"), ("purchase_orders", "Purchase Order", "purchase-orders")]:
        async for d in db[coll].find(scope_filter(user, {"$or": [
                {"number": rx}, {"customer_name": rx}, {"company": rx}, {"supplier_name": rx}]}),
                {"_id": 0}).limit(4):
            out.append({"type": kind, "title": d.get("number"),
                        "subtitle": d.get("customer_name") or d.get("supplier_name") or "",
                        "link": f"/app/{path}?open={d['id']}"})
    async for p in db.inventory.find({"$or": [{"product_name": rx}, {"sku": rx}, {"barcode": rx}]}, {"_id": 0}).limit(4):
        out.append({"type": "Product", "title": p.get("product_name"),
                    "subtitle": f"{p.get('sku')} . {p.get('qty')} in stock", "link": "/app/inventory"})
    return {"results": out}
