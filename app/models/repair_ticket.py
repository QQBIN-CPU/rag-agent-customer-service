"""
售后工单表模型

存储用户通过 Agent 创建的售后维修工单。
和 users / conversations / messages 一样存放在 MySQL 主库中。
"""
from sqlalchemy import Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, TimestampMixin


class RepairTicket(Base, TimestampMixin):
    """售后工单表：用户报修后创建的维修工单"""

    __tablename__ = "repair_tickets"

    id: Mapped[int] = mapped_column(
        Integer, primary_key=True, autoincrement=True, comment="自增主键"
    )
    ticket_id: Mapped[str] = mapped_column(
        String(20), nullable=False, unique=True, index=True,
        comment="工单号，格式 RT+年月日+3位序号，如 RT20260828001",
    )
    user_id: Mapped[str] = mapped_column(
        String(50), nullable=False, index=True,
        comment="用户ID（和 get_user_id 工具返回的ID对应）",
    )
    device_model: Mapped[str] = mapped_column(
        String(100), nullable=False, comment="设备品牌型号，如 科沃斯 T20 PRO"
    )
    fault_category: Mapped[str] = mapped_column(
        String(50), nullable=False, comment="故障类别"
    )
    fault_description: Mapped[str] = mapped_column(
        Text, nullable=False, comment="故障现象详细描述"
    )
    contact_phone: Mapped[str] = mapped_column(
        String(20), nullable=False, comment="联系电话"
    )
    status: Mapped[str] = mapped_column(
        String(20), nullable=False, default="已受理", comment="工单状态"
    )
    estimated_hours: Mapped[int] = mapped_column(
        Integer, nullable=False, default=24, comment="预计处理时间（小时）"
    )

    def __repr__(self) -> str:
        return f"<RepairTicket({self.ticket_id}, user={self.user_id}, status={self.status})>"
