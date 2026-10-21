"""注册与登录仅返回公开身份字段，数据库只保存 bcrypt 散列。"""

from fastapi import APIRouter, HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.dependencies import CurrentUser, Database
from app.api.schemas import Credentials, Registration, TokenRead, UserRead
from app.core.config import settings
from app.core.security import create_access_token, hash_password, verify_password
from app.models import User

router = APIRouter(prefix="/api/auth")


@router.post("/register", response_model=UserRead, status_code=201)
async def register(body: Registration, db: Database):
    user = User(
        email=body.email,
        password_hash=hash_password(body.password),
        daily_quota=settings.default_daily_quota,
    )
    db.add(user)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=409, detail="邮箱已注册") from None
    return user


@router.post("/login", response_model=TokenRead)
async def login(body: Credentials, db: Database):
    user = await db.scalar(select(User).where(User.email == body.email))
    if user is None or not verify_password(body.password, user.password_hash) or not user.is_active:
        raise HTTPException(status_code=401, detail="邮箱或密码错误")
    return TokenRead(
        access_token=create_access_token(str(user.id)),
        expires_in=settings.access_token_expire_minutes * 60,
    )


@router.get("/me", response_model=UserRead)
async def me(user: CurrentUser):
    return user
