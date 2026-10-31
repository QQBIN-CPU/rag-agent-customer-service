"""
认证路由：注册、登录、获取当前用户信息
"""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.response import make_response
from app.db.session import get_db
from app.api.deps import get_current_user
from app.schemas.user import (
    UserRegisterRequest,
    UserLoginRequest,
    UserResponse,
    TokenResponse,
)
from app.services.user_service import user_service
from app.models.user import User

router = APIRouter(prefix="/auth", tags=["认证"])


@router.post("/register", summary="用户注册")
async def register(
    req: UserRegisterRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    用户注册

    - 用户名 3-50 字符
    - 密码 6-100 字符
    - 两次密码必须一致
    - 注册成功后自动登录，返回 JWT Token
    """
    result = await user_service.register(db, req)
    return make_response(data=result.model_dump(), message="注册成功")


@router.post("/login", summary="用户登录")
async def login(
    req: UserLoginRequest,
    db: AsyncSession = Depends(get_db),
):
    """
    用户登录

    - 用户名 + 密码
    - 登录成功返回 JWT Token，后续请求在 Header 中带 Authorization: Bearer <token>
    """
    result = await user_service.login(db, req)
    return make_response(data=result.model_dump(), message="登录成功")


@router.get("/me", summary="获取当前登录用户信息")
async def get_me(current_user: User = Depends(get_current_user)):
    """
    获取当前登录用户的信息（需要登录）。

    返回用户的基本信息，不包含密码。
    """
    return make_response(data=UserResponse.model_validate(current_user).model_dump())
