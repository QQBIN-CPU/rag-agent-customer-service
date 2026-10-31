"""
数据库会话管理（异步）

提供：
  - engine：异步数据库引擎（带连接池）
  - AsyncSessionLocal：异步会话工厂
  - init_db()：创建所有表（启动时调用一次）
  - get_db()：FastAPI 依赖注入，每个请求一个会话，自动关闭

使用方式（在路由中）：
    @router.get("/items")
    async def list_items(db: AsyncSession = Depends(get_db)):
        result = await db.execute(select(Item))
        return result.scalars().all()
"""
from typing import AsyncGenerator

from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import settings
from app.db.base import Base
from app.utils.logger_handler import logger

# ============================================================
# 异步引擎
# ============================================================
# create_async_engine 参数说明：
#   - echo：是否打印SQL语句（调试用，生产关闭）
#   - pool_size：连接池常驻连接数（对SQLite无效，MySQL/PostgreSQL生效）
#   - max_overflow：峰值时最多额外创建的连接数
#   - pool_pre_ping：连接前先ping，防止使用已断开的连接（MySQL必开）
#   - pool_recycle：连接回收时间(秒)，防止MySQL 8小时超时断开（MySQL必开）
#   - future：使用SQLAlchemy 2.0风格
#
# 【MySQL 特别注意】
#   MySQL 默认 wait_timeout=28800秒(8小时)，空闲连接超过8小时会被服务端断开。
#   如果不设 pool_recycle，应用拿到一个已断开的连接就会报错
#   (2006, 'MySQL server has gone away')。
#   pool_pre_ping=True 会在每次取连接前先 SELECT 1 探测，断了就自动重连。
#   两个一起开，MySQL 连接稳定性就有保障了。
engine = create_async_engine(
    settings.database_url,
    echo=settings.db_echo,
    pool_size=settings.db_pool_size,
    max_overflow=settings.db_max_overflow,
    pool_pre_ping=settings.db_pool_pre_ping,
    pool_recycle=settings.db_pool_recycle,
    future=True,
)

# ============================================================
# 异步会话工厂
# ============================================================
# async_sessionmaker 是会话工厂，调用它创建一个新的 AsyncSession
# expire_on_commit=False：提交后不使对象过期，避免访问已提交对象属性时重新查询
AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


# ============================================================
# 建表函数
# ============================================================
async def init_db() -> None:
    """
    初始化数据库：创建所有继承了 Base 的表。

    启动时调用一次。如果表已存在则跳过（不会删除已有数据）。

    注意：
      - 这是"创建表"，不是"迁移"。新增字段不会自动更新已有表。
      - 生产环境建议用 Alembic 做数据库迁移。
      - 开发阶段用 init_db() 足够方便。
    """
    # 必须先导入所有模型，确保它们注册到 Base.metadata 中
    # 这里导入 app.models 包，其 __init__.py 会导出所有模型
    import app.models  # noqa: F401

    logger.info(f"[数据库] 开始初始化，连接地址: {settings.database_url}")
    async with engine.begin() as conn:
        # create_all 会创建所有不存在的表，已存在的表不受影响
        await conn.run_sync(Base.metadata.create_all)
    table_count = len(Base.metadata.tables)
    logger.info(f"[数据库] 初始化完成，共 {table_count} 张表")
    for table_name in sorted(Base.metadata.tables.keys()):
        logger.info(f"  - {table_name}")


# ============================================================
# FastAPI 依赖注入
# ============================================================
async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """
    FastAPI 依赖注入：获取数据库会话。

    每个请求创建一个新的会话，请求结束后自动关闭。
    使用方式：
        async def my_route(db: AsyncSession = Depends(get_db)):
            ...

    Yields:
        AsyncSession: 异步数据库会话
    """
    async with AsyncSessionLocal() as session:
        try:
            yield session
        except Exception:
            # 发生异常时回滚，防止脏数据
            await session.rollback()
            raise
        # 正常结束时会话自动关闭（async with 上下文管理）


async def dispose_db() -> None:
    """
    关闭数据库连接池（应用关闭时调用）。
    """
    logger.info("[数据库] 关闭连接池")
    await engine.dispose()
