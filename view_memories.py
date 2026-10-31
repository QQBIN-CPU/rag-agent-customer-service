"""
查看持久化数据（长期记忆 + 对话历史）
====================================
运行方式：
    .venv\\Scripts\\python.exe view_memories.py

可以查看：
1. SQLite 中的长期记忆（画像/事实）
2. Chroma 向量库中的记忆数量
3. SQLite 中的对话历史
"""
from app.services.memory_service import _sync_engine, _memory_vector_store
from app.services.chat_history_service import chat_history_service
from app.db.models.memory import AgentMemory
from app.db.models.conversation import ConversationMessage
from sqlalchemy.orm import Session
from sqlalchemy import select, func


def view_memories():
    """查看长期记忆"""
    with Session(_sync_engine) as session:
        total = session.execute(select(func.count()).select_from(AgentMemory)).scalar()
        print("=" * 70)
        print(f"长期记忆（agent_memories 表）：共 {total} 条")
        print("=" * 70)

        if total == 0:
            print("（还没有保存任何记忆）\n")
            return

        rows = session.execute(
            select(AgentMemory.user_id, func.count())
            .group_by(AgentMemory.user_id)
        ).all()
        print("按用户统计：")
        for uid, cnt in rows:
            print(f"  {uid}: {cnt} 条")

        print("\n所有记忆明细：")
        print("-" * 70)
        mems = session.execute(
            select(AgentMemory).order_by(AgentMemory.user_id, AgentMemory.id)
        ).scalars().all()
        for m in mems:
            chroma = m.chroma_id if m.chroma_id else "(无)"
            print(f"ID:{m.id} | 用户:{m.user_id} | 类型:{m.memory_type} | 重要性:{m.importance}")
            print(f"  内容: {m.content}")
            print(f"  向量ID: {chroma} | 创建: {m.created_at}")
            print("-" * 70)


def view_chroma():
    """查看 Chroma 向量库中的记忆数量"""
    try:
        collection = _memory_vector_store._collection
        count = collection.count()
        print(f"\nChroma 向量库（memories collection）：{count} 条向量\n")
    except Exception as e:
        print(f"\nChroma 向量库查询失败: {e}\n")


def view_chat_history():
    """查看对话历史"""
    with Session(_sync_engine) as session:
        total = session.execute(
            select(func.count()).select_from(ConversationMessage)
        ).scalar()
        print("=" * 70)
        print(f"对话历史（conversation_messages 表）：共 {total} 条")
        print("=" * 70)

        if total == 0:
            print("（还没有对话历史）\n")
            return

        rows = session.execute(
            select(ConversationMessage.user_id, func.count())
            .group_by(ConversationMessage.user_id)
        ).all()
        print("按用户统计：")
        for uid, cnt in rows:
            print(f"  {uid}: {cnt} 条")

        # 显示每个用户最近10条消息
        for uid, _ in rows:
            print(f"\n用户 {uid} 的最近对话（最多显示10条）：")
            print("-" * 70)
            msgs = session.execute(
                select(ConversationMessage)
                .where(ConversationMessage.user_id == uid)
                .order_by(ConversationMessage.id.desc())
                .limit(10)
            ).scalars().all()
            msgs.reverse()
            for msg in msgs:
                role = "👤 用户" if msg.role == "user" else "🤖 AI"
                print(f"{role}（{msg.created_at}）：")
                print(f"  {msg.content[:100]}{'...' if len(msg.content) > 100 else ''}")
            print("-" * 70)


if __name__ == "__main__":
    view_memories()
    view_chroma()
    view_chat_history()
