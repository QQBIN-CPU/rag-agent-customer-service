"""
全局异常处理

定义业务异常类 + 全局异常处理器，确保所有错误返回统一格式。
在 main.py 中注册 register_exception_handlers(app) 即可生效。
"""
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.response import make_response, error_response
from app.utils.logger_handler import logger


# ============================================================
# 自定义业务异常
# ============================================================
class BizException(Exception):
    """
    业务异常基类。

    用法：
        raise BizException("用户名已存在", code=1001)
        raise NotFoundException("用户不存在")
        raise UnauthorizedException("登录已过期")
    """

    def __init__(self, message: str = "业务异常", code: int = 400, status_code: int = 400):
        self.message = message
        self.code = code
        self.status_code = status_code
        super().__init__(message)


class NotFoundException(BizException):
    """资源不存在（404）。"""
    def __init__(self, message: str = "资源不存在"):
        super().__init__(message=message, code=404, status_code=404)


class UnauthorizedException(BizException):
    """未授权（401）。"""
    def __init__(self, message: str = "未授权，请先登录"):
        super().__init__(message=message, code=401, status_code=401)


class ForbiddenException(BizException):
    """无权限（403）。"""
    def __init__(self, message: str = "无权限访问"):
        super().__init__(message=message, code=403, status_code=403)


class BadRequestException(BizException):
    """请求参数错误（400）。"""
    def __init__(self, message: str = "请求参数错误"):
        super().__init__(message=message, code=400, status_code=400)


class ConflictException(BizException):
    """资源冲突（409），如用户名重复。"""
    def __init__(self, message: str = "资源冲突"):
        super().__init__(message=message, code=409, status_code=409)


# ============================================================
# 异常处理器注册
# ============================================================
def register_exception_handlers(app: FastAPI) -> None:
    """
    注册所有全局异常处理器到 FastAPI 应用。

    在 main.py 中调用：
        register_exception_handlers(app)
    """

    # ---------- 1. 自定义业务异常 ----------
    @app.exception_handler(BizException)
    async def biz_exception_handler(request: Request, exc: BizException):
        logger.warning(f"[业务异常] {exc.code} - {exc.message} | path={request.url.path}")
        return error_response(
            message=exc.message,
            code=exc.code,
            status_code=exc.status_code,
        )

    # ---------- 2. Starlette HTTP 异常（如 raise HTTPException(status_code=404)） ----------
    @app.exception_handler(StarletteHTTPException)
    async def http_exception_handler(request: Request, exc: StarletteHTTPException):
        # 401/403 等鉴权相关的用警告级别，其他用info
        level = logger.warning if exc.status_code in (401, 403) else logger.info
        level(f"[HTTP异常] {exc.status_code} - {exc.detail} | path={request.url.path}")
        return error_response(
            message=str(exc.detail),
            code=exc.status_code,
            status_code=exc.status_code,
        )

    # ---------- 3. Pydantic 请求参数校验异常 ----------
    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        # 提取校验错误的详细信息，返回给前端方便定位
        errors = []
        for err in exc.errors():
            field = ".".join(str(loc) for loc in err.get("loc", []))
            errors.append(f"{field}: {err.get('msg', '校验失败')}")
        detail = "; ".join(errors) if errors else "请求参数校验失败"
        logger.warning(f"[参数校验异常] {detail} | path={request.url.path}")
        return error_response(
            message=detail,
            code=422,
            status_code=422,
        )

    # ---------- 4. 兜底：所有未捕获的异常 ----------
    @app.exception_handler(Exception)
    async def general_exception_handler(request: Request, exc: Exception):
        # 打印完整堆栈，方便排查
        logger.error(
            f"[未捕获异常] {type(exc).__name__}: {exc} | path={request.url.path}",
            exc_info=True,
        )
        # 生产环境不返回具体错误信息，避免泄露内部细节
        from app.core.config import settings
        if settings.debug:
            msg = f"{type(exc).__name__}: {exc}"
        else:
            msg = "服务器内部错误，请稍后重试"
        return error_response(
            message=msg,
            code=500,
            status_code=500,
        )
