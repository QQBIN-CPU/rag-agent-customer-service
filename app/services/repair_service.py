"""
售后工单服务（MySQL 持久化版）
================================
提供售后维修工单的创建与查询，工单数据存储在 MySQL 数据库中。

和 memory_service 一样使用同步引擎（pymysql），
因为本服务由 LangGraph 同步工具链调用，不能用 async session。
方法签名和返回格式与旧版（内存版）完全一致，agent_tools.py 无需改动。
"""
from datetime import datetime

from sqlalchemy import create_engine, select, func
from sqlalchemy.orm import Session as SyncSession

from app.core.config import settings
from app.db.base import Base
from app.models.repair_ticket import RepairTicket
from app.utils.logger_handler import logger


# ============================================================
# 故障类别枚举（Agent 传入的 fault_category 应在此范围内）
# ============================================================
VALID_FAULT_CATEGORIES = [
    "开机故障",       # 无法开机、自动关机、指示灯不亮等
    "清扫异常",       # 不吸尘、漏扫、吸力不足等
    "充电/回充问题",  # 充不进电、找不到充电座、续航短等
    "网络连接问题",   # 连不上WiFi、APP离线、配网失败等
    "噪音异常",       # 异响、噪音过大等
    "漏水/渗水",      # 水箱漏水、拖布渗水异常等
    "传感器故障",     # 避障失灵、跌落传感器报错、雷达异常等
    "其他",           # 以上未涵盖的问题
]

# 不同故障类别的预计处理时间（小时）
ESTIMATED_HOURS = {
    "开机故障": 24,
    "清扫异常": 24,
    "充电/回充问题": 24,
    "网络连接问题": 12,
    "噪音异常": 48,
    "漏水/渗水": 48,
    "传感器故障": 48,
    "其他": 24,
}


# ============================================================
# 同步数据库引擎（给同步工具链用，独立于主应用的异步引擎）
# ============================================================
# 把异步连接串 mysql+aiomysql://... 转成同步 mysql+pymysql://...
_sync_db_url = settings.database_url.replace("+aiomysql", "+pymysql")
_sync_engine = create_engine(
    _sync_db_url,
    echo=False,
    pool_pre_ping=True,   # 取连接前先 ping，防止 MySQL 8小时断开
    pool_recycle=3600,    # 连接回收时间
    pool_size=5,
    max_overflow=10,
)

# 确保工单表存在（首次运行时自动建表，已存在则跳过）
Base.metadata.create_all(_sync_engine, tables=[RepairTicket.__table__])


