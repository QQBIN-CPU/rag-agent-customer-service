"""
Agent 中间件（6钩子分层架构 + Reflection 反思 + Tool Cache 缓存）
================================================================
按执行顺序排列，每个钩子只做一件事（单一职责原则）：

  ① before_agent   → Agent启动：初始化进度追踪器、记录开始时间
  ② before_model   → 模型调用前：开启新批次、打印当前进度
  ③ dynamic_prompt → 动态提示词：普通模式 ↔ 报告模式切换
  ④ 调用大模型
  ⑤ after_model    → 模型调用后：统计token、校验输出有效性
  ⑥ wrap_tool_call → 工具执行：缓存查询→工具日志→反思重试→写缓存→进度记录
  ⑦ after_agent    → Agent结束：统计总耗时、生成执行摘要

⑥ 中的缓存（Tool Cache）机制：
  工具执行前先查内存缓存，相同参数且未过期则直接返回，不调外部API。
  缓存开关由 config.py 的 tool_cache_enabled 控制。

⑥ 中的反思（Reflection）机制：
  工具执行成功后，如果该工具在反思名单中，调用大模型评估结果质量：
    - continue：结果有效，继续下一步
    - retry：结果无效，用修正后的参数重试一次（如换月份/换城市）
    - skip：结果不可用，跳过此步骤

并行调用说明：
  before_model 中调用 tracker.start_new_batch() 开启新批次，
  同一轮模型调用触发的多个工具共享同一个批次号，摘要中可看出哪些是并行的。

计划传递说明：
  计划不再通过本文件的钩子拼接，而是在 react_agent.py 中作为 SystemMessage
  一次性注入到 messages 里。本文件的钩子只负责「观测」和「模式切换」。
"""
import time
from typing import Callable

from langchain.agents import AgentState
from langchain.agents.middleware import (
    wrap_tool_call, before_model, dynamic_prompt, after_model,
    before_agent, after_agent, ModelRequest,
)
from langchain.tools.tool_node import ToolCallRequest
from langchain_core.messages import ToolMessage, AIMessage
from langgraph.runtime import Runtime
from langgraph.types import Command

from app.utils.prompt_loader import load_system_prompts, load_report_prompts
from app.utils.logger_handler import logger
from app.agent.progress_tracker import ProgressTracker
from app.agent.reflection import reflect_on_tool_result, TOOLS_NEED_REFLECTION
from app.agent.tool_cache import create_tool_cache
from app.agent.tools.memory_tools import current_user_id

# 全局工具缓存实例（整个应用共享一份缓存）
# 通过工厂函数根据 CACHE_BACKEND 配置自动选择内存或 Redis 后端
# Redis 连不上时自动降级为内存缓存
_tool_cache = create_tool_cache()


# ============================================================================
# ① before_agent：Agent 启动钩子（整个会话只触发一次）
# ============================================================================
@before_agent
def on_agent_start(state: AgentState, runtime: Runtime):
    """
    Agent 会话开始时触发。
    职责：初始化进度追踪器、记录开始时间、打印会话开始信息。
    """
    # 从 context 取计划（react_agent.py 在执行前已经放进去了）
    plan = runtime.context.get("plan", [])

    # 创建进度追踪器，存到 context 里，后续钩子都能用
    tracker = ProgressTracker(plan=plan)
    tracker.start()
    runtime.context["tracker"] = tracker

    # 打印会话开始信息
    # 找最后一条用户消息（可能包含历史消息，最后一条才是当前问题）
    user_query = "未知"
    for msg in reversed(state["messages"]):
        if msg.type in ("human", "user"):
            user_query = msg.content
            break
    logger.info("=" * 60)
    logger.info(f"🚀 Agent 会话开始")
    logger.info(f"用户问题：{user_query}")
    logger.info(f"计划步数：{len(plan)}")
    logger.info("=" * 60)

    return None  # 不修改 state


