"""
Agent 长期记忆模型

【记忆类型说明】
- profile：用户画像（常用城市、机器人型号、户型、宠物等），每轮自动注入
- fact：事实记忆（用户反馈过的问题、偏好等），按相关性向量检索注入
- chat_summary：对话摘要（历史对话的压缩总结），按相关性向量检索注入

【和 RAG 知识库的区别】
- RAG 存的是公共知识（产品说明书、FAQ），所有用户共享
- agent_memories 存的是用户个人信息，每个用户隔离
"""
from sqlalchemy import Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class AgentMemory(Base, TimestampMixin):
    """Agent 长期记忆表：存储用户画像、事实记忆、对话摘要"""

    __tablename__ = "agent_memories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True, comment="记忆ID")

    # 用户ID（和 get_user_id 工具返回的ID对应）
    user_id: Mapped[str] = mapped_column(String(50), nullable=False, index=True, comment="用户ID")

    # 记忆类型：profile（画像）/ fact（事实）/ chat_summary（对话摘要）
    memory_type: Mapped[str] = mapped_column(String(20), nullable=False, index=True, comment="记忆类型")

    # 记忆内容（自然语言文本，如"用户常用城市：深圳"）
    content: Mapped[str] = mapped_column(Text, nullable=False, comment="记忆内容")

    # 重要性 1-5：profile=5，fact=3，闲聊=1，越高越优先保留
    importance: Mapped[int] = mapped_column(Integer, default=3, nullable=False, comment="重要性1-5")

    # 向量库中的ID（Chroma 的 document ID），用于关联向量和数据库记录
    chroma_id: Mapped[str] = mapped_column(String(100), nullable=True, comment="Chroma向量ID")
