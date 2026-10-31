"""
对话相关 Pydantic 模型（请求/响应校验）
"""
from datetime import datetime
from typing import Optional, List, Any

from pydantic import BaseModel, Field


# ============================================================
# 请求模型
# ============================================================
class ChatSendRequest(BaseModel):
    """发送消息请求"""
    message: str = Field(..., min_length=1, description="用户发送的消息内容")
    conversation_id: Optional[int] = Field(None, description="对话ID（不传则新建对话）")


class ConversationCreateRequest(BaseModel):
    """新建对话请求"""
    title: Optional[str] = Field(None, max_length=200, description="对话标题（不传则默认'新对话'）")


class ConversationUpdateRequest(BaseModel):
    """更新对话标题请求"""
    title: str = Field(..., min_length=1, max_length=200, description="新的对话标题")


# ============================================================
# 响应模型
# ============================================================
class MessageResponse(BaseModel):
    """单条消息响应"""
    id: int
    conversation_id: int
    role: str = Field(..., description="角色：user/assistant")
    content: str
    tool_calls: Optional[Any] = Field(None, description="Agent工具调用记录（JSON）")
    created_at: datetime

    model_config = {"from_attributes": True}


class ConversationResponse(BaseModel):
    """对话列表项响应"""
    id: int
    title: str
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ConversationDetailResponse(BaseModel):
    """对话详情响应（含所有消息）"""
    id: int
    title: str
    created_at: datetime
    updated_at: datetime
    messages: List[MessageResponse]

    model_config = {"from_attributes": True}


# ============================================================
# SSE 流式事件类型（仅用于类型提示）
# ============================================================
class SSEEvent(BaseModel):
    """SSE 流式事件"""
    type: str = Field(..., description="事件类型：start/plan/tool/content/end/error")
    data: Any = Field(None, description="事件数据")
