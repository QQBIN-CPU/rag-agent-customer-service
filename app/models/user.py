"""
用户表模型

存储系统用户信息，用于登录注册和对话历史归属。
"""
from sqlalchemy import Boolean, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, BaseModel


class User(Base, BaseModel):
    """用户表"""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True, comment="用户ID"
    )
    username: Mapped[str] = mapped_column(
        String(50), unique=True, nullable=False, index=True, comment="用户名"
    )
    email: Mapped[str | None] = mapped_column(
        String(100), unique=True, nullable=True, index=True, comment="邮箱"
    )
    hashed_password: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="密码哈希（bcrypt）"
    )
    nickname: Mapped[str | None] = mapped_column(
        String(50), nullable=True, comment="昵称"
    )
    avatar_url: Mapped[str | None] = mapped_column(
        String(500), nullable=True, comment="头像URL"
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, comment="是否启用"
    )

    # ========== 关系映射 ==========
    # 用户的对话列表（级联删除：删用户时删除其所有对话）
    conversations = relationship(
        "Conversation",back_populates="user",

        cascade="all, delete-orphan",
        order_by="Conversation.updated_at.desc()",
    )

    def __repr__(self) -> str:
        return f"<User(id={self.id}, username={self.username})>"
