"""
商品价格查询服务（内置数据版）
==============================
当前使用内置的扫地机器人价格数据库，不依赖外部 API。
适合学习/演示阶段使用，Agent 工具调用方式不变。

以后申请到淘宝客/京东联盟 API 后，只需把 query_robot_price 方法内部
改成调用真实 API 即可，工具层（agent_tools.py）和 Agent 逻辑都不用动。

数据说明：
- 以下价格为 2025-2026 年主流电商平台的参考售价（日常价，非大促价）
- 实际价格随促销活动波动，仅供参考
- 如需更新价格，直接修改 ROBOT_PRICE_DB 即可
"""
import re
from typing import Optional

from app.utils.logger_handler import logger


# ============================================================
# 内置扫地机器人价格数据库
# ============================================================
# 每条记录包含：品牌、型号、参考价、原价、产品亮点
# 品牌名和型号都用小写存储，匹配时不区分大小写
ROBOT_PRICE_DB = [
    # ---------- 科沃斯 ----------
    {"brand": "科沃斯", "model": "T20 PRO", "price": 3999, "original_price": 4599,
     "features": "热水洗拖布/5200Pa吸力/自动集尘/自动清洗"},
    {"brand": "科沃斯", "model": "T20 MAX", "price": 3499, "original_price": 3999,
     "features": "热水洗拖布/5200Pa吸力/自动集尘/自动清洗"},
    {"brand": "科沃斯", "model": "T20", "price": 2999, "original_price": 3499,
     "features": "热水洗拖布/5200Pa吸力/自动集尘"},
    {"brand": "科沃斯", "model": "T30 PRO", "price": 4699, "original_price": 5299,
     "features": "11000Pa吸力/恒压活水洗拖/自动集尘/自动清洗"},
    {"brand": "科沃斯", "model": "X2 PRO", "price": 4999, "original_price": 5699,
     "features": "方形机身/8mm拖布抬升/AINA语音助手"},
    {"brand": "科沃斯", "model": "N8", "price": 1599, "original_price": 1999,
     "features": "入门款/激光导航/扫拖一体/2300Pa吸力"},

    # ---------- 石头 ----------
    {"brand": "石头", "model": "G20", "price": 4299, "original_price": 4999,
     "features": "双旋拖布/6000Pa吸力/自动集尘/自动清洗/热风烘干"},
    {"brand": "石头", "model": "P10", "price": 2999, "original_price": 3499,
     "features": "双旋拖布/5500Pa吸力/自动集尘/自动清洗"},
    {"brand": "石头", "model": "P10 PRO", "price": 3599, "original_price": 4199,
     "features": "双旋拖布/7000Pa吸力/自动集尘/自动上下水/热风烘干"},
    {"brand": "石头", "model": "G10", "price": 2499, "original_price": 2999,
     "features": "声波震动拖布/2500Pa吸力/自动清洗拖布"},
    {"brand": "石头", "model": "V20", "price": 4999, "original_price": 5499,
     "features": "超薄机身/0缠清扫系统/机械臂伸缩拖布"},

    # ---------- 追觅 ----------
    {"brand": "追觅", "model": "X30 PRO", "price": 4999, "original_price": 5699,
     "features": "10mm拖布抬升/8300Pa吸力/自动集尘/自动上下水/割毛滚刷"},
    {"brand": "追觅", "model": "S20", "price": 2999, "original_price": 3499,
     "features": "双旋拖布/3000Pa吸力/自动集尘/自动清洗"},
    {"brand": "追觅", "model": "X20 PRO", "price": 4299, "original_price": 4999,
     "features": "8mm拖布抬升/7000Pa吸力/自动集尘/自动上下水"},
    {"brand": "追觅", "model": "S10", "price": 2499, "original_price": 2999,
     "features": "双旋拖布/5300Pa吸力/自动清洗拖布/热风烘干"},

    # ---------- 小米 ----------
    {"brand": "小米", "model": "全能扫拖机器人2", "price": 2999, "original_price": 3499,
     "features": "双拖布/4000Pa吸力/自动集尘/自动清洗/热风烘干"},
    {"brand": "小米", "model": "免洗扫拖机器人2", "price": 1999, "original_price": 2499,
     "features": "声波震动拖布/4000Pa吸力/自动清洗拖布"},
    {"brand": "小米", "model": "扫拖机器人2", "price": 1599, "original_price": 1899,
     "features": "激光导航/2800Pa吸力/扫拖一体/入门款"},

    # ---------- 云鲸 ----------
    {"brand": "云鲸", "model": "J4", "price": 3699, "original_price": 4299,
     "features": "气旋导流式防缠绕滚刷/拖布自动抬升/自动集尘/自动清洗"},
    {"brand": "云鲸", "model": "J3", "price": 2999, "original_price": 3699,
     "features": "拖布自动抬升/自动清洗/自动换水/3000Pa吸力"},
    {"brand": "云鲸", "model": "J5", "price": 4299, "original_price": 4999,
     "features": "仿生防缠绕/双锥气旋/拖布自动抬升/自动集尘"},

    # ---------- 美的 ----------
    {"brand": "美的", "model": "灵眸W20 Pro", "price": 3299, "original_price": 3999,
     "features": "AI双视结构光/7000Pa吸力/自动集尘/自动上下水"},
    {"brand": "美的", "model": "M7", "price": 1299, "original_price": 1699,
     "features": "激光导航/4000Pa吸力/扫拖一体/入门性价比款"},
]


