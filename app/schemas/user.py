"""
用户相关 Pydantic 模型（请求/响应校验）
"""
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator


# ============================================================
# 请求模型
# ============================================================
class UserRegisterRequest(BaseModel):
    """注册请求"""
    username: str = Field(..., min_length=3, max_length=50, description="用户名（3-50字符）")
    password: str = Field(..., min_length=6, max_length=100, description="密码（6-100字符）")
    confirm_password: str = Field(..., description="确认密码")
    email: Optional[str] = Field(None, max_length=100, description="邮箱（可选）")

    @field_validator("confirm_password")
    @classmethod
    def passwords_match(cls, v, info):
        """校验两次密码一致"""
        if "password" in info.data and v != info.data["password"]:
            raise ValueError("两次输入的密码不一致")
        return v


class UserLoginRequest(BaseModel):
    """登录请求"""
    username: str = Field(..., description="用户名")
    password: str = Field(..., description="密码")


# ============================================================
# 响应模型
# ============================================================
class UserResponse(BaseModel):
    """用户信息响应（不返回密码哈希）"""
    id: int
    username: str
    email: Optional[str] = None
    nickname: Optional[str] = None
    avatar_url: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class TokenResponse(BaseModel):
    """登录/注册成功返回的Token和用户信息"""
    access_token: str
    token_type: str = "bearer"
    user: UserResponse
