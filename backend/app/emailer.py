"""Email engine. Sends via SMTP when configured, otherwise queues to the
in-app Email Outbox so nothing is ever lost. Credentials can be supplied by
environment variables or by the Admin in Settings -> Email Configuration."""
import os
import re
import smtplib
import ssl
from email.message import EmailMessage
from typing import List, Optional

from .db import db
from .security import new_id, now_iso


async def get_email_config() -> dict:
    s = await db.settings.find_one({"_id": "app"}) or {}
    cfg = dict(s.get("email") or {})
    cfg["smtp_host"] = cfg.get("smtp_host") or os.environ.get("SMTP_HOST") or ""
    cfg["smtp_port"] = int(cfg.get("smtp_port") or os.environ.get("SMTP_PORT") or 587)
    cfg["smtp_user"] = cfg.get("smtp_user") or os.environ.get("SMTP_USER") or ""
    cfg["smtp_password"] = cfg.get("smtp_password") or os.environ.get("SMTP_PASSWORD") or ""
    cfg["from_email"] = cfg.get("from_email") or os.environ.get("FROM_EMAIL") or "no-reply@megatronixvision.com"
    cfg["from_name"] = cfg.get("from_name") or "Megatronix Vision"
    return cfg


def render(template: str, ctx: dict) -> str:
    def sub(m):
        return str(ctx.get(m.group(1), m.group(0)))
    return re.sub(r"\{(\w+)\}", sub, template or "")


async def send_email(
    to: List[str],
    subject: str,
    body: str,
    cc: Optional[List[str]] = None,
    kind: str = "general",
    meta: Optional[dict] = None,
) -> dict:
    cfg = await get_email_config()
    cc = [c for c in (cc or []) if c]
    to = [t for t in (to or []) if t]
    record = {
        "id": new_id(),
        "to": to,
        "cc": cc,
        "subject": subject,
        "body": body,
        "kind": kind,
        "meta": meta or {},
        "created_at": now_iso(),
        "status": "queued",
        "error": None,
    }
    if cfg["smtp_host"] and cfg["smtp_user"]:
        try:
            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = f"{cfg['from_name']} <{cfg['from_email']}>"
            msg["To"] = ", ".join(to)
            if cc:
                msg["Cc"] = ", ".join(cc)
            if cfg.get("reply_to"):
                msg["Reply-To"] = cfg["reply_to"]
            msg.set_content(re.sub(r"<[^>]+>", "", body))
            msg.add_alternative(body if "<" in body else body.replace("\n", "<br/>"), subtype="html")
            ctx = ssl.create_default_context()
            if int(cfg["smtp_port"]) == 465:
                with smtplib.SMTP_SSL(cfg["smtp_host"], 465, context=ctx, timeout=20) as s:
                    s.login(cfg["smtp_user"], cfg["smtp_password"])
                    s.send_message(msg)
            else:
                with smtplib.SMTP(cfg["smtp_host"], int(cfg["smtp_port"]), timeout=20) as s:
                    s.starttls(context=ctx)
                    s.login(cfg["smtp_user"], cfg["smtp_password"])
                    s.send_message(msg)
            record["status"] = "sent"
        except Exception as e:  # pragma: no cover
            record["status"] = "failed"
            record["error"] = str(e)
    else:
        record["status"] = "outbox"
        record["error"] = "SMTP not configured - message stored in Email Outbox"
    await db.email_outbox.insert_one(dict(record))
    record.pop("_id", None)
    return record


async def default_cc(doc_kind: str) -> List[str]:
    s = await db.settings.find_one({"_id": "app"}) or {}
    rules = ((s.get("email") or {}).get("cc_rules") or {})
    return [e for e in (rules.get(doc_kind) or []) if e]