class ProductPriceService:
    """
    商品价格查询服务（内置数据版）。

    以后替换成真实 API 时，只需改 query_robot_price 方法内部实现，
    方法签名和返回格式保持不变即可。
    """

    def _normalize(self, text: str) -> str:
        """
        把文本转成小写并去掉空格，用于模糊匹配。
        例如 "科沃斯 T20" → "科沃斯t20"
        """
        return re.sub(r"\s+", "", text).lower()

    def query_robot_price(self, brand: str, model: str = "") -> str:
        """
        查询扫地机器人市场价格（给 Agent 工具调用的高层方法）。

        Args:
            brand: 品牌名，如 "科沃斯"、"石头"、"追觅"、"小米"、"云鲸"
            model: 型号，如 "T20"、"G20"、"X30"，可为空

        Returns:
            格式化的价格信息字符串，直接可以放进 Agent 记忆里。
        """
        brand_norm = self._normalize(brand)
        model_norm = self._normalize(model)

        logger.info(f"[ProductPriceService] 查询价格：brand={brand}, model={model}")

        # ---- 第1步：按品牌筛选 ----
        matched = [
            item for item in ROBOT_PRICE_DB
            if self._normalize(item["brand"]) == brand_norm
        ]

        # 品牌都没匹配到 → 告诉 Agent 不支持这个品牌
        if not matched:
            supported = "、".join(sorted(set(item["brand"] for item in ROBOT_PRICE_DB)))
            return (
                f"【未找到该品牌】暂未收录 {brand} 品牌的扫地机器人价格数据。\n"
                f"目前支持的品牌：{supported}"
            )

        # ---- 第2步：如果指定了型号，在品牌结果里按型号模糊匹配 ----
        if model_norm:
            exact = [
                item for item in matched
                if self._normalize(item["model"]) == model_norm
            ]
            if exact:
                matched = exact
            else:
                # 精确匹配不到，尝试"包含"匹配
                # 比如用户说"T20"，能匹配到"T20 PRO"、"T20 MAX"、"T20"
                fuzzy = [
                    item for item in matched
                    if model_norm in self._normalize(item["model"])
                    or self._normalize(item["model"]) in model_norm
                ]
                if fuzzy:
                    matched = fuzzy
                # 模糊也没匹配到 → 列出该品牌所有型号供参考
                else:
                    models = "、".join(item["model"] for item in matched)
                    return (
                        f"【未找到该型号】{brand} 品牌下没有找到 \"{model}\" 型号。\n"
                        f"{brand} 已收录的型号：{models}"
                    )

        # ---- 第3步：格式化输出 ----
        # 只指定品牌没指定型号 → 返回该品牌所有型号
        # 指定了型号 → 返回匹配到的型号（可能1个或多个）
        if len(matched) == 1:
            item = matched[0]
            lines = [
                f"【{item['brand']} {item['model']} 市场参考价】",
                f"  当前参考价：¥{item['price']}",
                f"  原价：¥{item['original_price']}",
                f"  核心配置：{item['features']}",
            ]
            return "\n".join(lines)

        # 多款匹配 → 列表展示 + 价格区间
        lines = [f"【{brand}{(' ' + model) if model else ''} 扫地机器人 价格参考】（共{len(matched)}款）"]
        for i, item in enumerate(matched, 1):
            lines.append(
                f"  {i}. {item['model']}：¥{item['price']}（原价¥{item['original_price']}）— {item['features']}"
            )

        prices = [item["price"] for item in matched]
        lines.append(f"\n  价格区间：¥{min(prices)} ~ ¥{max(prices)}")
        return "\n".join(lines)


# 模块级单例（和 weather_service、memory_service 一样的模式）
product_price_service = ProductPriceService()
