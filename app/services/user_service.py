"""
用户业务服务层

处理用户注册、登录、查询等业务逻辑。
"""
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password, verify_password, create_access_token
from app.models.user import User
from app.schemas.user import UserRegisterRequest, UserLoginRequest, UserResponse, TokenResponse
from app.core.exceptions import ConflictException, UnauthorizedException, BadRequestException
from app.utils.logger_handler import logger


class UserService:
    """用户服务"""

    async def get_by_username(self, db: AsyncSession, username: str) -> Optional[User]:
        """根据用户名查询用户"""
        result = await db.execute(select(User).where(User.username == username))
        return result.scalar_one_or_none()

    async def get_by_id(self, db: AsyncSession, user_id: int) -> Optional[User]:
        """根据ID查询用户"""
        result = await db.execute(select(User).where(User.id == user_id))
        return result.scalar_one_or_none()

    async def register(self, db: AsyncSession, req: UserRegisterRequest) -> TokenResponse:
        """
        用户注册

        流程：
        1. 检查用户名是否已存在
        2. 密码哈希
        3. 创建用户
        4. 生成JWT Token
        5. 返回 Token + 用户信息
        """
        # 1. 检查用户名是否已存在
        existing = await self.get_by_username(db, req.username)
        if existing:
            raise ConflictException(f"用户名 '{req.username}' 已被注册")

        # 2. 密码哈希
        hashed_pwd = hash_password(req.password)

        # 3. 创建用户
        user = User(
            username=req.username,
            email=req.email,
            hashed_password=hashed_pwd,
            nickname=req.username,  # 默认昵称=用户名
        )
        db.add(user)
        await db.commit()
        await db.refresh(user)

        logger.info(f"[用户注册] 新用户注册成功: id={user.id}, username={user.username}")

        # 4. 生成Token
        token = create_access_token(user.id)

        # 5. 返回
        return TokenResponse(
            access_token=token,
            token_type="bearer",
            user=UserResponse.model_validate(user),
        )

    async def login(self, db: AsyncSession, req: UserLoginRequest) -> TokenResponse:
        """
        用户登录

        流程：
        1. 根据用户名查询用户
        2. 校验密码
        3. 生成JWT Token
        4. 返回 Token + 用户信息
        """
        # 1. 查询用户
        user = await self.get_by_username(db, req.username)
        if not user:
            raise UnauthorizedException("用户名或密码错误")

        # 2. 校验密码
        if not verify_password(req.password, user.hashed_password):
            raise UnauthorizedException("用户名或密码错误")

        # 3. 检查账号是否启用
        if not user.is_active:
            raise BadRequestException("账号已被禁用，请联系管理员")

        logger.info(f"[用户登录] 用户登录成功: id={user.id}, username={user.username}")

        # 4. 生成Token
        token = create_access_token(user.id)

        # 5. 返回
        return TokenResponse(
            access_token=token,
            token_type="bearer",
            user=UserResponse.model_validate(user),
        )


# 全局单例
user_service = UserService()
