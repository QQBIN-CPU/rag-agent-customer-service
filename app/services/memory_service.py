"""
长期记忆服务（Memory Service）
==============================
负责用户记忆的存储、检索和提取。

三层架构：
1. SQLite（app.db）：结构化存储记忆内容、类型、重要性
2. Chroma（memories collection）：向量存储，用于相关性检索
3. LLM 提取：对话结束后自动从对话中提取值得记住的信息

为什么用同步数据库引擎？
  Agent 的中间件钩子（before_agent/after_agent）是同步函数，
  而项目主数据库用的是异步引擎（AsyncSession）。
  为了在同步钩子中直接调用，这里单独创建一个同步引擎访问同一个 app.db。
  SQLite 支持同步和异步连接同时访问。

记忆类型：
  - profile：用户画像（城市、型号、户型等），每轮全量注入
  - fact：事实记忆（反馈过的问题、偏好等），向量检索 top-3 注入
  - chat_summary：对话摘要，向量检索注入
"""
import json
import re
from typing import List, Optional

from sqlalchemy import create_engine, select, String
from sqlalchemy.orm import Session as SyncSession

from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage

from app.model.factory import chat_model, embed_model
from app.db.base import Base
from app.db.models.memory import AgentMemory
from app.utils.path_tool import get_abs_path
from app.utils.prompt_loader import load_memory_extract_prompts
from app.utils.logger_handler import logger


# ============================================================
# 同步数据库引擎（单独于项目的异步引擎，专门给记忆服务用）
# ============================================================
# 把异步连接串 sqlite+aiosqlite:///./app.db 转成同步 sqlite:///./app.db
_sync_db_url = "sqlite:///" + get_abs_path("app.db")
_sync_engine = create_engine(_sync_db_url, echo=False)

# 确保记忆表存在（首次运行时自动建表）
Base.metadata.create_all(_sync_engine, tables=[AgentMemory.__table__])


# ============================================================
# Chroma 记忆向量库（和 RAG 知识库分开，用独立 collection）
# ============================================================
_memory_vector_store = Chroma(
    collection_name="memories",
    embedding_function=embed_model,
    persist_directory=get_abs_path("chroma_db"),
)


