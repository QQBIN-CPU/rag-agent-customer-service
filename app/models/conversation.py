"""
对话表模型

存储一次完整的对话会话（一个用户和AI的多轮交流）。
一条对话包含多条消息（Message）。
"""
from sqlalchemy import Integer, String, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, BaseModel


class Conversation(Base, BaseModel):
    """对话表：一次完整的对话会话"""

    __tablename__ = "conversations"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True, comment="对话ID"
    )
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False, index=True, comment="所属用户ID",
    )
    title: Mapped[str] = mapped_column(
        String(200), nullable=False, default="新对话",
        comment="对话标题（自动取首条消息前20字）",
    )
    # 滚动摘要：覆盖 summary_message_id 之前的所有消息，由 LLM 压缩生成
    summary: Mapped[str] = mapped_column(
        String(2000), nullable=False, default="", comment="历史对话摘要（滚动更新）"
    )
    # 摘要覆盖到的最后一条消息ID；比它新的消息作为"滑动窗口"原文加载
    summary_message_id: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, comment="摘要覆盖到的消息ID"
    )

    # ========== 关系映射 ==========
    # 所属用户
    user = relationship("User", back_populates="conversations")
    # 对话包含的所有消息（按创建时间升序）
    messages = relationship(
        "Message",
        back_populates="conversation",
        cascade="all, delete-orphan",
        order_by="Message.created_at",
    )

    def __repr__(self) -> str:
        return f"<Conversation(id={self.id}, title={self.title[:20]}, user_id={self.user_id})>"
