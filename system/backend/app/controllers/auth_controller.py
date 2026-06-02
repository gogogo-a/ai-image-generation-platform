from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from ..database import connect
from ..dependencies import current_user, user_response
from ..schemas import LoginRequest, RegisterRequest
from ..services.auth_service import login_user, register_user


router = APIRouter(prefix="/api/auth", tags=["auth"])


@router.post("/login")
def login(payload: LoginRequest):
    data = login_user(payload.username, payload.password)
    response = JSONResponse(data)
    response.set_cookie("session_token", data["token"], httponly=True, samesite="lax")
    return response


@router.post("/register")
def register(payload: RegisterRequest):
    data = register_user(payload.invite_code, payload.username, payload.password)
    response = JSONResponse(data)
    response.set_cookie("session_token", data["token"], httponly=True, samesite="lax")
    return response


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
