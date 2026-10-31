"""
对话路由：SSE 流式对话 + 对话管理

接口列表：
  POST   /chat/send                    发送消息（SSE流式返回）
  GET    /chat/conversations           获取对话列表
  POST   /chat/conversations           新建对话
  GET    /chat/conversations/{id}      对话详情（含消息）
  PUT    /chat/conversations/{id}      更新对话标题
  DELETE /chat/conversations/{id}      删除对话
"""
import json
from typing import AsyncGenerator

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import iterate_in_threadpool, run_in_threadpool

from app.core.response import make_response
from app.db.session import get_db
from app.api.deps import get_current_user
from app.models.user import User
from app.models.conversation import Conversation
from app.models.message import Message
from app.schemas.chat import (
    ChatSendRequest,
    ConversationCreateRequest,
    ConversationUpdateRequest,
    ConversationResponse,
    ConversationDetailResponse,
    MessageResponse,
)
from app.services.chat_service import chat_service
from app.services.chat_history_service import chat_history_service
from app.utils.logger_handler import logger

router = APIRouter(prefix="/chat", tags=["对话"])


# ============================================================
# 内部辅助函数
# ============================================================
async def _get_conversation(
    db: AsyncSession,
    conversation_id: int,
    user_id: int,
) -> Conversation:
    """
    按 ID 获取对话，校验归属权。
    不存在或不属于当前用户则返回 404。
    """
    result = await db.execute(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == user_id,
        )
    )
    conv = result.scalar_one_or_none()
    if not conv:
        raise HTTPException(status_code=404, detail="对话不存在或无权访问")
    return conv


def _sse_event(event_type: str, data) -> str:
    """
    构造 SSE 事件格式。

    SSE 格式：data: {json}\n\n
    每条消息必须以两个换行结尾。
    """
    payload = {"type": event_type, "data": data}
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


