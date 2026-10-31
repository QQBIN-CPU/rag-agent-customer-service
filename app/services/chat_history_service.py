"""
对话历史服务
============
负责从 MySQL 加载对话历史，并通过"滑动窗口 + 滚动摘要"控制注入 LLM 的 token 量。

核心策略：
- 滑动窗口：最近 WINDOW_SIZE 条消息保留原文，让模型知道"刚才聊了什么"
- 滚动摘要：更早的消息用 LLM 压缩成一段摘要，存在 conversations.summary 字段
- 每轮对话结束后，如果窗口外有新消息，就把它们合并进摘要（旧摘要 + 新消息 → 新摘要）

和长期记忆的分工：
- 对话历史（本服务）：当前会话内的上下文，解决多轮指代问题（"它多少钱"里的"它"）
- 长期记忆（memory_service）：跨会话的用户画像和关键事实，解决"这个人是谁"

存储方式：
- MySQL messages 表：全量消息（append-only，给前端展示 + 摘要生成用）
- MySQL conversations 表：summary（摘要文本）+ summary_message_id（摘要覆盖到哪条消息）
"""
from typing import List, Optional

from sqlalchemy import create_engine, select, update
from sqlalchemy.orm import Session as SyncSession

from langchain_core.messages import HumanMessage, AIMessage, BaseMessage, SystemMessage

from app.core.config import settings
from app.models.conversation import Conversation
from app.models.message import Message
from app.model.factory import chat_model
from app.utils.logger_handler import logger


# ============================================================
# 同步数据库引擎（给同步工具链用，独立于主应用的异步引擎）
# ============================================================
_sync_db_url = settings.database_url.replace("+aiomysql", "+pymysql")
_sync_engine = create_engine(
    _sync_db_url,
    echo=False,
    pool_pre_ping=True,
    pool_recycle=3600,
    pool_size=5,
    max_overflow=10,
)


