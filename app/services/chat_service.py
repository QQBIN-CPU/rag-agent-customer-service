"""
对话业务服务层

封装 Agent 的流式输出，提供同步/流式对话能力。
数据库操作（对话CRUD、消息保存）放在路由层处理。
"""
from typing import Iterator, Optional

from app.agent.react_agent import ReactAgent
from app.utils.logger_handler import logger


class ChatService:
    """
    对话服务：单例管理 ReactAgent，提供同步/流式对话能力。

    单例模式：整个应用只创建一个 ChatService 实例，
    避免重复初始化 Agent（加载模型、向量库很耗时）。
    懒加载：Agent 不在导入时初始化，第一次调用时才初始化。
    """

    _instance: Optional["ChatService"] = None
    _agent: Optional[ReactAgent] = None

    def __new__(cls) -> "ChatService":
        if cls._instance is None:
            cls._instance = super().__new__(cls)
        return cls._instance

    @property
    def agent(self) -> ReactAgent:
        """懒加载 Agent（首次访问时才初始化，避免导入即加载）"""
        if self._agent is None:
            logger.info("[ChatService] 初始化 ReactAgent ...")
            self._agent = ReactAgent()
        return self._agent

    def chat(
        self,
        query: str,
        user_id: Optional[int] = None,
        conversation_id: Optional[int] = None,
    ) -> str:
        """
        非流式对话：拼接所有分片后返回完整回复。

        Args:
            query: 用户问题
            user_id: 用户ID
            conversation_id: 对话ID，用于加载历史消息

        Returns:
            AI 的完整回复文本
        """
        chunks = []
        for chunk in self.agent.execute_stream(query, user_id=user_id, conversation_id=conversation_id):
            chunks.append(chunk)
        return "".join(chunks)

    def chat_stream(
        self,
        query: str,
        user_id: Optional[int] = None,
        conversation_id: Optional[int] = None,
    ) -> Iterator[str]:
        """
        流式对话：逐块返回回复，供 SSE / 打字机效果使用。

        Args:
            query: 用户问题
            user_id: 用户ID
            conversation_id: 对话ID，用于加载历史消息

        Yields:
            文本片段（字符串）
        """
        return self.agent.execute_stream(query, user_id=user_id, conversation_id=conversation_id)


# 全局单例，供路由层直接导入使用
chat_service = ChatService()
