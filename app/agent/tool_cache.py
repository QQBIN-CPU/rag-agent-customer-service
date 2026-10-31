"""
工具结果缓存（Tool Cache）
=========================
相同参数的工具调用结果缓存起来，短时间内不重复调用外部 API。

好处：
  - 省钱：不重复调用有次数限制的外部 API（如高德天气、淘宝客）
  - 提速：命中缓存时直接返回，省掉网络请求时间（通常 0.5~2 秒）

支持两种后端（通过 CACHE_BACKEND 环境变量切换）：
  - memory：进程内字典缓存，默认值，开发/单机部署用
  - redis：Redis 分布式缓存，多实例/生产环境用

两种后端实现同一套接口（BaseToolCache），中间件调用方无感知。

Redis 降级策略：
  - 启动时 Redis 连不上 → 自动降级为内存缓存，记 warning
  - 运行时 Redis 断开 → get 返回 None（当未命中），set 静默跳过，不影响 Agent
"""
import time
import json
import hashlib
from abc import ABC, abstractmethod
from typing import Optional, Dict, List

from app.utils.logger_handler import logger


# ============================================================
# 各工具的缓存 TTL（秒）配置（两种后端共用）
# ============================================================
# TTL = Time To Live，缓存存活时间。
# 不同工具数据变化频率不同，TTL 也不同：
#   - 天气：30分钟内变化不大
#   - 商品价格：2小时内基本稳定
#   - 使用记录：5分钟内可能有新数据
#   - RAG知识库：10分钟（知识库内容不变，但也不用永久缓存）
#   - 用户ID：10分钟（不会变）
TOOL_CACHE_TTL: Dict[str, int] = {
    "get_weather": 30 * 60,           # 30分钟
    "query_robot_price": 2 * 60 * 60, # 2小时
    "fetch_external_data": 5 * 60,    # 5分钟
    "rag_summarize": 10 * 60,         # 10分钟
    "get_user_id": 10 * 60,           # 10分钟
    "get_user_location": 10 * 60,     # 10分钟
    # get_current_month / fill_context_for_report 不配置 = 不缓存
}

# 内存缓存最大条数，超过后自动清理最早的（Redis 版由 maxmemory-policy 管理，不受此限制）
MAX_CACHE_SIZE = 100


# ============================================================
# 公共工具函数
# ============================================================
def _make_key(tool_name: str, args: dict) -> str:
    """
    生成缓存 key：工具名 + 参数JSON的MD5哈希。

    用 sort_keys=True 保证参数顺序不同但内容相同时 key 一致，
    比如 {"city":"深圳","a":1} 和 {"a":1,"city":"深圳"} 算同一个缓存。
    """
    args_str = json.dumps(args, sort_keys=True, ensure_ascii=False)
    args_hash = hashlib.md5(args_str.encode("utf-8")).hexdigest()
    return f"{tool_name}:{args_hash}" #返回str


def _format_args(args: dict) -> str:
    """把参数格式化成简短的文本，用于日志展示"""
    if not args:
        return "()"
    items = [f"{k}={v}" for k, v in list(args.items())[:3]]
    text = ", ".join(items)
    if len(args) > 3:
        text += ", ..."
    return f"({text})"


# ============================================================
# 抽象基类：定义缓存接口和共用逻辑
# ============================================================
class BaseToolCache(ABC):
    """
    工具缓存抽象基类。

    所有缓存后端必须实现 get / set / clear / stats 四个方法，
    is_cacheable / get_ttl 两种后端逻辑一致，在基类实现。
    """

    def is_cacheable(self, tool_name: str) -> bool:
        """
        判断该工具是否需要缓存。
        只有在 TTL 配置里的工具才缓存，其他工具（如 fill_context_for_report）
        每次都真实执行。
        """
        return tool_name in TOOL_CACHE_TTL

    def get_ttl(self, tool_name: str) -> int:
        """获取工具的缓存TTL（秒）"""
        return TOOL_CACHE_TTL.get(tool_name, 0)

    @abstractmethod
    def get(self, tool_name: str, args: dict) -> Optional[str]:
        """查缓存，命中返回结果文本，未命中/过期返回 None"""
        raise NotImplementedError

    @abstractmethod
    def set(self, tool_name: str, args: dict, result: str):
        """写缓存"""
        raise NotImplementedError

    @abstractmethod
    def clear(self):
        """清空所有缓存"""
        raise NotImplementedError

    @abstractmethod
    def stats(self) -> dict:
        """返回缓存统计信息（调试用）"""
        raise NotImplementedError


