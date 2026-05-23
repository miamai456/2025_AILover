import os
from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..models.base import get_db
from ..models.user import User
from ..services.auth import hash_password, verify_password, create_token, decode_token

router = APIRouter()
security = HTTPBearer(auto_error=False)


class RegisterRequest(BaseModel):
    username: str
    password: str


class LoginRequest(BaseModel):
    username: str
    password: str


def _admin_usernames() -> set[str]:
    raw = os.getenv("ADMIN_USERNAMES", "")
    return {item.strip() for item in raw.split(",") if item.strip()}


def is_admin_user(user: User | None) -> bool:
    if not user:
        return False
    admins = _admin_usernames()
    return bool(admins and user.username in admins)


def get_current_user(
    cred: HTTPAuthorizationCredentials | None = Depends(security),
    db: Session = Depends(get_db),
) -> User | None:
    if not cred or not cred.credentials:
        return None
    username = decode_token(cred.credentials)
    if not username:
        return None
    return db.query(User).filter(User.username == username).first()


def require_user(user: User | None = Depends(get_current_user)) -> User:
    if not user:
        raise HTTPException(401, "Not authenticated")
    return user


def require_admin(user: User = Depends(require_user)) -> User:
    if not is_admin_user(user):
        raise HTTPException(403, "Admin access required")
    return user


@router.post("/auth/register")
def register(req: RegisterRequest, db: Session = Depends(get_db)):
    username = req.username.strip()
    if len(username) < 2 or len(username) > 32:
        raise HTTPException(400, "Username must be 2-32 characters")
    if len(req.password) < 6:
        raise HTTPException(400, "Password must be at least 6 characters")
    if db.query(User).filter(User.username == username).first():
        raise HTTPException(400, "Username already exists")
    try:
        user = User(username=username, password_hash=hash_password(req.password))
        db.add(user)
        db.commit()
        db.refresh(user)
        token = create_token(user.username)
        return {"token": token, "username": user.username}
    except Exception as e:
        db.rollback()
        raise HTTPException(500, str(e))


@router.post("/auth/login")
def login(req: LoginRequest, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == req.username.strip()).first()
    if not user or not verify_password(req.password, user.password_hash):
        raise HTTPException(401, "Invalid username or password")
    token = create_token(user.username)
    return {"token": token, "username": user.username}


@router.get("/auth/me")
def me(user: User = Depends(require_user)):
    return {"username": user.username, "is_admin": is_admin_user(user)}