# ============================================================================
# ② before_model：模型调用前钩子（每轮模型调用前触发）
# ============================================================================
@before_model
def log_before_model(state: AgentState, runtime: Runtime):
    """
    模型调用前触发。
    职责：打印当前进度、校验消息是否过长。
    不修改提示词（那是 dynamic_prompt 的事）。
    """
    tracker = runtime.context.get("tracker")

    # 开始新的工具调用批次（同一批次的工具是并行执行的）
    if tracker:
        tracker.start_new_batch()

    # 打印进度
    if tracker:
        logger.info(f"[进度] {tracker.current_status()}")
        next_desc = tracker.next_step_desc()
        if next_desc:
            logger.info(f"[下一步] {next_desc}")

    # 打印消息数量
    msg_count = len(state["messages"])
    logger.info(f"[模型] 即将调用，当前 {msg_count} 条消息")

    # 调试：打印最后一条消息
    if state["messages"]:
        last = state["messages"][-1]
        logger.debug(f"[模型] 最后一条消息: {type(last).__name__} | {str(last.content)[:80]}")

    return None


# ============================================================================
# ③ dynamic_prompt：动态提示词钩子（每轮模型调用前触发，在 before_model 之后）
# ============================================================================
@dynamic_prompt
def report_prompt_switch(request: ModelRequest):
    """
    动态系统提示词。
    职责：只负责「普通客服模式 ↔ 报告生成模式」切换。
    不再处理计划拼接（计划已作为 SystemMessage 注入到 messages）。
    """
    is_report = request.runtime.context.get("report", False)
    if is_report:
        logger.info("[提示词] 切换为报告生成模式")
        return load_report_prompts()
    return load_system_prompts()


# ============================================================================
# ⑤ after_model：模型调用后钩子（每轮模型调用后触发）
# ============================================================================
@after_model
def on_after_model(state: AgentState, runtime: Runtime):
    """
    模型返回后触发。
    职责：统计token消耗、校验模型输出是否有效。
    通过 state['messages'][-1] 拿到模型刚输出的消息。
    """
    tracker = runtime.context.get("tracker")

    # 拿到模型刚输出的消息（最后一条）
    if not state["messages"]:
        return None
    last_msg = state["messages"][-1]

    # 判断模型这轮是输出了文本还是工具调用
    if isinstance(last_msg, AIMessage):
        has_content = bool(last_msg.content)
        has_tool_calls = bool(last_msg.tool_calls)
        if has_tool_calls:
            tool_names = [tc["name"] for tc in last_msg.tool_calls]
            logger.info(f"[模型] 返回工具调用：{tool_names}")
        elif has_content:
            logger.info(f"[模型] 返回文本回答（{len(last_msg.content)}字）")
        else:
            logger.warning("[模型] 输出为空（无文本也无工具调用），可能需要重试")

        # 统计 token 消耗（如果模型返回了 usage_metadata）
        if tracker:
            usage = getattr(last_msg, "usage_metadata", None)
            if usage:
                total_tokens = usage.get("total_tokens", 0)
                tracker.add_tokens(total_tokens)
                logger.info(f"[模型] 本轮token消耗: {total_tokens}（累计: {tracker.total_tokens}）")
            else:
                logger.debug("[模型] 模型未返回usage_metadata，无法统计token")

    return None


