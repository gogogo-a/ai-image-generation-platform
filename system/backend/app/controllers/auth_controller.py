from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse

from ..database import connect
from ..dependencies import current_user, user_response
from ..schemas import LoginRequest, PasswordChangeRequest, RegisterRequest
from ..services.auth_service import change_user_password, get_invite_info, login_user, register_user


router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login")
def login(payload: LoginRequest):
    data = login_user(payload.account or payload.email, payload.password)
    response = JSONResponse(data)
    response.set_cookie("session_token", data["token"], httponly=True, samesite="lax")
    return response


@router.post("/register")
def register(payload: RegisterRequest):
    data = register_user(payload.invite_code, payload.password)
    response = JSONResponse(data)
    response.set_cookie("session_token", data["token"], httponly=True, samesite="lax")
    return response


@router.get("/invite")
def invite_info(code: str = Query(min_length=8, max_length=80)):
    return get_invite_info(code)


@router.post("/logout")
def logout(request: Request, user: dict = Depends(current_user)):
    token = request.cookies.get("session_token") or request.headers.get("authorization", "").replace("Bearer ", "")
    with connect() as conn:
        conn.execute("DELETE FROM sessions WHERE token = ?", (token,))
    response = JSONResponse({"ok": True})
    response.delete_cookie("session_token")
    return response


@router.get("/me")
def me(user: dict = Depends(current_user)):
    return {"user": user_response(user)}


@router.put("/me/password")
def change_password(payload: PasswordChangeRequest, user: dict = Depends(current_user)):
    return change_user_password(user["id"], payload.old_password, payload.password)
