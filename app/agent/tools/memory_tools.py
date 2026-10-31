"""
记忆相关工具
============
提供 save_memory 工具，让 Agent 在对话中主动保存用户信息。

user_id 的传递方式：
  用 contextvars 在 execute_stream 中设置当前用户ID，
  save_memory 工具自动读取，不需要模型传入 user_id。
  这样模型只需要关心"存什么"，不需要关心"是谁的"。
"""
import contextvars

from langchain_core.tools import tool

from app.utils.logger_handler import logger

# current_user_id 可以直接导入（不依赖 services 包）
# memory_service 在函数内部延迟导入，避免 services/__init__.py 触发循环依赖

# 当前用户ID（由 react_agent.py 在 execute_stream 中设置）
# ContextVar 是 Python 标准库提供的上下文变量，在异步/多线程环境中安全隔离
current_user_id: contextvars.ContextVar[str] = contextvars.ContextVar(
    "current_user_id", default="unknown"
)
# 在你项目里，`iterate_in_threadpool` 把同步的 Agent 生成器丢到线程池跑，防止阻塞事件循环；但因为 async 的 await 可能让代码在不同线程间切换，
# ContextVar 的 `set` 和 `reset` 可能不在同一个线程的 Context 里，导致 reset 报错 —— 所以用 try/except 吞掉，并且每次入口都重新 set 来覆盖残留值。

@tool
def save_memory(memory_type: str, content: str, importance: int = 3) -> str:
    """
    保存用户相关的长期记忆。当用户提到个人信息、偏好、设备型号、使用习惯、反馈问题等值得记住的内容时调用。

    Args:
        memory_type: 记忆类型，只能是 "profile"（用户画像：城市、型号、户型、宠物等长期信息）或 "fact"（事实：反馈过的问题、偏好、咨询记录等）
        content: 要记住的内容，用简洁的自然语言描述，如"用户住在深圳，家里有两只猫"
        importance: 重要性1-5，画像类填5，重要偏好填4，一般事实填3，次要信息填2

    Returns:
        保存结果提示
    """
    user_id = current_user_id.get()

    if user_id == "unknown":
        logger.warning("[save_memory] 当前没有用户ID，跳过保存")
        return "保存失败：无法识别用户"

    # 参数校验
    if memory_type not in ("profile", "fact"):
        return f"保存失败：memory_type 只能是 profile 或 fact，收到的是 {memory_type}"

    if not content or len(content.strip()) < 2:
        return "保存失败：记忆内容不能为空"

    importance = max(1, min(5, importance))  # 钳制在1-5

    # 延迟导入，避免循环依赖
    from app.services.memory_service import memory_service

    try:
        mem_id = memory_service.save_memory(
            user_id=user_id,
            memory_type=memory_type,
            content=content.strip(),
            importance=importance,
        )
        logger.info(f"[save_memory] 用户{user_id}保存记忆: [{memory_type}] {content[:50]}")
        return f"记忆已保存（ID:{mem_id}）：{content}"
    except Exception as e:
        logger.error(f"[save_memory] 保存失败: {e}")
        return f"保存失败：{str(e)}"