# ============================================================================
# ⑥ wrap_tool_call：工具调用环绕钩子（每次工具调用时触发）
# ============================================================================
@wrap_tool_call
def monitor_tool(
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], ToolMessage | Command],
) -> ToolMessage | Command:
    """
    工具执行环绕钩子。
    职责：工具调用日志、缓存查询、异常捕获、进度记录、【反思+重试】。

    执行流程：
      1. 查缓存 → 命中则直接返回（不调外部API）
      2. 未命中 → 执行工具
      3. 工具成功后，判断是否需要反思（只对特定工具）
      4. 需要反思 → 调用大模型评估结果质量
      5. 反思说 retry → 修改参数，重新执行工具（最多重试1次）
      6. 结果写入缓存
      7. 记录最终结果到 tracker（含反思信息）
    """
    tool_name = request.tool_call['name']
    tool_args = request.tool_call['args']
    tracker = request.runtime.context.get("tracker")

    logger.info(f"[工具] 开始执行：{tool_name}")
    logger.info(f"[工具] 传入参数：{tool_args}")

    start_time = time.time()

    # 从 runtime context 获取 user_id，设置到当前线程的 ContextVar。
    # iterate_in_threadpool 在线程池中执行生成器时，每次 next() 可能在不同线程，
    # 导致 execute_stream 中设置的 ContextVar 不传播到工具执行线程。
    # 中间件与工具在同一线程同步执行，在这里设置可保证 save_memory 等工具读到。
    # （无需 reset：每次工具调用开始都会重新 set，线程复用时自动覆盖）
    _ctx_uid = request.runtime.context.get("user_id")
    if _ctx_uid is not None:
        current_user_id.set(str(_ctx_uid))

    # ---- 特殊处理：get_user_id 直接从 runtime context 返回真实用户ID ----
    if tool_name == "get_user_id":
        if _ctx_uid is not None:
            uid = str(_ctx_uid)
            duration = time.time() - start_time
            logger.info(f"[工具] get_user_id 从 context 获取用户ID: {uid}（耗时 {duration:.4f}s）")
            if tracker:
                tracker.record_tool_call(
                    tool_name=tool_name, tool_args=tool_args,
                    result=uid, duration=duration, success=True,
                )
            return ToolMessage(
                content=uid,
                tool_call_id=request.tool_call.get("id", ""),
                name=tool_name,
            )

    # ---- 第0步：查缓存 ----
    # 相同参数的工具调用短时间内不重复请求外部API
    if _tool_cache and _tool_cache.is_cacheable(tool_name):
        cached_result = _tool_cache.get(tool_name, tool_args)
        if cached_result is not None:
            duration = time.time() - start_time
            logger.info(f"[工具] {tool_name} 缓存命中，跳过API调用（耗时 {duration:.4f}s）")

            # 构造 ToolMessage 返回（框架需要 ToolMessage 格式）
            cached_msg = ToolMessage(
                content=cached_result,
                tool_call_id=request.tool_call.get("id", ""),
                name=tool_name,
            )

            # 记录到 tracker（标记为缓存命中）
            if tracker:
                tracker.record_tool_call(
                    tool_name=tool_name,
                    tool_args=tool_args,
                    result=cached_result,
                    duration=duration,
                    success=True,
                    cached=True,
                )
            return cached_msg

    try:
        # ---- 第一次执行工具 ----
        result = handler(request)
        duration = time.time() - start_time
        logger.info(f"[工具] {tool_name} 执行成功（耗时 {duration:.2f}s）")

        # 特殊逻辑：fill_context_for_report 调用后切换报告模式
        if tool_name == "fill_context_for_report":
            request.runtime.context["report"] = True
            logger.info("[工具] 检测到 fill_context_for_report，已切换为报告模式")

        # 取结果文本（result 可能是 ToolMessage 对象）
        result_content = result.content if hasattr(result, "content") else str(result)

        # ---- Reflection 反思：评估工具结果质量 ----
        reflection_info = None
        if tool_name in TOOLS_NEED_REFLECTION:
            logger.info(f"[反思] 正在评估 {tool_name} 的返回结果...")

            # 构造任务背景（用户问题+计划），帮助反思模型判断结果是否相关
            task_context = _build_task_context(request)

            # 调用反思模型
            reflection = reflect_on_tool_result(
                tool_name=tool_name,
                tool_args=tool_args,
                tool_result=result_content,
                task_context=task_context,
            )

            # 记录反思信息（用于最终摘要）
            reflection_info = {
                "quality": reflection.quality,
                "reason": reflection.reason,
                "action": reflection.action,
            }

            # 根据反思决策行动
            if reflection.quality == "good":
                logger.info(f"[反思] ✅ 结果有效 - {reflection.reason}")

            elif reflection.should_retry:
                # 反思说要重试：用新参数重新执行工具
                logger.info(f"[反思] ⚠️ 结果无效，建议重试 - {reflection.reason}")
                logger.info(f"[反思] 新参数：{reflection.new_args}")

                # 修改 request 中的参数
                request.tool_call['args'] = reflection.new_args

                # 重新执行工具（这是唯一的重试机会）
                retry_start = time.time()
                try:
                    result = handler(request)
                    retry_duration = time.time() - retry_start
                    duration += retry_duration  # 总耗时包含重试
                    logger.info(f"[反思] 重试执行成功（耗时 {retry_duration:.2f}s）")
                    result_content = result.content if hasattr(result, "content") else str(result)
                    reflection_info["action"] = "retry_success"
                except Exception as retry_err:
                    logger.error(f"[反思] 重试也失败了：{retry_err}")
                    reflection_info["action"] = "retry_failed"
                    reflection_info["reason"] += f"；重试失败: {retry_err}"

            elif reflection.should_skip:
                # 反思说跳过：在结果前加标记，让模型知道这个结果不可用
                logger.info(f"[反思] ⏭️ 结果不可用，跳过 - {reflection.reason}")
                if hasattr(result, "content"):
                    result.content = f"[反思提示：该工具结果不可用 - {reflection.reason}]\n{result_content}"
                    result_content = result.content

        # ---- 写入缓存（只缓存反思通过或不需要反思的成功结果）----
        if _tool_cache and _tool_cache.is_cacheable(tool_name):
            # 反思判定为 bad 且 skip/retry_failed 的结果不缓存
            should_cache = True
            if reflection_info and reflection_info.get("quality") == "bad":
                if reflection_info.get("action") in ("skip", "retry_failed"):
                    should_cache = False
            if should_cache:
                _tool_cache.set(tool_name, tool_args, result_content)

        # ---- 记录到进度追踪器 ----
        if tracker:
            tracker.record_tool_call(
                tool_name=tool_name,
                tool_args=tool_args,
                result=result_content,
                duration=duration,
                success=True,
                reflection=reflection_info,
            )

        return result

    except Exception as e:
        duration = time.time() - start_time
        logger.error(f"[工具] {tool_name} 执行失败（耗时 {duration:.2f}s），原因：{str(e)}")

        # 记录失败的工具调用
        if tracker:
            tracker.record_tool_call(
                tool_name=tool_name,
                tool_args=tool_args,
                result=f"ERROR: {str(e)}",
                duration=duration,
                success=False,
            )

        raise e  # 重新抛出，让框架处理


