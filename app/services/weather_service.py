"""
天气查询服务
============
封装高德地图开放平台天气查询 API，用于获取指定城市的实时天气。

API 说明：
- 接口名称：天气查询（Web服务API）
- 接口地址：https://restapi.amap.com/v3/weather/weatherInfo
- 请求方式：GET
- 认证方式：key 参数（在 URL 中传递，不需要签名）
- 个人开发者可免费申请，有每日调用额度（通常30万次/天）

注意：高德天气 API 的 city 参数需要传城市编码（adcode），不是城市名称。
      本服务内置了常见城市的 adcode 映射表，同时支持调用地理编码 API 自动转换。

申请步骤见文件末尾注释。
"""
import json
from typing import Optional

import requests

from app.utils.logger_handler import logger
from app.core.config import settings


class WeatherService:
    """
    天气查询服务。
    负责：城市名转adcode、调用高德API、解析返回、异常降级。
    """

    # 高德天气查询接口地址
    WEATHER_URL = "https://restapi.amap.com/v3/weather/weatherInfo"

    # 高德地理编码接口（用于把城市名转成adcode）
    GEOCODE_URL = "https://restapi.amap.com/v3/geocode/geo"

    # 常见城市 adcode 映射表（覆盖大部分热门城市，避免每次都调地理编码API）
    # adcode 是高德的城市编码，6位数字，前两位代表省份
    CITY_ADCODE_MAP = {
        # 直辖市
        "北京": "110000", "上海": "310000", "天津": "120000", "重庆": "500000",
        # 广东省
        "深圳": "440300", "广州": "440100", "东莞": "441900", "佛山": "440600",
        "珠海": "440400", "中山": "442000", "惠州": "441300",
        # 江苏省
        "南京": "320100", "苏州": "320500", "无锡": "320200", "常州": "320400",
        "南通": "320600", "徐州": "320300",
        # 浙江省
        "杭州": "330100", "宁波": "330200", "温州": "330300", "嘉兴": "330400",
        "绍兴": "330600", "金华": "330700",
        # 四川省
        "成都": "510100", "绵阳": "510700",
        # 湖北省
        "武汉": "420100", "宜昌": "420500", "襄阳": "420600",
        # 湖南省
        "长沙": "430100", "株洲": "430200",
        # 福建省
        "福州": "350100", "厦门": "350200", "泉州": "350500",
        # 山东省
        "济南": "370100", "青岛": "370200", "烟台": "370600", "潍坊": "370700",
        # 河南省
        "郑州": "410100", "洛阳": "410300",
        # 河北省
        "石家庄": "130100", "保定": "130600", "唐山": "130200",
        # 安徽省
        "合肥": "340100", "芜湖": "340200",
        # 江西省
        "南昌": "360100", "赣州": "360700",
        # 辽宁省
        "沈阳": "210100", "大连": "210200",
        # 吉林省
        "长春": "220100",
        # 黑龙江省
        "哈尔滨": "230100",
        # 陕西省
        "西安": "610100",
        # 山西省
        "太原": "140100",
        # 云南省
        "昆明": "530100", "大理": "532900", "丽江": "530700",
        # 贵州省
        "贵阳": "520100",
        # 广西
        "南宁": "450100", "桂林": "450300", "柳州": "450200",
        # 海南省
        "海口": "460100", "三亚": "460200",
        # 甘肃省
        "兰州": "620100",
        # 青海省
        "西宁": "630100",
        # 宁夏
        "银川": "640100",
        # 新疆
        "乌鲁木齐": "650100",
        # 内蒙古
        "呼和浩特": "150100", "包头": "150200",
        # 西藏
        "拉萨": "540100",
        # 湖南省（补充）
        "衡阳": "430400", "岳阳": "430600",
        # 其他热门城市
        "苏州": "320500", "无锡": "320200",
    }

    def __init__(self):
        # 从项目配置读取高德 API Key（pydantic-settings 会自动从 .env 加载）
        # 注意：Key 类型必须选「Web服务」，选错会报 INVALID_USER_KEY
        self.api_key = settings.amap_web_api_key

        # HTTP 会话
        self._session = requests.Session()

    def _is_configured(self) -> bool:
        """检查是否已配置 API Key"""
        return bool(self.api_key)

    def _get_adcode(self, city_name: str) -> Optional[str]:
        """
        把城市名转换成高德 adcode。
        优先查内置映射表，查不到就调用高德地理编码API。

        Args:
            city_name: 城市名，如 "北京"、"深圳"

        Returns:
            adcode 字符串，失败返回 None
        """
        # 先查内置映射表（最快，不消耗API额度）
        if city_name in self.CITY_ADCODE_MAP:
            return self.CITY_ADCODE_MAP[city_name]

        # 映射表里没有，调用地理编码API转换
        # 地理编码API：把地址文字转成经纬度和adcode
        try:
            params = {
                "key": self.api_key,
                "address": city_name,
            }
            response = self._session.get(
                url=self.GEOCODE_URL,
                params=params,
                timeout=5,
            )
            response.raise_for_status()
            data = response.json()

            if data.get("status") == "1" and data.get("geocodes"):
                adcode = data["geocodes"][0].get("adcode")
                if adcode:
                    logger.info(f"[WeatherService] 城市 {city_name} 转换为 adcode={adcode}")
                    return adcode

            logger.warning(f"[WeatherService] 地理编码未找到城市: {city_name}")
            return None

        except Exception as e:
            logger.error(f"[WeatherService] 地理编码API调用失败: {e}")
            return None

    def get_weather(self, city: str, extensions: str = "base") -> Optional[dict]:
        """
        查询指定城市的天气。

        Args:
            city: 城市名（中文，如 "北京"），服务内部自动转成 adcode
            extensions: 气象类型
                        - base: 实况天气（默认，当前温度、天气现象等）
                        - all: 预报天气（未来4天的预报）

        Returns:
            天气信息字典，包含 天气、温度、风向、风力、湿度 等；
            失败或未配置时返回 None。
        """
        # ── 前置检查 ──
        if not self._is_configured():
            logger.warning("[WeatherService] 未配置高德API Key，跳过真实调用")
            return None

        # ── 城市名转 adcode ──
        adcode = self._get_adcode(city)
        if not adcode:
            logger.error(f"[WeatherService] 无法获取城市 {city} 的 adcode")
            return None

        # ── 构造请求参数 ──
        params = {
            "key": self.api_key,
            "city": adcode,
            "extensions": extensions,
            "output": "JSON",
        }

        try:
            # ── 发送 GET 请求（高德API不需要签名，直接带key就行）──
            logger.info(f"[WeatherService] 调用高德天气API，城市={city}({adcode})，类型={extensions}")
            response = self._session.get(
                url=self.WEATHER_URL,
                params=params,
                timeout=8,  # 8秒超时
            )
            response.raise_for_status()

            # ── 解析返回 ──
            result = response.json()
            logger.debug(f"[WeatherService] API原始返回: {json.dumps(result, ensure_ascii=False)[:300]}")

            # ── 检查状态码 ──
            # 高德返回格式：{"status": "1", "info": "OK", "infocode": "10000", "lives": [...]}
            if result.get("status") != "1":
                logger.error(f"[WeatherService] API返回错误: status={result.get('status')}, info={result.get('info')}")
                return None

            # ── 实况天气（base）──
            if extensions == "base":
                lives = result.get("lives", [])
                if not lives:
                    logger.info(f"[WeatherService] 城市 {city} 未获取到天气数据")
                    return None

                live = lives[0]
                return {
                    "province": live.get("province", ""),        # 省份
                    "city": live.get("city", ""),                # 城市名
                    "weather": live.get("weather", ""),          # 天气现象（晴、多云、雨等）
                    "temperature": live.get("temperature", ""),  # 温度（摄氏度）
                    "winddirection": live.get("winddirection", ""),  # 风向
                    "windpower": live.get("windpower", ""),      # 风力
                    "humidity": live.get("humidity", ""),        # 湿度（百分比）
                    "reporttime": live.get("reporttime", ""),    # 数据发布时间
                }

            # ── 预报天气（all）──
            else:
                forecasts = result.get("forecasts", [])
                if not forecasts:
                    return None
                return forecasts[0]  # 返回完整的预报数据

        except requests.exceptions.Timeout:
            logger.error("[WeatherService] 请求高德天气API超时")
            return None
        except requests.exceptions.RequestException as e:
            logger.error(f"[WeatherService] 请求高德天气API网络异常: {e}")
            return None
        except (json.JSONDecodeError, KeyError, TypeError) as e:
            logger.error(f"[WeatherService] 解析高德天气API返回失败: {e}")
            return None

    def get_weather_text(self, city: str) -> str:
        """
        获取格式化的天气文字描述（给Agent工具调用的高层方法）。

        Args:
            city: 城市名，如 "北京"

        Returns:
            格式化的天气信息字符串，直接可以放进Agent记忆里。
        """
        # 调用实况天气
        weather = self.get_weather(city, extensions="base")

        # ── 降级处理1：未配置API Key ──
        if weather is None and not self._is_configured():
            return (
                f"【天气查询功能暂未启用】当前未配置高德地图API Key，"
                f"无法查询 {city} 的实时天气。"
                f"请在 .env 文件中配置 AMAP_WEB_API_KEY 后启用。"
            )

        # ── 降级处理2：API调用失败 ──
        if weather is None:
            return f"【天气查询失败】暂时无法获取 {city} 的天气信息，请稍后再试。"

        # ── 正常返回：格式化天气信息 ──
        return (
            f"【{city}实时天气】\n"
            f"天气：{weather['weather']}\n"
            f"温度：{weather['temperature']}摄氏度\n"
            f"风向：{weather['winddirection']}风，风力{weather['windpower']}级\n"
            f"湿度：{weather['humidity']}%\n"
            f"数据更新时间：{weather['reporttime']}"
        )


