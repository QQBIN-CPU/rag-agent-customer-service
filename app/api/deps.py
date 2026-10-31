"""
API 依赖注入

提供通用的依赖注入函数，如获取当前登录用户、数据库会话等。
"""
from fastapi import Depends
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import get_user_id_from_token
from app.core.exceptions import UnauthorizedException
from app.db.session import get_db
from app.services.user_service import user_service

# OAuth2 密码流：从 Authorization: Bearer <token> 中提取 token
# tokenUrl 指向登录接口（Swagger UI 的"Authorize"按钮会用这个地址获取token）
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")


async def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: AsyncSession = Depends(get_db),
):
    """
    获取当前登录用户（依赖注入）。

    流程：
    1. 从 Authorization header 提取 JWT Token
    2. 解析 Token 获取 user_id
    3. 从数据库查询用户
    4. 返回用户对象

    未登录或 Token 无效时抛出 401 异常。

    用法：
        @router.get("/me")
        async def me(current_user: User = Depends(get_current_user)):
            return current_user
    """
    # 1. 解析 Token
    user_id = get_user_id_from_token(token)
    if not user_id:
        raise UnauthorizedException("登录已过期或无效，请重新登录")

    # 2. 查询用户
    user = await user_service.get_by_id(db, user_id)
    if not user:
        raise UnauthorizedException("用户不存在")

    if not user.is_active:
        raise UnauthorizedException("账号已被禁用")

    return user