# ============================================================
# 内存缓存实现（默认后端）
# ============================================================
class MemoryToolCache(BaseToolCache):
    """
    进程内字典缓存。

    用法：
        cache = MemoryToolCache()
        result = cache.get("get_weather", {"city": "深圳"})
        if result is not None:
            return result  # 命中
        cache.set("get_weather", {"city": "深圳"}, result)

    注意：
      - 程序重启后缓存清空（内存级，不做持久化）
      - 多进程/多实例部署时各进程缓存不共享
      - 有最大容量限制，超出后按插入顺序清理最早的（FIFO）
    """

    def __init__(self):
        self._cache: Dict[str, tuple] = {}   # key → (结果, 过期时间戳)
        self._insert_order: List[str] = []   # 记录key插入顺序，用于FIFO清理

    def get(self, tool_name: str, args: dict) -> Optional[str]:
        key = _make_key(tool_name, args)

        if key not in self._cache:
            return None

        result, expire_time = self._cache[key]

        # 检查是否过期
        if time.time() > expire_time:
            del self._cache[key]
            if key in self._insert_order:
                self._insert_order.remove(key)
            logger.debug(f"[缓存] {tool_name} 缓存已过期，已清除")
            return None

        remaining = int(expire_time - time.time())
        logger.info(f"[缓存] 命中 {tool_name}{_format_args(args)}，剩余 {remaining} 秒")
        return result

    def set(self, tool_name: str, args: dict, result: str):
        ttl = self.get_ttl(tool_name)
        if ttl <= 0:
            return  # 该工具不缓存

        key = _make_key(tool_name, args)
        expire_time = time.time() + ttl

        # 如果是新key，记录插入顺序
        if key not in self._cache:
            self._insert_order.append(key)

        self._cache[key] = (result, expire_time)  #value = (结果, 过期时间戳)
        logger.info(f"[缓存] 已缓存 {tool_name}{_format_args(args)}，有效期 {ttl} 秒")

        # 超过最大容量，清理最早的缓存
        self._evict_if_needed()

    def clear(self):
        count = len(self._cache)
        self._cache.clear()
        self._insert_order.clear()
        logger.info(f"[缓存] 已清空全部 {count} 条内存缓存")

    def stats(self) -> dict:
        return {
            "backend": "memory",
            "total_entries": len(self._cache),
            "max_size": MAX_CACHE_SIZE,
            "cached_tools": list({k.split(":")[0] for k in self._cache.keys()}),
        }

    def _evict_if_needed(self):
        """缓存条数超限时，删除最早插入的"""
        while len(self._cache) > MAX_CACHE_SIZE and self._insert_order:
            oldest_key = self._insert_order.pop(0)
            self._cache.pop(oldest_key, None)
            logger.debug(f"[缓存] 容量超限，清理最早缓存: {oldest_key}")


# 向后兼容别名：老代码可能直接 import ToolCache
ToolCache = MemoryToolCache


