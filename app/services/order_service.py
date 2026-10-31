"""
用户地址服务
============
根据用户ID查询其所在城市（用于天气查询、报告生成等场景）。
使用内置地址簿 mock 数据，不依赖外部 API。
"""
from app.utils.logger_handler import logger


# ============================================================
# 用户地址簿（mock 数据）
# ============================================================
# user_id 与 agent_tools.py 中的 user_ids 对应（1001~1010）
# 同时包含数据库自增ID用户（前端注册用户，ID=1~10）
USER_ADDRESS_BOOK = {
    "1001": "深圳",
    "1002": "合肥",
    "1003": "杭州",
    "1004": "深圳",
    "1005": "广州",
    "1006": "北京",
    "1007": "上海",
    "1008": "成都",
    "1009": "武汉",
    "1010": "南京",
    "1": "深圳",
    "2": "合肥",
    "3": "杭州",
    "4": "深圳",
    "5": "广州",
    "6": "北京",
    "7": "上海",
    "8": "成都",
    "9": "武汉",
    "10": "南京",
}


class OrderService:
    """
    用户地址服务。

    保留 OrderService 类名和 order_service 单例是为了兼容
    agent_tools.py 中 get_user_location 工具的现有导入，
    后续可重命名为 LocationService。
    """

    def get_user_city(self, user_id: str) -> str:
        """
        根据用户ID查询其所在城市。

        Args:
            user_id: 用户ID

        Returns:
            城市名称，查不到返回"未知"
        """
        city = USER_ADDRESS_BOOK.get(user_id.strip(), "未知")
        logger.info(f"[OrderService] 查询用户城市：user_id={user_id} → {city}")
        return city


# 模块级单例
order_service = OrderService()