class MemoryService:
    """
    长期记忆服务。

    用法：
        service = MemoryService()
        service.save_memory("1010", "profile", "用户住在深圳", importance=5)
        context = service.build_memory_context("1010", "深圳天气怎么样")
    """

    # 画像类记忆最多注入条数（防止 prompt 过长）
    MAX_PROFILE_ITEMS = 15
    # 事实类记忆向量检索条数
    TOP_K_FACTS = 3
    # 相似度去重阈值：新记忆与已有记忆的 L2 距离小于此值时认为语义重复，不保存
    # 实测参考：完全相同=0.0，语义重复≈0.18~0.28，不同信息≈0.30+，无关信息>0.8
    SIMILARITY_THRESHOLD = 0.30

    # ----------------------------------------------------------
    # 存储
    # ----------------------------------------------------------
    def save_memory(
        self,
        user_id: str,
        memory_type: str,
        content: str,
        importance: int = 3,
    ) -> int:
        """
        保存一条记忆到 SQLite + Chroma。

        Args:
            user_id: 用户ID
            memory_type: profile / fact / chat_summary
            content: 记忆内容
            importance: 重要性 1-5

        Returns:
            记忆记录的数据库ID
        """
        content = content.strip()
        if not content:
            return 0

        # 去重：同一用户、同一类型、内容完全相同的记忆不重复存
        with SyncSession(_sync_engine) as session:
            existing = session.execute(
                select(AgentMemory).where(
                    AgentMemory.user_id == user_id,
                    AgentMemory.memory_type == memory_type,
                    AgentMemory.content == content,
                )
            ).scalar_one_or_none()

            if existing:
                logger.debug(f"[Memory] 记忆已存在，跳过: {content[:50]}")
                return existing.id

            # 去重2：向量语义去重
            # 文字不同但意思相同的记忆（如"养了金毛"和"家中有金毛犬"），
            # 精确去重拦不住，用向量相似度判断
            dup_id = self._find_similar_memory(user_id, memory_type, content)
            if dup_id is not None:
                logger.info(f"[Memory] 语义重复，跳过: 「{content[:40]}」≈ 已有记忆ID={dup_id}")
                return dup_id

            # 写入 SQLite
            memory = AgentMemory(
                user_id=user_id,
                memory_type=memory_type,
                content=content,
                importance=importance,
            )
            session.add(memory)
            session.commit()
            session.refresh(memory)
            db_id = memory.id

        # 写入 Chroma 向量库
        chroma_id = f"mem_{db_id}"
        doc = Document(
            page_content=content,
            metadata={
                "user_id": user_id,
                "memory_type": memory_type,
                "importance": importance,
                "db_id": db_id,
            },
        )
        _memory_vector_store.add_documents([doc], ids=[chroma_id])

        # 把 chroma_id 回写到 SQLite
        with SyncSession(_sync_engine) as session:
            obj = session.get(AgentMemory, db_id)
            if obj:
                obj.chroma_id = chroma_id
                session.commit()

        logger.info(f"[Memory] 已保存记忆 user={user_id} type={memory_type}: {content[:60]}")
        return db_id

    def _find_similar_memory(self, user_id: str, memory_type: str, content: str) -> Optional[int]:
        """
        在已有记忆中查找语义高度相似的记录。

        用新记忆文本作为查询，在向量库中搜索同一用户、同一类型的记忆，
        如果最近一条的 L2 距离小于阈值，认为是重复记忆。

        Returns:
            重复记忆的数据库ID；没有相似记忆返回 None
        """
        try:
            results = _memory_vector_store.similarity_search_with_score(
                content,
                k=1,  # 只看最相似的1条
                filter={
                    "$and": [
                        {"user_id": user_id},
                        {"memory_type": memory_type},
                    ]
                },
            )
            if results:
                doc, score = results[0]
                if score < self.SIMILARITY_THRESHOLD:
                    # metadata 里存了 db_id，直接返回
                    dup_db_id = doc.metadata.get("db_id")
                    if dup_db_id is not None:
                        return int(dup_db_id)
        except Exception as e:
            # 向量去重失败不影响正常保存，只记日志
            logger.warning(f"[Memory] 相似度去重检查失败，跳过检查: {e}")
        return None

    # ----------------------------------------------------------
    # 检索
    # ----------------------------------------------------------
    def get_profile(self, user_id: str) -> List[str]:
        """
        获取用户画像（profile 类型的所有记忆）。
        画像数据量小，直接全量查，不做向量检索。

        Returns:
            画像内容列表，按重要性降序
        """
        with SyncSession(_sync_engine) as session:
            rows = session.execute(
                select(AgentMemory.content)
                .where(
                    AgentMemory.user_id == user_id,
                    AgentMemory.memory_type == "profile",
                )
                .order_by(AgentMemory.importance.desc())
                .limit(self.MAX_PROFILE_ITEMS)
            ).scalars().all()
            return list(rows)

    def search_facts(self, user_id: str, query: str, top_k: int = None) -> List[str]:
        """
        用向量检索查找和用户问题最相关的事实记忆。

        Args:
            user_id: 用户ID
            query: 用户当前问题（用于向量相似度匹配）
            top_k: 返回条数，默认 TOP_K_FACTS

        Returns:
            相关记忆内容列表
        """
        top_k = top_k or self.TOP_K_FACTS
        try:
            # Chroma 支持 metadata 过滤，只搜当前用户的记忆
            results = _memory_vector_store.similarity_search(
                query,
                k=top_k,
                filter={"user_id": user_id},
            )
            return [doc.page_content for doc in results]
        except Exception as e:
            logger.warning(f"[Memory] 向量检索失败: {e}")
            return []

    def build_memory_context(self, user_id: str, query: str) -> str:
        """
        组装要注入到 SystemMessage 的记忆文本。
        包含：用户画像（全量）+ 相关事实（向量检索 top-3）。

        Args:
            user_id: 用户ID
            query: 用户当前问题

        Returns:
            格式化后的记忆文本，如果没有记忆返回空字符串
        """
        parts = []

        # 1. 用户画像
        profiles = self.get_profile(user_id)
        if profiles:
            parts.append("【用户画像】")
            for p in profiles:
                parts.append(f"  - {p}")

        # 2. 相关事实记忆
        facts = self.search_facts(user_id, query)
        if facts:
            parts.append("【相关历史记忆】")
            for f in facts:
                parts.append(f"  - {f}")

        if not parts:
            return ""

        parts.insert(0, "以下是该用户的历史信息，请结合这些信息回答问题：")
        return "\n".join(parts)

    # ----------------------------------------------------------
    # 自动提取（对话结束后调用）
    # ----------------------------------------------------------
    def extract_and_save(self, user_id: str, messages: list) -> int:
        """
        用 LLM 从本轮对话中提取值得记住的信息并保存。

        Args:
            user_id: 用户ID
            messages: 本轮对话的消息列表（LangChain Message 对象）

        Returns:
            保存的记忆条数
        """
        # 把消息列表转成纯文本对话记录
        conversation_text = self._format_messages(messages)
        if len(conversation_text) < 20:
            return 0  # 对话太短，不提取

        # 加载提示词
        prompt_template = load_memory_extract_prompts()
        prompt = prompt_template.replace("{conversation}", conversation_text[:3000])

        # 调用 LLM 提取
        try:
            response = chat_model.invoke(prompt)
            raw = response.content.strip()
        except Exception as e:
            logger.warning(f"[Memory] 记忆提取模型调用失败: {e}")
            return 0

        # 解析 JSON
        memories = self._parse_extraction(raw)
        if not memories:
            logger.info("[Memory] 本轮对话没有提取到值得记住的信息")
            return 0

        # 保存
        saved_count = 0
        for mem in memories:
            try:
                self.save_memory(
                    user_id=user_id,
                    memory_type=mem.get("memory_type", "fact"),
                    content=mem.get("content", ""),
                    importance=int(mem.get("importance", 3)),
                )
                saved_count += 1
            except Exception as e:
                logger.warning(f"[Memory] 保存记忆失败: {e}")

        if saved_count > 0:
            logger.info(f"[Memory] 从本轮对话提取并保存了 {saved_count} 条记忆")
        return saved_count

    # ----------------------------------------------------------
    # 辅助方法
    # ----------------------------------------------------------
    def _format_messages(self, messages: list) -> str:
        """把 LangChain 消息列表转成可读的对话文本"""
        lines = []
        for msg in messages:
            msg_type = getattr(msg, "type", "")
            content = getattr(msg, "content", "")
            if not content or not isinstance(content, str):
                continue
            # 跳过系统消息和计划消息，只保留用户和AI的对话
            if msg_type == "system":
                continue
            if msg_type in ("human", "user"):
                lines.append(f"用户：{content}")
            elif msg_type == "ai":
                lines.append(f"客服：{content}")
            elif msg_type == "tool":
                # 工具结果太长，只取前100字
                lines.append(f"[工具结果]：{content[:100]}")
        return "\n".join(lines)

    def _parse_extraction(self, text: str) -> list:
        """
        解析 LLM 返回的记忆提取 JSON。
        三级容错：直接解析 → 代码块提取 → 正则匹配。
        """
        # 容错1：直接解析
        try:
            data = json.loads(text)
            if isinstance(data, list):
                return data
        except json.JSONDecodeError:
            pass

        # 容错2：从 ```json ... ``` 中提取
        match = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", text, re.DOTALL)
        if match:
            try:
                data = json.loads(match.group(1).strip())
                if isinstance(data, list):
                    return data
            except json.JSONDecodeError:
                pass

        # 容错3：正则找第一个 JSON 数组
        match = re.search(r"\[.*\]", text, re.DOTALL)
        if match:
            try:
                data = json.loads(match.group(0))
                if isinstance(data, list):
                    return data
            except json.JSONDecodeError:
                pass

        return []


# 全局单例
memory_service = MemoryService()
