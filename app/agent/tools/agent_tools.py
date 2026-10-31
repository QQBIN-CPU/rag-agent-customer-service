"""
Agent 工具集：使用 @tool 装饰器注册可供 Agent 调用的工具。

工具清单（按客服域分组）：
  - 产品咨询：rag_summarize, query_robot_price
  - 故障诊断/售后：rag_summarize, create_repair_ticket, query_repair_ticket, query_my_tickets
  - 辅助：get_user_location, get_user_id
  - 跨域：save_memory（在 memory_tools.py）
"""
import random

from langchain_core.tools import tool

from app.utils.logger_handler import logger
from app.rag.rag_service import RagSummarizeService

# RAG 服务实例（模块级单例）
rag = RagSummarizeService()

# 注意：product_price_service / repair_service 等不在顶部导入，
# 而是在函数内部延迟导入，避免 services/__init__.py 触发循环依赖。

user_ids = ["1001", "1002", "1003", "1004", "1005",
            "1006", "1007", "1008", "1009", "1010"]


# ============================================================
# 产品咨询域
# ============================================================

@tool(description="从知识库中检索扫地机器人相关的产品知识、故障排查、使用说明、保养建议等信息。当用户询问产品功能、故障怎么解决、怎么使用、怎么保养时优先调用。")
def rag_summarize(query: str) -> str:
    return rag.rag_summarize(query)


@tool(description="查询扫地机器人的市场参考价格。传入品牌名（如科沃斯、石头、追觅、小米、云鲸、美的）和型号（如T20、G20、X30，可选），返回参考价格和核心配置。支持模糊匹配型号。")
def query_robot_price(brand: str, model: str = "") -> str:
    """
    查询扫地机器人市场价格。
    底层查询内置的扫地机器人价格数据库，返回参考价格和核心配置。
    """
    from app.services.product_price_service import product_price_service
    logger.info(f"[query_robot_price] 品牌={brand}, 型号={model}")
    return product_price_service.query_robot_price(brand=brand, model=model)


# ============================================================
# 售后/工单域
# ============================================================

@tool(description="创建售后维修工单。当用户明确要求报修、申请售后、登记维修时调用。需传入用户ID、设备型号、故障类别（可选值：开机故障/清扫异常/充电/回充问题/网络连接问题/噪音异常/漏水/渗水/传感器故障/其他）、故障现象描述、联系电话。")
def create_repair_ticket(user_id: str, device_model: str, fault_category: str, fault_description: str, contact_phone: str) -> str:
    """
    创建售后维修工单（写操作）。
    提交用户报修信息，生成工单号并返回受理结果。
    """
    from app.services.repair_service import repair_service
    logger.info(f"[create_repair_ticket] user_id={user_id}, device={device_model}, category={fault_category}")
    return repair_service.create_repair_ticket(
        user_id=user_id,
        device_model=device_model,
        fault_category=fault_category,
        fault_description=fault_description,
        contact_phone=contact_phone,
    )


@tool(description="查询售后工单的处理状态。当用户询问我的工单进度、报修结果、维修到哪一步了时调用。传入工单号（如RT20261028001）精确查询。如果用户不知道工单号，不要用这个工具，改用 query_my_tickets 查他名下所有工单。")
def query_repair_ticket(ticket_id: str) -> str:
    """
    查询单个工单状态（读操作）。
    根据工单号返回工单的当前状态、故障描述、预计处理时间。
    """
    from app.services.repair_service import repair_service
    logger.info(f"[query_repair_ticket] ticket_id={ticket_id}")
    return repair_service.query_ticket(ticket_id=ticket_id)


@tool(description="查询当前用户名下的所有售后工单列表。当用户说'我的工单'、'我报修过吗'、'我有几个维修记录'但不知道工单号时调用。不需要传参，自动识别当前用户。")
def query_my_tickets() -> str:
    """
    查询当前用户的所有工单（读操作）。
    自动从上下文获取用户ID，返回该用户所有工单的列表和状态。
    """
    from app.agent.tools.memory_tools import current_user_id
    from app.services.repair_service import repair_service

    user_id = current_user_id.get()
    if user_id == "unknown":
        return "无法识别当前用户，请先登录。"
    logger.info(f"[query_my_tickets] user_id={user_id}")
    return repair_service.query_user_tickets(user_id=user_id)


# ============================================================
# 辅助工具
# ============================================================

@tool(description="获取当前用户所在城市的名称，以纯字符串形式返回")
def get_user_location() -> str:
    """
    获取当前用户所在城市。
    从会话上下文获取当前用户ID，再查用户地址簿返回对应城市。
    """
    from app.agent.tools.memory_tools import current_user_id
    from app.services.order_service import order_service

    user_id = current_user_id.get()
    if user_id == "unknown":
        logger.warning("[get_user_location] 上下文无用户ID，无法获取城市")
        return "未知"
    return order_service.get_user_city(user_id)


@tool(description="获取当前用户的ID，以纯字符串形式返回")
def get_user_id() -> str:
    """
    获取当前用户ID。
    优先从会话上下文获取；若上下文未设置（首次调用），随机分配一个用户ID。
    """
    from app.agent.tools.memory_tools import current_user_id

    uid = current_user_id.get()
    if uid != "unknown":
        return uid
    return random.choice(user_ids)