# ============================================================
# Redis 缓存实现（分布式后端）
# ============================================================
class RedisToolCache(BaseToolCache):
    """
    Redis 分布式缓存。

    用法：
        cache = RedisToolCache(redis_url="redis://localhost:6379/0")
        cache.get("get_weather", {"city": "深圳"})

    特性：
      - 多进程/多实例共享同一份缓存
      - TTL 交给 Redis 原生 EXPIRE 管理，不自己算过期时间
      - 容量淘汰交给 Redis maxmemory-policy（建议 allkeys-lru）
      - 连接失败自动降级：get 返回 None，set 静默跳过，不抛异常
      - 用 SCAN 迭代 key（不用 KEYS，避免阻塞 Redis）
    """

    def __init__(
        self,
        redis_url: str,
        key_prefix: str = "tool_cache",
        socket_timeout: float = 2.0,
        socket_connect_timeout: float = 2.0,
    ):
        """
        Args:
            redis_url: Redis 连接地址，如 redis://localhost:6379/0
            key_prefix: key 前缀，格式为 {prefix}:{tool_name}:{hash}
            socket_timeout: 读写超时（秒），防止 Redis 慢拖垮 Agent 主流程
            socket_connect_timeout: 连接超时（秒）
        """
        import redis as redis_lib

        self._redis_lib = redis_lib
        self._prefix = key_prefix.rstrip(":")
        self._redis = redis_lib.Redis.from_url(
            redis_url,
            socket_timeout=socket_timeout,
            socket_connect_timeout=socket_connect_timeout,
            decode_responses=True,   # 自动把 bytes 解码成 str，缓存值都是文本
            health_check_interval=30,  # 每30秒自动健康检查，及时发现断连
        )

    def _full_key(self, tool_name: str, args: dict) -> str:
        """构造完整的 Redis key：{prefix}:{tool_name}:{md5_hash}"""
        return f"{self._prefix}:{_make_key(tool_name, args)}"

    def ping(self) -> bool:
        """
        检测 Redis 连接是否正常。启动时由工厂调用，连不上则降级为内存缓存。
        """
        return self._redis.ping()

    def get(self, tool_name: str, args: dict) -> Optional[str]:
        key = self._full_key(tool_name, args)
        try:
            result = self._redis.get(key)
        except self._redis_lib.exceptions.RedisError as e:
            # Redis 不可用时降级为未命中，不影响 Agent 主流程
            logger.warning(f"[缓存] Redis 读取失败，降级为未命中: {e}")
            return None

        if result is None:
            return None

        # 查询剩余 TTL 用于日志展示（-1=永不过期，-2=key不存在）
        try:
            ttl = self._redis.ttl(key)
            remaining = f"，剩余 {ttl} 秒" if ttl and ttl > 0 else ""
        except self._redis_lib.exceptions.RedisError:
            remaining = ""

        logger.info(f"[缓存] 命中 Redis {tool_name}{_format_args(args)}{remaining}")
        return result

    def set(self, tool_name: str, args: dict, result: str):
        ttl = self.get_ttl(tool_name)
        if ttl <= 0:
            return  # 该工具不缓存

        key = self._full_key(tool_name, args)
        try:
            # SET key value EX ttl：写入并设置过期时间，原子操作
            self._redis.set(key, result, ex=ttl)
            logger.info(f"[缓存] 已写入 Redis {tool_name}{_format_args(args)}，有效期 {ttl} 秒")
        except self._redis_lib.exceptions.RedisError as e:
            # 写入失败不影响 Agent，只是这次没缓存上
            logger.warning(f"[缓存] Redis 写入失败，跳过: {e}")

    def clear(self):
        """
        清空本前缀下的所有缓存。
        用 SCAN 迭代删除（不用 KEYS *，会阻塞 Redis）；
        不用 FLUSHDB（会删光整个库的其他业务 key）。
        """
        deleted = 0
        try:
            for key in self._redis.scan_iter(match=f"{self._prefix}:*", count=100):
                self._redis.delete(key)
                deleted += 1
            logger.info(f"[缓存] 已清空 Redis 缓存 {deleted} 条（前缀 {self._prefix}:*）")
        except self._redis_lib.exceptions.RedisError as e:
            logger.warning(f"[缓存] Redis 清空失败: {e}")

    def stats(self) -> dict:
        """
        统计缓存信息。用 SCAN 非阻塞迭代。
        注意：key 数量极大时 SCAN 仍有开销，此方法仅用于调试。
        """
        total = 0
        tools = set()
        try:
            for key in self._redis.scan_iter(match=f"{self._prefix}:*", count=100):
                total += 1
                # key 格式：prefix:tool_name:hash，取 tool_name 部分
                parts = key.split(":")
                if len(parts) >= 3:
                    tools.add(parts[1])
        except self._redis_lib.exceptions.RedisError as e:
            logger.warning(f"[缓存] Redis 统计失败: {e}")
            return {"backend": "redis", "error": str(e)}

        return {
            "backend": "redis",
            "total_entries": total,
            "max_size": "redis_maxmemory_policy",
            "cached_tools": list(tools),
        }


# ============================================================
# 工厂函数：根据配置创建缓存实例
# ============================================================
def create_tool_cache() -> Optional[BaseToolCache]:
    """
    根据配置创建工具缓存实例。

    选择逻辑：
      1. TOOL_CACHE_ENABLED=false → 返回 None（不缓存）
      2. CACHE_BACKEND=redis 且 REDIS_URL 非空 → 尝试连接 Redis
         - 连接成功 → RedisToolCache
         - 连接失败 → 降级 MemoryToolCache（记 warning）
      3. 其他情况 → MemoryToolCache

    Returns:
        缓存实例，或 None（缓存关闭时）
    """
    from app.core.config import settings

    if not settings.tool_cache_enabled:
        logger.info("[缓存] 工具缓存已关闭（TOOL_CACHE_ENABLED=false）")
        return None

    backend = settings.cache_backend.lower().strip()

    if backend == "redis" and settings.redis_url:
        try:
            cache = RedisToolCache(
                redis_url=settings.redis_url,
                key_prefix=settings.redis_key_prefix,
                socket_timeout=settings.redis_socket_timeout,
                socket_connect_timeout=settings.redis_socket_connect_timeout,
            )
            cache.ping()  # 启动时探活，连不上立即降级
            logger.info(f"[缓存] 使用 Redis 后端：{settings.redis_url}")
            return cache
        except Exception as e:
            logger.warning(
                f"[缓存] Redis 连接失败（{e}），降级为内存缓存。"
                f"请检查 Redis 是否启动、REDIS_URL 是否正确"
            )
            return MemoryToolCache()

    if backend == "redis" and not settings.redis_url:
        logger.warning("[缓存] CACHE_BACKEND=redis 但 REDIS_URL 为空，降级为内存缓存")

    logger.info("[缓存] 使用内存后端（进程内字典）")
    return MemoryToolCache()
