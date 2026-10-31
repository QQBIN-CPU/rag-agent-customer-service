"""
API 路由汇总

将各业务模块的路由注册到一个总路由器上，在 main.py 中统一 include。
"""
from fastapi import APIRouter

# 总路由器
api_router = APIRouter()

# 导入各业务路由
from app.api.auth import router as auth_router
from app.api.chat import router as chat_router

# 注册路由
api_router.include_router(auth_router)
api_router.include_router(chat_router)
