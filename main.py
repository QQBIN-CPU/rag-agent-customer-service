"""
智扫通智能客服 - FastAPI 应用入口

启动方式：
    uvicorn main:app --reload --host 0.0.0.0 --port 8000

启动时自动：
  1. 初始化数据库（建表）
  2. 注册路由
  3. 注册全局异常处理器
  4. 配置 CORS
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.exceptions import register_exception_handlers
from app.db.session import init_db, dispose_db
from app.utils.logger_handler import logger


# ============================================================
# 应用生命周期（启动 / 关闭）
# ============================================================
@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    应用生命周期管理。

    启动时：初始化数据库（建表）
    关闭时：关闭数据库连接池
    """
    logger.info("=" * 60)
    logger.info(f"🚀 {settings.app_name} 启动中...")
    logger.info(f"环境: {settings.app_env} | 调试模式: {settings.debug}")
    logger.info("=" * 60)

    # 1. 初始化数据库（建表）
    await init_db()

    logger.info("=" * 60)
    logger.info(f"✅ {settings.app_name} 启动完成")
    logger.info(f"📖 API文档: http://localhost:8000/docs")
    logger.info("=" * 60)

    yield  # 应用运行中...

    # 关闭时清理
    logger.info("=" * 60)
    logger.info(f"👋 {settings.app_name} 关闭中...")
    await dispose_db()
    logger.info("✅ 关闭完成")
    logger.info("=" * 60)


# ============================================================
# 创建 FastAPI 应用
# ============================================================
app = FastAPI(
    title=settings.app_name,
    description="基于 RAG 与 Agent 的扫地机器人智能客服系统",
    version="1.0.0",
    lifespan=lifespan,
)

# ============================================================
# 中间件
# ============================================================
# CORS 跨域配置
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ============================================================
# 注册全局异常处理器
# ============================================================
register_exception_handlers(app)


# ============================================================
# 注册路由
# ============================================================
from app.api.router import api_router  # noqa: E402

app.include_router(api_router, prefix=settings.api_prefix)


# ============================================================
# 健康检查接口
# ============================================================
@app.get("/health", tags=["系统"], summary="健康检查")
async def health_check():
    """健康检查接口，用于负载均衡和监控探活。"""
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": "1.0.0",
        "env": settings.app_env,
    }


@app.get("/", tags=["系统"], summary="根路径")
async def root():
    """根路径重定向到API文档。"""
    return {
        "message": f"欢迎使用 {settings.app_name}",
        "docs": "/docs",
        "health": "/health",
    }