class RepairService:
    """
    售后工单服务（MySQL 持久化版）。

    支持创建工单（写操作）和查询工单。
    工单号格式：RT + 年月日 + 3位序号，如 RT20260828001
    """

    def _generate_ticket_id(self, session: SyncSession) -> str:
        """
        生成工单号：RT + 日期 + 当天序号（3位）。
        序号从数据库统计当天已有工单数，保证唯一。
        """
        today = datetime.now().strftime("%Y%m%d")
        prefix = f"RT{today}"
        # SELECT COUNT(*) FROM repair_tickets WHERE ticket_id LIKE 'RT20260828%'
        today_count = session.execute(
            select(func.count()).select_from(RepairTicket)
            .where(RepairTicket.ticket_id.like(f"{prefix}%"))
        ).scalar()
        return f"{prefix}{today_count + 1:03d}"

    def create_repair_ticket(
        self,
        user_id: str,
        device_model: str,
        fault_category: str,
        fault_description: str,
        contact_phone: str,
    ) -> str:
        """
        创建售后维修工单（写操作，持久化到 MySQL）。

        Args:
            user_id: 用户ID
            device_model: 设备品牌型号，如"科沃斯 T20 PRO"
            fault_category: 故障类别，须为 VALID_FAULT_CATEGORIES 之一
            fault_description: 故障现象详细描述
            contact_phone: 联系电话

        Returns:
            格式化的工单创建结果字符串。
        """
        logger.info(
            f"[RepairService] 创建工单：user_id={user_id}, "
            f"device={device_model}, category={fault_category}"
        )

        # 参数校验：故障类别
        if fault_category not in VALID_FAULT_CATEGORIES:
            valid = "、".join(VALID_FAULT_CATEGORIES)
            return (
                f"【工单创建失败】故障类别「{fault_category}」不在支持范围内。\n"
                f"支持的故障类别：{valid}"
            )

        # 参数校验：必填字段非空
        missing = []
        if not user_id or not str(user_id).strip():
            missing.append("用户ID")
        if not device_model or not device_model.strip():
            missing.append("设备型号")
        if not fault_description or not fault_description.strip():
            missing.append("故障描述")
        if not contact_phone or not contact_phone.strip():
            missing.append("联系电话")
        if missing:
            return f"【工单创建失败】以下信息缺失：{'、'.join(missing)}，请补充后重新提交。"

        # 写入数据库
        with SyncSession(_sync_engine) as session:
            ticket = RepairTicket(
                ticket_id=self._generate_ticket_id(session),
                user_id=str(user_id).strip(),
                device_model=device_model.strip(),
                fault_category=fault_category,
                fault_description=fault_description.strip(),
                contact_phone=contact_phone.strip(),
                status="已受理",
                estimated_hours=ESTIMATED_HOURS.get(fault_category, 24),
            )
            session.add(ticket)
            session.commit()
            session.refresh(ticket)

            logger.info(f"[RepairService] 工单创建成功：{ticket.ticket_id}")

            # 格式化返回（和旧版格式完全一致）
            created_str = ticket.created_at.strftime("%Y-%m-%d %H:%M:%S") if ticket.created_at else ""
            lines = [
                "【售后工单创建成功】",
                f"工单号：{ticket.ticket_id}",
                f"设备型号：{ticket.device_model}",
                f"故障类别：{ticket.fault_category}",
                f"故障描述：{ticket.fault_description}",
                f"联系电话：{ticket.contact_phone}",
                f"工单状态：{ticket.status}",
                f"创建时间：{created_str}",
                f"预计处理时间：{ticket.estimated_hours}小时内",
                "",
                "温馨提示：请保持电话畅通，售后工程师将在预计处理时间内与您联系。",
                "您也可以通过工单号查询工单进度。",
            ]
            return "\n".join(lines)

    def query_ticket(self, ticket_id: str) -> str:
        """
        查询工单状态（按工单号精确查询）。

        Args:
            ticket_id: 工单号

        Returns:
            格式化的工单信息字符串。
        """
        logger.info(f"[RepairService] 查询工单：ticket_id={ticket_id}")

        with SyncSession(_sync_engine) as session:
            ticket = session.execute(
                select(RepairTicket).where(RepairTicket.ticket_id == ticket_id.strip())
            ).scalar_one_or_none()

            if not ticket:
                return f"【未找到工单】未查询到工单号为 {ticket_id} 的工单，请确认工单号是否正确。"

            created_str = ticket.created_at.strftime("%Y-%m-%d %H:%M:%S") if ticket.created_at else ""
            lines = [
                f"【工单 {ticket.ticket_id}】",
                f"设备型号：{ticket.device_model}",
                f"故障类别：{ticket.fault_category}",
                f"故障描述：{ticket.fault_description}",
                f"工单状态：{ticket.status}",
                f"创建时间：{created_str}",
                f"预计处理时间：{ticket.estimated_hours}小时内",
            ]
            return "\n".join(lines)

    def query_user_tickets(self, user_id: str) -> str:
        """
        查询用户的所有工单（按创建时间倒序）。

        Args:
            user_id: 用户ID

        Returns:
            格式化的工单列表字符串。
        """
        logger.info(f"[RepairService] 查询用户工单：user_id={user_id}")

        with SyncSession(_sync_engine) as session:
            tickets = session.execute(
                select(RepairTicket)
                .where(RepairTicket.user_id == str(user_id).strip())
                .order_by(RepairTicket.created_at.desc())
            ).scalars().all()

            if not tickets:
                return f"【暂无工单】用户 {user_id} 名下暂无售后工单记录。"

            lines = [f"【用户 {user_id} 的工单列表】（共 {len(tickets)} 条）\n"]
            for i, t in enumerate(tickets, 1):
                created_str = t.created_at.strftime("%Y-%m-%d %H:%M:%S") if t.created_at else ""
                lines.append(f"--- 工单 {i} ---")
                lines.append(f"工单号：{t.ticket_id}")
                lines.append(f"设备型号：{t.device_model}")
                lines.append(f"故障类别：{t.fault_category}")
                lines.append(f"工单状态：{t.status}")
                lines.append(f"创建时间：{created_str}")
                lines.append("")
            return "\n".join(lines)


# 模块级单例
repair_service = RepairService()