# 模块级单例
weather_service = WeatherService()


# ============================================================================
# 高德地图 API 申请步骤（非常简单，个人开发者免费）
# ============================================================================
# 1. 访问高德开放平台：https://lbs.amap.com/
# 2. 用手机号注册账号（个人开发者即可，不需要企业资质）
# 3. 进入「控制台」→「应用管理」→「我的应用」→「创建新应用」
# 4. 应用名称随便填，比如「扫地机器人智能客服」
# 5. 创建应用后，点击「添加Key」：
#    - Key名称：随便填
#    - 服务平台：必须选「Web服务」（注意：不是Web端JS API，也不是Android/iOS）
#    - 勾选「天气查询」和「地理编码」权限
# 6. 提交后就能看到 Key 字符串（32位）
# 7. 在项目 .env 文件中配置：
#      AMAP_WEB_API_KEY=你的Key
# 8. 重启应用即可使用
#
# 注意事项：
# - 个人开发者免费额度：天气查询 30万次/天，地理编码 30万次/天，完全够用
# - Key 类型一定要选「Web服务」，选其他类型会报 INVALID_USER_KEY 错误
# - 高德API不需要签名，直接在URL里带 key 参数就行，比京东/淘宝简单很多
# - city 参数需要 adcode（城市编码），本服务已内置常见城市映射，冷门城市会自动调地理编码API转换
# ============================================================================
