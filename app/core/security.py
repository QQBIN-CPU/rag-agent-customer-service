"""
安全模块：JWT 鉴权 + 密码哈希

提供：
  - hash_password / verify_password：密码加密与校验（bcrypt）
  - create_access_token / create_refresh_token：生成JWT Token
  - decode_token：解析并验证JWT Token
"""
from datetime import datetime, timedelta, timezone
from typing import Optional

from jose import JWTError, jwt
from passlib.context import CryptContext

from app.core.config import settings

# 密码哈希上下文（bcrypt 算法，自动处理盐值）
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


# ============================================================
# 密码哈希
# ============================================================
def hash_password(password: str) -> str:
    """
    对明文密码进行哈希加密。

    使用 bcrypt 算法，自动生成随机盐值，相同密码每次哈希结果不同。
    数据库只存储哈希值，不存储明文密码。

    Args:
        password: 明文密码

    Returns:
        哈希后的密码字符串
    """
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    """
    校验明文密码是否与哈希密码匹配。

    Args:
        plain_password: 用户输入的明文密码
        hashed_password: 数据库中存储的哈希密码

    Returns:
        True=匹配，False=不匹配
    """
    return pwd_context.verify(plain_password, hashed_password)


# ============================================================
# JWT Token
# ============================================================
def _create_token(
    subject: str,
    token_type: str,
    expires_delta: timedelta,
    extra_claims: Optional[dict] = None,
) -> str:
    """
    内部通用：创建 JWT Token。

    Args:
        subject: 主题（通常是用户ID的字符串形式）
        token_type: Token 类型（access / refresh）
        expires_delta: 有效期
        extra_claims: 额外声明（如角色、用户名等）

    Returns:
        编码后的 JWT 字符串
    """
    now = datetime.now(timezone.utc)
    payload = {
        "sub": subject,                    # 主题：用户ID
        "type": token_type,                # Token类型
        "iat": now,                        # 签发时间
        "exp": now + expires_delta,        # 过期时间
    }
    if extra_claims:
        payload.update(extra_claims)

    return jwt.encode(
        payload,
        settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
    )


def create_access_token(user_id: int, extra_claims: Optional[dict] = None) -> str:
    """
    创建 Access Token（短期，用于接口鉴权）。

    Args:
        user_id: 用户ID
        extra_claims: 额外声明（如 username, role）

    Returns:
        JWT Access Token 字符串
    """
    return _create_token(
        subject=str(user_id),
        token_type="access",
        expires_delta=timedelta(minutes=settings.jwt_access_token_expire_minutes),
        extra_claims=extra_claims,
    )


def create_refresh_token(user_id: int) -> str:
    """
    创建 Refresh Token（长期，用于刷新 Access Token）。

    Args:
        user_id: 用户ID

    Returns:
        JWT Refresh Token 字符串
    """
    return _create_token(
        subject=str(user_id),
        token_type="refresh",
        expires_delta=timedelta(days=settings.jwt_refresh_token_expire_days),
    )


def decode_token(token: str) -> Optional[dict]:
    """
    解析并验证 JWT Token。

    验证内容：
      - 签名是否正确
      - 是否过期
      - 算法是否匹配

    Args:
        token: JWT 字符串

    Returns:
        解析后的 payload 字典；验证失败返回 None
    """
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
        )
        return payload
    except JWTError:
        return None


def get_user_id_from_token(token: str) -> Optional[int]:
    """
    从 Token 中提取用户ID。

    Args:
        token: JWT 字符串

    Returns:
        用户ID（int）；失败返回 None
    """
    payload = decode_token(token)
    if not payload:
        return None
    # 只接受 access 类型的 token
    if payload.get("type") != "access":
        return None
    try:
        return int(payload.get("sub"))
    except (TypeError, ValueError):
        return None
