"""
数据模型包

导出所有 ORM 模型，确保 init_db() 时通过 `import app.models`
能让所有模型注册到 Base.metadata 中，从而自动建表。

表清单：
  1. users           - 用户表
  2. conversations   - 对话表
  3. messages        - 消息表
  4. repair_tickets  - 售后工单表
"""
from app.models.user import User
from app.models.conversation import Conversation
from app.models.message import Message
from app.models.repair_ticket import RepairTicket

__all__ = [
    "User",
    "Conversation",
    "Message",
    "RepairTicket",
]