# ============================================================
# 对话管理
# ============================================================
@router.get("/conversations", summary="获取我的对话列表")
async def list_conversations(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """获取当前用户的所有对话，按更新时间倒序"""
    result = await db.execute(
        select(Conversation)
        .where(Conversation.user_id == current_user.id)
        .order_by(Conversation.updated_at.desc())
    )
    conversations = result.scalars().all()
    items = [ConversationResponse.model_validate(c).model_dump() for c in conversations]
    return make_response(data=items)


@router.post("/conversations", summary="新建对话")
async def create_conversation(
    req: ConversationCreateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """创建一个新的空对话"""
    conv = Conversation(
        user_id=current_user.id,
        title=req.title or "新对话",
    )
    db.add(conv)
    await db.commit()
    await db.refresh(conv)
    return make_response(data=ConversationResponse.model_validate(conv).model_dump())


@router.get("/conversations/{conversation_id}", summary="获取对话详情")
async def get_conversation(
    conversation_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """获取对话详情，包含所有历史消息"""
    conv = await _get_conversation(db, conversation_id, current_user.id)
    # 手动加载消息（按创建时间升序），避免关系懒加载触发 MissingGreenlet
    result = await db.execute(
        select(Message)
        .where(Message.conversation_id == conv.id)
        .order_by(Message.created_at)
    )
    messages = result.scalars().all()
    # 手动构造响应，不通过 model_validate(conv) 触发关系懒加载
    return make_response(data={
        "id": conv.id,
        "title": conv.title,
        "created_at": conv.created_at.isoformat() if conv.created_at else None,
        "updated_at": conv.updated_at.isoformat() if conv.updated_at else None,
        "messages": [MessageResponse.model_validate(m).model_dump() for m in messages],
    })


@router.put("/conversations/{conversation_id}", summary="更新对话标题")
async def update_conversation(
    conversation_id: int,
    req: ConversationUpdateRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """更新对话标题"""
    conv = await _get_conversation(db, conversation_id, current_user.id)
    conv.title = req.title
    await db.commit()
    await db.refresh(conv)
    return make_response(data=ConversationResponse.model_validate(conv).model_dump())


@router.delete("/conversations/{conversation_id}", summary="删除对话")
async def delete_conversation(
    conversation_id: int,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """删除对话及其所有消息（级联删除）"""
    conv = await _get_conversation(db, conversation_id, current_user.id)
    await db.delete(conv)
    await db.commit()
    return make_response(message="删除成功")


# ============================================================
# 消息发送（核心：SSE 流式）
# ============================================================
@router.post("/send", summary="发送消息（SSE流式返回）")
async def send_message(
    chat_in: ChatSendRequest,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """
    发送消息，AI 流式回复。

    - 传了 conversation_id：追加到已有对话
    - 没传：自动创建新对话（标题取首条消息前20字）
    - 返回 SSE 流，事件类型：start / content / end / error

    SSE 事件格式：
      data: {"type": "start", "data": {"conversation_id": 1}}
      data: {"type": "content", "data": "你"}
      data: {"type": "content", "data": "好"}
      data: {"type": "end"}
    """

    async def event_generator() -> AsyncGenerator[str, None]:
        # 用于收集前端展示用的流式内容（规划脚手架+AI回答）
        parts = []
        # Agent 通过 __DB_SAVE__ 标记传递的纯AI最终回答（用于持久化）
        db_answer = ""
        conv = None
        try:
            # 1. 获取或新建对话
            if chat_in.conversation_id:
                conv = await _get_conversation(db, chat_in.conversation_id, current_user.id)
            else:
                # 新建对话，标题取消息前20字
                title = chat_in.message[:20] or "新对话"
                conv = Conversation(user_id=current_user.id, title=title)
                db.add(conv)
                await db.commit()
                await db.refresh(conv)

            # 2. 推送 start 事件
            yield _sse_event("start", {"conversation_id": conv.id})

            # 3. 调用 Agent 流式生成
            # Agent 的 execute_stream 是同步生成器，用 iterate_in_threadpool 包装
            # 避免阻塞事件循环（内部会调用大模型API，有网络IO）
            # 传入 user_id（长期记忆关联）和 conversation_id（从 MySQL 加载对话历史）
            # 注意：用户消息在 Agent 执行完成后才保存，这样 Agent 加载历史时
            # 不会重复包含当前提问
            async for chunk in iterate_in_threadpool(
                chat_service.chat_stream(
                    chat_in.message,
                    user_id=current_user.id,
                    conversation_id=conv.id,
                )
            ):
                if not chunk:
                    continue
                # 检测 __DB_SAVE__ 标记：这是 Agent 传来的纯最终回答，
                # 只用于存库，不发给前端展示
                if chunk.startswith("__DB_SAVE__"):
                    db_answer = chunk[len("__DB_SAVE__"):]
                    continue
                parts.append(chunk)
                yield _sse_event("content", chunk)

        except Exception as e:
            logger.error(f"[对话SSE] 出错: {e}", exc_info=True)
            yield _sse_event("error", str(e))

        # 4. 保存用户消息 + AI 回复到 MySQL（统一由路由层持久化，Agent 不单独写）
        try:
            # 优先用 Agent 传回的纯最终回答；如果没有（异常情况），
            # 退化为保存全部流式内容
            ai_content = db_answer if db_answer.strip() else "".join(parts)
            if conv:
                # 保存用户消息（即使 Agent 出错也保留用户的提问）
                db.add(Message(
                    conversation_id=conv.id,
                    role="user",
                    content=chat_in.message,
                ))
                # 保存AI回复（只存纯回答，不存规划脚手架，避免污染下一轮历史）
                ai_msg = None
                if ai_content.strip():
                    ai_msg = Message(
                        conversation_id=conv.id,
                        role="assistant",
                        content=ai_content,
                    )
                    db.add(ai_msg)
                await db.commit()

                if ai_content.strip() and ai_msg:
                    # 5. 推送 end 事件
                    yield _sse_event("end", {"message_id": ai_msg.id})

                    # 6. 异步更新对话摘要（在 end 事件之后，用户无感知）
                    #    把超出滑动窗口的旧消息压缩成摘要，控制下一轮 token 量
                    try:
                        await run_in_threadpool(
                            chat_history_service.update_summary, conv.id
                        )
                    except Exception as e:
                        logger.warning(f"[对话SSE] 摘要更新失败（不影响对话）: {e}")
                elif not ai_content.strip():
                    yield _sse_event("error", "AI 没有生成回复，请稍后重试")
        except Exception as e:
            logger.error(f"[对话SSE] 保存消息失败: {e}", exc_info=True)
            yield _sse_event("error", f"保存消息失败: {e}")

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",  # 禁用 Nginx 缓冲，确保实时推送
        },
    )
