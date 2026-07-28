import datetime as dt
import random
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field

from ..db import db
from ..emailer import send_email
from ..security import (create_token, get_current_user, get_permissions,
                        hash_password, new_id, now_iso, verify_password)
from ..utils import log

router = APIRouter(prefix="/auth", tags=["auth"])


def code6():
    return f"{random.randint(100000, 999999)}"


class SignupIn(BaseModel):
    name: str = Field(min_length=2)
    email: EmailStr
    password: str = Field(min_length=8)
    phone: Optional[str] = ""
    company: Optional[str] = ""


class VerifyIn(BaseModel):
    email: EmailStr
    code: str


class LoginIn(BaseModel):
    email: EmailStr
    password: str
    remember: bool = False


class ForgotIn(BaseModel):
    email: EmailStr


class ResetIn(BaseModel):
    email: EmailStr
    code: str
    password: str = Field(min_length=8)


def public_user(u: dict) -> dict:
    u = dict(u)
    u.pop("password", None)
    u.pop("_id", None)
    return u


@router.post("/signup")
async def signup(body: SignupIn):
    if await db.users.find_one({"email": body.email.lower()}):
        raise HTTPException(400, "An account with this email already exists.")
    code = code6()
    uid = new_id()
    await db.users.insert_one({
        "id": uid, "name": body.name, "email": body.email.lower(),
        "password": hash_password(body.password), "role": "staff",
        "designation": "", "department": "", "phone": body.phone or "",
        "active": True, "verified": False, "avatar": "", "theme": "light",
        "created_at": now_iso(), "last_login": None, "permission_overrides": {},
    })
    await db.verifications.insert_one({
        "id": new_id(), "email": body.email.lower(), "code": code, "kind": "signup",
        "expires": (dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=30)).isoformat(),
        "used": False, "created_at": now_iso(),
    })
    res = await send_email(
        [body.email], "Verify your Megatronix Vision account",
        f"<p>Hello {body.name},</p><p>Your verification code is:</p>"
        f"<h2 style='letter-spacing:6px'>{code}</h2><p>This code expires in 30 minutes.</p>",
        kind="verification", meta={"user_id": uid},
    )
    return {"ok": True, "delivery": res["status"],
            "dev_code": code if res["status"] != "sent" else None,
            "message": "Verification code sent." if res["status"] == "sent"
            else "SMTP is not configured yet, so your code is shown below and saved in the Email Outbox."}


@router.post("/verify")
async def verify(body: VerifyIn):
    v = await db.verifications.find_one(
        {"email": body.email.lower(), "code": body.code, "kind": "signup", "used": False})
    if not v:
        raise HTTPException(400, "Invalid or already used verification code.")
    if v["expires"] < now_iso():
        raise HTTPException(400, "This code has expired. Please request a new one.")
    await db.verifications.update_one({"id": v["id"]}, {"$set": {"used": True}})
    await db.users.update_one({"email": body.email.lower()}, {"$set": {"verified": True}})
    return {"ok": True, "message": "Email verified. You can now sign in."}


@router.post("/login")
async def login(body: LoginIn):
    u = await db.users.find_one({"email": body.email.lower()})
    if not u or not verify_password(body.password, u.get("password", "")):
        raise HTTPException(401, "Incorrect email or password.")
    if not u.get("active", True):
        raise HTTPException(403, "This account has been deactivated. Please contact your administrator.")
    if not u.get("verified", False):
        raise HTTPException(403, "Please verify your email address before signing in.")
    await db.users.update_one({"id": u["id"]}, {"$set": {"last_login": now_iso()}})
    u["last_login"] = now_iso()
    await log(u, "login", "auth", "Signed in", u["email"])
    return {"token": create_token(u["id"], body.remember), "user": public_user(u),
            "permissions": await get_permissions(u)}


@router.post("/forgot-password")
async def forgot(body: ForgotIn):
    u = await db.users.find_one({"email": body.email.lower()})
    generic = {"ok": True, "message": "If an account exists for this email, a reset code has been sent."}
    if not u:
        return generic
    code = code6()
    await db.verifications.insert_one({
        "id": new_id(), "email": body.email.lower(), "code": code, "kind": "reset",
        "expires": (dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=30)).isoformat(),
        "used": False, "created_at": now_iso(),
    })
    res = await send_email(
        [body.email], "Reset your Megatronix Vision password",
        f"<p>Hello {u.get('name')},</p><p>Your password reset code is:</p>"
        f"<h2 style='letter-spacing:6px'>{code}</h2><p>This code expires in 30 minutes. "
        f"If you did not request this, you can safely ignore this email.</p>",
        kind="password_reset",
    )
    generic["delivery"] = res["status"]
    if res["status"] != "sent":
        generic["dev_code"] = code
        generic["message"] = "SMTP is not configured yet, so your reset code is shown below and saved in the Email Outbox."
    return generic


@router.post("/reset-password")
async def reset(body: ResetIn):
    v = await db.verifications.find_one(
        {"email": body.email.lower(), "code": body.code, "kind": "reset", "used": False})
    if not v:
        raise HTTPException(400, "Invalid or already used reset code.")
    if v["expires"] < now_iso():
        raise HTTPException(400, "This code has expired. Please request a new one.")
    await db.verifications.update_one({"id": v["id"]}, {"$set": {"used": True}})
    await db.users.update_one({"email": body.email.lower()},
                              {"$set": {"password": hash_password(body.password)}})
    return {"ok": True, "message": "Password updated. You can now sign in."}


@router.get("/me")
async def me(user: dict = Depends(get_current_user)):
    return {"user": public_user(user), "permissions": await get_permissions(user)}


class ProfileIn(BaseModel):
    name: Optional[str] = None
    phone: Optional[str] = None
    avatar: Optional[str] = None
    theme: Optional[str] = None


@router.patch("/me")
async def update_me(body: ProfileIn, user: dict = Depends(get_current_user)):
    upd = {k: v for k, v in body.model_dump().items() if v is not None}
    if upd:
        await db.users.update_one({"id": user["id"]}, {"$set": upd})
        await log(user, "update", "profile", "Updated own profile", user["email"],
                  [{"field": k, "from": user.get(k), "to": v} for k, v in upd.items()])
    u = await db.users.find_one({"id": user["id"]}, {"_id": 0})
    return {"user": public_user(u)}


class PasswordIn(BaseModel):
    current: str
    new_password: str = Field(min_length=8)


@router.post("/change-password")
async def change_password(body: PasswordIn, user: dict = Depends(get_current_user)):
    full = await db.users.find_one({"id": user["id"]})
    if not verify_password(body.current, full.get("password", "")):
        raise HTTPException(400, "Your current password is incorrect.")
    await db.users.update_one({"id": user["id"]}, {"$set": {"password": hash_password(body.new_password)}})
    await log(user, "update", "profile", "Changed own password", user["email"])
    return {"ok": True, "message": "Password changed successfully."}


@router.post("/logout")
async def logout(user: dict = Depends(get_current_user)):
    await log(user, "logout", "auth", "Signed out", user["email"])
    return {"ok": True}
