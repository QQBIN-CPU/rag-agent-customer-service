"""
应用配置管理（pydantic-settings）

所有配置从环境变量 / .env 文件读取，类型安全，启动时校验。
配置优先级（从高到低）：
  1. 构造 Settings 时显式传入
  2. 系统环境变量
  3. .env 文件
  4. 类里的默认值
"""
from typing import List

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """全局配置单例。字段名和环境变量名一一对应（不区分大小写）。"""

    # ========== 基础配置 ==========
    app_name: str = "智扫通智能客服"
    app_env: str = "dev"                 # dev / prod
    api_prefix: str = "/api/v1"          # 所有 API 路由的统一前缀
    debug: bool = True                    # 调试模式，生产环境设为 false

    # ========== 数据库（MySQL）==========
    # 格式：mysql+aiomysql://用户名:密码@主机:端口/数据库名?charset=utf8mb4
    # charset=utf8mb4 必须加，支持 emoji 和所有中文字符
    database_url: str = "mysql+aiomysql://root:123456@127.0.0.1:3306/zhisaotong?charset=utf8mb4"
    db_echo: bool = False                 # 是否打印SQL语句（调试用）

    # MySQL 连接池配置
    db_pool_size: int = 10               # 连接池大小（常驻连接数）
    db_max_overflow: int = 20            # 最大溢出连接数
    db_pool_recycle: int = 3600          # 连接回收时间(秒)，防止MySQL 8小时超时
    db_pool_pre_ping: bool = True        # 连接前先ping，防止使用已断开的连接

    # ========== JWT 认证 ==========
    # JWT 签名密钥，生产环境必须用随机长字符串（比如 openssl rand -hex 32）
    jwt_secret_key: str = "change-me-in-production-please-use-a-long-random-string"
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 60 * 24   # Access Token 有效期：24小时

    # ========== CORS 跨域 ==========
    # 允许的前端来源，.env 里用逗号分隔
    cors_origins: str = "http://localhost:5173,http://localhost:3000"

    @property
    def cors_origins_list(self) -> List[str]:
        """把逗号分隔的字符串转成列表，供 CORS 中间件使用。"""
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    # ========== Agent 功能开关 ==========
    tool_cache_enabled: bool = True       # 工具结果缓存开关
    agent_max_iterations: int = 10        # Agent最大迭代次数

    # ========== 工具缓存 ==========
    # 缓存后端：memory（进程内字典，开发/单机）或 redis（分布式缓存，生产/多实例）
    cache_backend: str = "memory"
    # Redis 连接地址，格式：redis://[:密码@]主机:端口/库号
    # 留空且 cache_backend=redis 时，自动降级为内存缓存
    redis_url: str = ""
    redis_key_prefix: str = "tool_cache"  # Redis key 前缀，便于按业务隔离
    redis_socket_timeout: float = 2.0     # Redis 读写超时（秒），防止缓存拖慢主流程
    redis_socket_connect_timeout: float = 2.0  # Redis 连接超时（秒）

    # ========== 第三方 API 密钥（Agent工具调用用）==========
    # 高德地图 Web服务 API Key（天气查询工具用）
    amap_web_api_key: str = ""
    # 淘宝客 API（商品价格查询工具用）
    taobao_tbk_app_key: str = ""
    taobao_tbk_app_secret: str = ""
    # --- bochaWeb搜索 API---
    bocha_api_key:str="sk-8804b8e0244f4f46811472d1645d4043"
    # ========== pydantic-settings 配置 ==========
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",                    # .env 里有多余字段时忽略
    )


# 全局单例：整个应用导入这一个对象即可
settings = Settings()