def _build_task_context(request: ToolCallRequest) -> str:
    """
    从 request 中提取任务背景信息，给反思模型用。
    包含用户的原始问题和任务计划。
    """
    context_parts = []

    # 从 state 的 messages 里找用户问题
    state = request.state
    if isinstance(state, dict) and "messages" in state:
        for msg in state["messages"]:
            if msg.type in ("human", "user"):
                context_parts.append(f"用户问题：{msg.content[:200]}")
                break

    # 从 runtime.context 里找计划
    plan = request.runtime.context.get("plan", [])
    if plan:
        plan_text = "；".join(
            f"步骤{p.get('step', '?')}:{p.get('desc', '')}"
            for p in plan[:5]  # 最多取前5步，避免太长
        )
        context_parts.append(f"任务计划：{plan_text}")

    return "\n".join(context_parts) if context_parts else "无额外背景信息"


# ============================================================================
# ⑦ after_agent：Agent 结束钩子（整个会话只触发一次）
# ============================================================================
@after_agent
def on_agent_end(state: AgentState, runtime: Runtime):
    """
    Agent 会话结束时触发。
    职责：记录结束时间、打印执行摘要。
    """
    tracker = runtime.context.get("tracker")

    if tracker:
        tracker.finish()
        logger.info("=" * 60)
        logger.info(f"🏁 Agent 会话结束")
        logger.info(tracker.summary())
        logger.info("=" * 60)
    else:
        logger.info("🏁 Agent 会话结束（无进度追踪器）")

    return None
