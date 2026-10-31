"""
统一响应格式

所有 API 接口返回统一的 JSON 结构：
  {
    "code": 0,           // 0=成功，非0=错误码
    "message": "success", // 提示信息
    "data": {...}         // 业务数据
  }

分页响应在 data 中包含：
  {
    "items": [...],
    "total": 100,
    "page": 1,
    "page_size": 20,
    "total_pages": 5
  }
"""
from typing import Any, List, Optional

from fastapi.responses import JSONResponse


def make_response(
    data: Any = None,
    message: str = "success",
    code: int = 0,
) -> dict:
    """
    构造统一响应。

    Args:
        data: 业务数据
        message: 提示信息
        code: 状态码（0=成功，非0=错误）

    Returns:
        统一格式的字典，FastAPI 会自动序列化为 JSON
    """
    return {"code": code, "message": message, "data": data}


def make_page_response(
    items: List[Any],
    total: int,
    page: int,
    page_size: int,
) -> dict:
    """
    构造分页响应。

    Args:
        items: 当前页数据列表
        total: 总记录数
        page: 当前页码（从1开始）
        page_size: 每页条数

    Returns:
        统一格式的分页响应
    """
    total_pages = (total + page_size - 1) // page_size if page_size > 0 else 0
    return make_response({
        "items": items,
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": total_pages,
    })


def error_response(
    message: str = "请求失败",
    code: int = 400,
    status_code: int = 400,
) -> JSONResponse:
    """
    构造错误响应（用于异常处理器中返回非200 HTTP状态码）。

    Args:
        message: 错误信息
        code: 业务错误码
        status_code: HTTP 状态码

    Returns:
        JSONResponse 对象
    """
    return JSONResponse(
        status_code=status_code,
        content=make_response(data=None, message=message, code=code),
    )
