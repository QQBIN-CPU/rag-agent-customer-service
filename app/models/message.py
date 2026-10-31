"""
消息表模型

存储对话中的每一条消息（用户提问 / AI回复 / 系统消息）。
"""
from sqlalchemy import Integer, String, Text, JSON, ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, BaseModel


class Message(Base, BaseModel):
    """消息表：对话中的单条消息"""

    __tablename__ = "messages"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True, comment="消息ID"
    )
    conversation_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False, index=True, comment="所属对话ID",
    )
    role: Mapped[str] = mapped_column(
        String(20), nullable=False, index=True,
        comment="角色：user=用户, assistant=AI, system=系统",
    )
    content: Mapped[str] = mapped_column(
        Text, nullable=False, comment="消息内容"
    )
    tool_calls: Mapped[list | None] = mapped_column(
        JSON, nullable=True, comment="Agent工具调用记录（JSON）"
    )
    token_usage: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, comment="本条消息消耗token数"
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="done", comment="消息状态"
    )
    error_message: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="错误信息"
    )

    # ========== 关系映射 ==========
    conversation = relationship("Conversation", back_populates="messages")

    def __repr__(self) -> str:
        preview = self.content[:30] if self.content else ""
        return f"<Message(id={self.id}, role={self.role}, conv_id={self.conversation_id})>"
