"""Physical stock audits: count, compare, and get an admin decision."""
from typing import List, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from ..db import db, next_number
from ..security import admin_only, new_id, now_iso, require
from ..stock import record_move
from ..utils import admin_ids, clean, log, notify

router = APIRouter(tags=["stock-audits"])


class AuditItem(BaseModel):
    product_id: str
    physical_qty: float = 0
    remarks: Optional[str] = ""


class AuditIn(BaseModel):
    remarks: Optional[str] = ""
    items: List[AuditItem] = []


class DecisionIn(BaseModel):
    remarks: Optional[str] = ""
    adjust_stock: bool = True


@router.get("/stock-audits")
async def list_audits(user: dict = Depends(require("stock_audit", "view")),
                      status: Optional[str] = None):
    f = {} if user.get("role") == "admin" else {"created_by": user["id"]}
    if status and status != "all":
        f["status"] = status
    return await db.stock_audits.find(f, {"_id": 0}).sort("created_at", -1).to_list(200)


@router.post("/stock-audits")
async def create_audit(body: AuditIn, user: dict = Depends(require("stock_audit", "add"))):
    if not body.items:
        raise HTTPException(400, "Enter the counted quantity for at least one product.")
    lines, variance_lines = [], 0
    for it in body.items:
        inv = await db.inventory.find_one({"product_id": it.product_id}, {"_id": 0})
        if not inv:
            continue
        system_qty = float(inv.get("qty") or 0)
        variance = round(float(it.physical_qty) - system_qty, 3)
        if variance != 0:
            variance_lines += 1
        lines.append({
            "product_id": it.product_id, "product_name": inv.get("product_name"),
            "sku": inv.get("sku"), "category": inv.get("category"),
            "system_qty": system_qty, "physical_qty": float(it.physical_qty),
            "variance": variance, "remarks": it.remarks or "",
            "value_impact": round(variance * float(inv.get("purchase_cost") or 0), 2),
        })
    if not lines:
        raise HTTPException(400, "None of the selected products exist in inventory.")
    doc = {
        "id": new_id(), "number": await next_number("audit"), "status": "Pending Approval",
        "remarks": body.remarks or "", "items": lines, "counted_lines": len(lines),
        "variance_lines": variance_lines,
        "value_impact": round(sum(l["value_impact"] for l in lines), 2),
        "created_by": user["id"], "created_by_name": user["name"],
        "created_at": now_iso(), "updated_at": now_iso(),
        "decision_by_name": "", "decision_remarks": "", "decided_at": "",
        "stock_adjusted": False,
    }
    await db.stock_audits.insert_one(dict(doc))
    await log(user, "create", "inventory",
              f"Stock audit {doc['number']} - {len(lines)} products counted, "
              f"{variance_lines} mismatch(es)", doc["number"])
    await notify(await admin_ids(), "Stock audit awaiting approval",
                 f"{user['name']} counted {len(lines)} product(s) in {doc['number']} and found "
                 f"{variance_lines} mismatch(es). Please review and approve.",
                 "warning" if variance_lines else "info", "/app/inventory")
    return clean(doc)


@router.get("/stock-audits/{aid}")
async def get_audit(aid: str, user: dict = Depends(require("stock_audit", "view"))):
    f = {"id": aid} if user.get("role") == "admin" else {"id": aid, "created_by": user["id"]}
    doc = await db.stock_audits.find_one(f, {"_id": 0})
    if not doc:
        raise HTTPException(404, "Stock audit not found or you do not have access to it.")
    return doc


async def _decide(aid: str, approve: bool, body: DecisionIn, user: dict):
    audit = await db.stock_audits.find_one({"id": aid}, {"_id": 0})
    if not audit:
        raise HTTPException(404, "Stock audit not found.")
    if audit.get("status") != "Pending Approval":
        raise HTTPException(400, f"This audit was already {audit.get('status').lower()}.")
    adjusted = False
    if approve and body.adjust_stock:
        for l in audit.get("items", []):
            if not l.get("variance"):
                continue
            product = await db.products.find_one({"id": l["product_id"]}, {"_id": 0})
            if not product:
                continue
            await record_move(
                user, product, "in" if l["variance"] > 0 else "out", abs(l["variance"]),
                "Stock audit adjustment", reference=audit["number"],
                extra={"audit_id": aid})
            adjusted = True
    status = "Approved" if approve else "Rejected"
    await db.stock_audits.update_one({"id": aid}, {"$set": {
        "status": status, "decision_remarks": body.remarks or "",
        "decision_by": user["id"], "decision_by_name": user["name"],
        "decided_at": now_iso(), "updated_at": now_iso(), "stock_adjusted": adjusted}})
    await log(user, "approve" if approve else "update", "inventory",
              f"Stock audit {audit['number']} {status.lower()}"
              + (" and stock corrected" if adjusted else ""), audit["number"],
              [{"field": "status", "from": audit.get("status"), "to": status}])
    await notify(audit.get("created_by"), f"Stock audit {status.lower()}",
                 f"{user['name']} {status.lower()} {audit['number']}."
                 + (f" Remarks: {body.remarks}" if body.remarks else ""),
                 "success" if approve else "danger", "/app/inventory")
    return await db.stock_audits.find_one({"id": aid}, {"_id": 0})


@router.post("/stock-audits/{aid}/approve")
async def approve_audit(aid: str, body: DecisionIn, user: dict = Depends(admin_only)):
    return await _decide(aid, True, body, user)


@router.post("/stock-audits/{aid}/reject")
async def reject_audit(aid: str, body: DecisionIn, user: dict = Depends(admin_only)):
    if not (body.remarks or "").strip():
        raise HTTPException(400, "Please add a remark explaining why the audit is rejected.")
    return await _decide(aid, False, body, user)
