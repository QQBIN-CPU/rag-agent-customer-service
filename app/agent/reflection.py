"""
反思模块（Reflection）。

在工具执行完成后，调用大模型评估工具返回结果的质量：
  - 结果是否有效？
  - 是否需要换参数重试？
  - 还是直接跳过？

这样可以避免 Agent 在工具返回空数据/错误时直接放弃或瞎编答案。

核心函数：reflect_on_tool_result()
返回值：ReflectionResult(quality, reason, action, new_args)
  - quality: "good" 或 "bad"
  - reason: 简短原因说明
  - action: "continue"（继续）、"retry"（重试）、"skip"（跳过）
  - new_args: 重试时的新参数（仅 action="retry" 时有值）
"""
import json
import re
import logging
from dataclasses import dataclass, field
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage

from app.model.factory import chat_model
from app.utils.prompt_loader import load_reflection_prompts

logger = logging.getLogger("agent")


# ============================================================
# 反思结果数据结构
# ============================================================
@dataclass
class ReflectionResult:
    """反思决策结果。"""
    quality: str = "good"          # "good" 或 "bad"
    reason: str = ""               # 原因说明
    action: str = "continue"       # "continue" / "retry" / "skip"
    new_args: dict = field(default_factory=dict)  # 重试时的新参数

    @property
    def should_retry(self) -> bool:
        """是否需要重试工具。"""
        return self.action == "retry"

    @property
    def should_skip(self) -> bool:
        """是否跳过此工具结果。"""
        return self.action == "skip"


# ============================================================
# 需要反思的工具列表
# ============================================================
# 不是所有工具都需要反思。简单工具（如获取用户ID、当前月份）
# 基本不会失败，不需要额外调用模型审查。
# 只有可能返回空数据/错误的工具才需要反思。
TOOLS_NEED_REFLECTION = {
    "fetch_external_data",   # 查使用记录，可能查不到数据
    "query_robot_price",     # 查商品价格，可能找不到商品
    "rag_summarize",         # RAG检索，可能没有相关文档
    "get_weather",           # 天气查询，可能城市名错误
}


# ============================================================
# 核心反思函数
# ============================================================
def reflect_on_tool_result(
    tool_name: str,
    tool_args: dict,
    tool_result: str,
    task_context: str = "",
) -> ReflectionResult:
    """
    调用大模型评估工具执行结果的质量。

    参数：
        tool_name: 工具名称
        tool_args: 工具执行时用的参数
        tool_result: 工具返回的结果文本
        task_context: 当前任务背景（可选，帮助模型判断结果是否相关）

    返回：
        ReflectionResult 反思决策
    """
    # 加载反思提示词模板
    try:
        prompt_template = load_reflection_prompts()
    except Exception as e:
        logger.warning(f"[Reflection] 加载反思提示词失败，默认继续: {e}")
        return ReflectionResult(quality="good", reason="提示词加载失败，默认继续")

    # 截断过长的工具结果，避免超出模型上下文限制
    result_preview = tool_result[:2000] if tool_result else "(空结果)"

    # 用 replace 填充提示词模板（不用 format，因为模板里有JSON花括号）
    prompt = prompt_template.replace("{tool_name}", tool_name)
    prompt = prompt.replace("{tool_args}", json.dumps(tool_args, ensure_ascii=False))
    prompt = prompt.replace("{tool_result}", result_preview)
    prompt = prompt.replace("{task_context}", task_context or "无额外背景信息")

    # 调用大模型做反思
    try:
        response = chat_model.invoke([
            SystemMessage(content="你是一个严谨的工具结果审查员，只输出JSON。"),
            HumanMessage(content=prompt),
        ])
        response_text = response.content.strip()
        logger.debug(f"[Reflection] 模型原始返回: {response_text[:300]}")
    except Exception as e:
        logger.warning(f"[Reflection] 调用模型失败，默认继续: {e}")
        return ReflectionResult(quality="good", reason=f"反思模型调用失败: {e}")

    # 解析模型返回的JSON决策
    return _parse_reflection_response(response_text)


def _parse_reflection_response(text: str) -> ReflectionResult:
    """
    解析反思模型的返回文本，三级容错提取JSON。

    和 planner.py 的解析逻辑类似：
    1. 直接解析整个文本
    2. 从 ```json ... ``` 代码块中提取
    3. 用正则找第一个 { ... } 块
    """
    # 容错级别1：直接解析
    try:
        data = json.loads(text)
        return _build_result(data)
    except json.JSONDecodeError:
        pass

    # 容错级别2：从 markdown 代码块中提取
    code_block_match = re.search(r"```(?:json)?\s*\n?(.*?)\n?```", text, re.DOTALL)
    if code_block_match:
        try:
            data = json.loads(code_block_match.group(1).strip())
            return _build_result(data)
        except json.JSONDecodeError:
            pass

    # 容错级别3：用正则找第一个花括号块
    brace_match = re.search(r"\{.*\}", text, re.DOTALL)
    if brace_match:
        try:
            data = json.loads(brace_match.group(0))
            return _build_result(data)
        except json.JSONDecodeError:
            pass

    # 所有解析都失败，默认继续（不阻塞Agent流程）
    logger.warning(f"[Reflection] 无法解析模型返回，默认继续: {text[:200]}")
    return ReflectionResult(
        quality="good",
        reason="反思结果解析失败，默认继续",
        action="continue",
    )


def _build_result(data: dict) -> ReflectionResult:
    """从解析后的字典构造 ReflectionResult，做字段校验和默认值处理。"""
    quality = str(data.get("quality", "good")).lower()
    if quality not in ("good", "bad"):
        quality = "good"

    action = str(data.get("action", "continue")).lower()
    if action not in ("continue", "retry", "skip"):
        action = "continue"

    reason = str(data.get("reason", ""))[:200]

    new_args = data.get("new_args", {})
    if not isinstance(new_args, dict):
        new_args = {}

    # 安全检查：只有 quality=bad 时才允许 retry/skip
    if quality == "good":
        action = "continue"
        new_args = {}

    return ReflectionResult(
        quality=quality,
        reason=reason,
        action=action,
        new_args=new_args,
    )