class ChatHistoryService:
    """
    对话历史服务（滑动窗口 + 滚动摘要）。

    用法：
        # Agent 加载历史（摘要 + 窗口原文）
        messages = chat_history_service.get_messages_with_summary(conversation_id=1)

        # 每轮对话结束后更新摘要
        chat_history_service.update_summary(conversation_id=1)
    """

    # 滑动窗口大小：保留最近 N 条消息原文（约 3 轮对话）
    WINDOW_SIZE = 6
    # 摘要最大长度（字符），防止摘要无限膨胀
    MAX_SUMMARY_LENGTH = 500

    # ----------------------------------------------------------
    # 加载历史（Agent 调用）
    # ----------------------------------------------------------
    def get_messages_with_summary(
        self,
        conversation_id: int,
        window_size: Optional[int] = None,
    ) -> List[BaseMessage]:
        """
        加载对话历史，返回 [摘要SystemMessage（可选）] + [最近N条窗口消息]。

        Args:
            conversation_id: 对话ID
            window_size: 窗口大小，默认 WINDOW_SIZE

        Returns:
            LangChain 消息列表，可以直接 extend 到 Agent 的 messages 里
        """
        window_size = window_size or self.WINDOW_SIZE

        with SyncSession(_sync_engine) as session:
            # 1. 读取对话的摘要和摘要覆盖位置
            conv = session.get(Conversation, conversation_id)
            if conv is None:
                return []

            summary = (conv.summary or "").strip()
            summary_msg_id = conv.summary_message_id or 0

            # 2. 加载窗口消息：id > summary_message_id 的最近 N 条
            rows = session.execute(
                select(Message)
                .where(
                    Message.conversation_id == conversation_id,
                    Message.id > summary_msg_id,
                )
                .order_by(Message.id.desc())
                .limit(window_size)
            ).scalars().all()

            # 倒序取出来后反转成正序（旧→新）
            rows.reverse()

            messages: List[BaseMessage] = []

            # 3. 如果有摘要，作为 SystemMessage 注入
            if summary:
                messages.append(SystemMessage(
                    content=f"以下是之前对话的摘要：\n{summary}"
                ))

            # 4. 窗口内消息转成 LangChain 消息对象
            for row in rows:
                if row.role == "user":
                    messages.append(HumanMessage(content=row.content))
                elif row.role == "assistant":
                    messages.append(AIMessage(content=row.content))

            logger.debug(
                f"[ChatHistory] 对话 {conversation_id}: "
                f"摘要={'有' if summary else '无'}, 窗口消息 {len(rows)} 条"
            )
            return messages

    def get_recent_messages(
        self,
        conversation_id: int,
        limit: Optional[int] = None,
    ) -> List[BaseMessage]:
        """
        加载最近 N 条消息（兼容旧接口，不带摘要）。

        新代码请使用 get_messages_with_summary。
        """
        limit = limit or self.WINDOW_SIZE

        with SyncSession(_sync_engine) as session:
            rows = session.execute(
                select(Message)
                .where(Message.conversation_id == conversation_id)
                .order_by(Message.id.desc())
                .limit(limit)
            ).scalars().all()

            rows.reverse()

            messages = []
            for row in rows:
                if row.role == "user":
                    messages.append(HumanMessage(content=row.content))
                elif row.role == "assistant":
                    messages.append(AIMessage(content=row.content))

            return messages

    # ----------------------------------------------------------
    # 滚动摘要（每轮对话结束后调用）
    # ----------------------------------------------------------
    def update_summary(self, conversation_id: int) -> bool:
        """
        检查是否需要更新摘要，如果窗口外有未摘要的消息则生成新摘要。

        逻辑：
        1. 读取当前 summary 和 summary_message_id
        2. 查询 id > summary_message_id 的所有消息
        3. 如果消息数 <= WINDOW_SIZE，说明都在窗口内，不需要摘要
        4. 否则，把超出窗口的旧消息（前 N-WINDOW_SIZE 条）+ 旧摘要发给 LLM
        5. LLM 返回新摘要，更新 conversations 表

        Args:
            conversation_id: 对话ID

        Returns:
            True 表示更新了摘要，False 表示不需要更新
        """
        with SyncSession(_sync_engine) as session:
            conv = session.get(Conversation, conversation_id)
            if conv is None:
                return False

            old_summary = (conv.summary or "").strip()
            summary_msg_id = conv.summary_message_id or 0

            # 查询摘要之后的所有消息（正序）
            rows = session.execute(
                select(Message)
                .where(
                    Message.conversation_id == conversation_id,
                    Message.id > summary_msg_id,
                )
                .order_by(Message.id.asc())
            ).scalars().all()

            # 消息数不超过窗口，不需要摘要
            if len(rows) <= self.WINDOW_SIZE:
                return False

            # 超出窗口的消息需要被摘要（保留最后 WINDOW_SIZE 条在窗口内）
            to_summarize = rows[:-self.WINDOW_SIZE]
            # 最后一条被摘要消息的 ID，作为新的 summary_message_id
            new_summary_msg_id = to_summarize[-1].id

            # 把待摘要消息拼成对话文本
            conversation_text = self._format_messages_for_summary(to_summarize)

            # 调用 LLM 生成滚动摘要
            new_summary = self._generate_summary(old_summary, conversation_text)
            if not new_summary:
                logger.warning("[ChatHistory] 摘要生成失败，跳过本次更新")
                return False

            # 更新数据库
            conv.summary = new_summary[:self.MAX_SUMMARY_LENGTH]
            conv.summary_message_id = new_summary_msg_id
            session.commit()

            logger.info(
                f"[ChatHistory] 对话 {conversation_id} 摘要已更新: "
                f"覆盖到消息 id={new_summary_msg_id}, 摘要长度={len(conv.summary)}"
            )
            return True

    def _generate_summary(self, old_summary: str, new_conversation: str) -> str:
        """
        调用 LLM 生成滚动摘要。

        如果有旧摘要，让模型"扩展"摘要（合并旧摘要 + 新对话）；
        如果没有，让模型"创建"摘要。

        Args:
            old_summary: 已有的摘要文本（可能为空）
            new_conversation: 新增的、需要被摘要的对话文本

        Returns:
            新摘要文本，失败返回空字符串
        """
        if old_summary:
            prompt = (
                f"以下是之前对话的摘要：\n{old_summary}\n\n"
                f"以下是新增的对话内容：\n{new_conversation}\n\n"
                "请更新摘要，将新对话内容合并进去。要求：\n"
                "1. 保留关键信息：工单号、设备型号、用户电话、故障现象、已执行的操作、用户决策\n"
                "2. 删除寒暄、重复内容和无关细节\n"
                "3. 用简洁的中文，不超过300字\n"
                "4. 直接输出摘要内容，不要加标题或解释"
            )
        else:
            prompt = (
                f"以下是一段客服对话：\n{new_conversation}\n\n"
                "请生成对话摘要。要求：\n"
                "1. 保留关键信息：工单号、设备型号、用户电话、故障现象、已执行的操作、用户决策\n"
                "2. 删除寒暄、重复内容和无关细节\n"
                "3. 用简洁的中文，不超过300字\n"
                "4. 直接输出摘要内容，不要加标题或解释"
            )

        try:
            response = chat_model.invoke(prompt)
            summary = response.content.strip()
            return summary
        except Exception as e:
            logger.warning(f"[ChatHistory] 摘要模型调用失败: {e}")
            return ""

    def _format_messages_for_summary(self, rows: List[Message]) -> str:
        """
        把 Message 数据库记录列表拼成可读的对话文本，供摘要使用。

        注意：只取纯文本内容，不包含规划脚手架（因为存库的已经是纯回答）。
        """
        lines = []
        for row in rows:
            if row.role == "user":
                lines.append(f"用户：{row.content}")
            elif row.role == "assistant":
                lines.append(f"客服：{row.content}")
        return "\n".join(lines)


# 全局单例
chat_history_service = ChatHistoryService()
