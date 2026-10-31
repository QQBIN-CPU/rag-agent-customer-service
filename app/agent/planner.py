"""
任务规划器（Planner）
====================
Plan-and-Execute 架构的规划阶段。
在 Agent 正式执行前，先调用大模型把用户问题拆解成有序的任务步骤清单。

核心改进：工具列表不再手写在提示词里，而是自动从工具对象中提取，
保证规划器知道的工具和 Agent 实际注册的工具永远一致。

工作流程：
1. 从工具对象列表自动提取「工具名+描述+参数」，生成文字列表
2. 把工具列表和用户问题填进规划提示词模板
3. 调用大模型（不经过工具循环，直接 invoke）
4. 从模型输出中解析 JSON 格式的任务清单
5. 返回计划列表，供执行阶段使用和展示给用户
"""
import json
import re
from typing import List, Dict, Any

from app.model.factory import chat_model
from app.utils.prompt_loader import load_plan_prompts
from app.utils.logger_handler import logger


def build_tool_list_text(tools: List[Any]) -> str:
    """
    从工具对象列表自动生成文字描述，拼接到规划提示词中。
    这样规划器知道的工具和 Agent 实际注册的工具永远一致，不需要手动维护两份。

    Args:
        tools: LangChain @tool 装饰的工具对象列表

    Returns:
        格式化的工具列表文本，每行一个工具
    """
    lines = []
    for idx, tool in enumerate(tools, start=1):
        # 从工具对象提取信息（LangChain Tool 对象的标准属性）
        name = getattr(tool, "name", "unknown")
        description = getattr(tool, "description", "")
        args_dict = getattr(tool, "args", {})

        # 提取参数名列表
        arg_names = list(args_dict.keys()) if isinstance(args_dict, dict) else []

        # 生成参数说明文字
        if arg_names:
            args_text = f"（参数：{', '.join(arg_names)}）"
        else:
            args_text = "（无入参）"

        # 描述太长就截断，避免提示词过长
        desc_text = description.strip()
        if len(desc_text) > 80:
            desc_text = desc_text[:77] + "..."

        lines.append(f"{idx}. {name}：{desc_text}{args_text}")

    return "\n".join(lines)


def plan_task(query: str, tools: List[Any] = None) -> List[Dict]:
    """
    对用户问题进行任务规划，返回步骤清单。

    Args:
        query: 用户的原始问题
        tools: Agent 注册的工具对象列表，用于自动生成工具说明。
               如果不传，则提示词中工具列表部分为空（不推荐）。

    Returns:
        任务步骤列表，每个元素是字典：
        {"step": 1, "desc": "步骤描述", "tool": "工具名或null"}
        如果解析失败，返回一个默认的单步计划。
    """
    logger.info(f"[Planner] 开始规划任务：{query}")

    # 1. 自动生成工具列表文字（如果传了tools的话）
    if tools:
        tool_list_text = build_tool_list_text(tools)
        logger.info(f"[Planner] 自动提取 {len(tools)} 个工具的信息")
    else:
        tool_list_text = "（未提供工具列表）"
        logger.warning("[Planner] 未传入工具列表，规划器不知道可用工具")

    # 2. 构造规划提示词
    # 用 replace 而不是 format，因为模板里有 JSON 示例包含 {}
    prompt = load_plan_prompts()
    prompt = prompt.replace("{tool_list}", tool_list_text)
    prompt = prompt.replace("{query}", query)

    # 3. 直接调用大模型（不经过Agent工具循环，这是纯文本生成）
    response = chat_model.invoke(prompt)
    raw_content = response.content.strip()
    logger.debug(f"[Planner] 模型原始输出：{raw_content}")

    # 4. 解析JSON计划
    plan = _parse_plan(raw_content)

    # 5. 解析失败时的降级：给一个默认计划
    if not plan:
        logger.warning("[Planner] 计划解析失败，使用默认单步计划")
        plan = [{"step": 1, "desc": "直接回答用户问题", "tool": None}]

    logger.info(f"[Planner] 规划完成，共 {len(plan)} 步")
    for step in plan:
        tool_str = f" [{step['tool']}]" if step.get("tool") else ""
        logger.info(f"  步骤{step['step']}: {step['desc']}{tool_str}")

    return plan


def _parse_plan(content: str) -> List[Dict]:
    """
    从模型输出中解析 JSON 任务清单。
    模型可能输出纯JSON，也可能在JSON前后加了说明文字，所以用正则提取。

    Args:
        content: 模型的原始输出文本

    Returns:
        解析成功返回步骤列表，失败返回空列表
    """
    # 尝试1：直接解析整个文本为JSON
    try:
        plan = json.loads(content)
        if isinstance(plan, list) and len(plan) > 0:
            return _normalize_plan(plan)
    except json.JSONDecodeError:
        pass

    # 尝试2：用正则提取第一个 JSON 数组（处理模型在JSON前后加了文字的情况）
    match = re.search(r'\[.*\]', content, re.DOTALL)
    if match:
        try:
            plan = json.loads(match.group())
            if isinstance(plan, list) and len(plan) > 0:
                return _normalize_plan(plan)
        except json.JSONDecodeError:
            pass

    # 尝试3：逐行找JSON（模型可能把JSON拆成多行输出）
    lines = content.strip().split('\n')
    for i in range(len(lines)):
        for j in range(len(lines), i, -1):
            candidate = '\n'.join(lines[i:j])
            try:
                plan = json.loads(candidate)
                if isinstance(plan, list) and len(plan) > 0:
                    return _normalize_plan(plan)
            except json.JSONDecodeError:
                continue

    return []


def _normalize_plan(plan: List[Dict]) -> List[Dict]:
    """
    规范化计划列表，确保每个步骤都有 step、desc、tool、parallel_group 字段。
    同时重新编号 step，确保从1开始连续。

    parallel_group（并行分组）：
      - 组号相同的步骤互不依赖，可以同时执行
      - 组号小的先执行，组号大的后执行
      - 如果模型没返回这个字段，默认每步独立一组（串行）

    Args:
        plan: 原始计划列表

    Returns:
        规范化后的计划列表
    """
    normalized = []
    for idx, item in enumerate(plan, start=1):
        if not isinstance(item, dict):
            continue

        # 解析 parallel_group：模型可能返回 group/batch/parallel 等不同字段名
        # 统一成 parallel_group，默认值等于步骤号（即每步独立一组，串行）
        pg = item.get("parallel_group", item.get("group", item.get("batch", idx)))
        try:
            pg = int(pg)
        except (TypeError, ValueError):
            pg = idx

        normalized.append({
            "step": idx,
            "desc": str(item.get("desc", item.get("description", "未命名步骤"))),
            "tool": item.get("tool") if item.get("tool") else None,
            "parallel_group": pg,
        })

    # 重新编号 parallel_group，确保从1开始连续
    # （模型可能返回 1,1,3,3 这种不连续的组号，统一映射成 1,1,2,2）
    unique_groups = []
    for step in normalized:
        if step["parallel_group"] not in unique_groups:
            unique_groups.append(step["parallel_group"])
    group_map = {old: new for new, old in enumerate(unique_groups, start=1)}
    for step in normalized:
        step["parallel_group"] = group_map[step["parallel_group"]]

    return normalized


def format_plan_for_display(plan: List[Dict], current_step: int = 0) -> str:
    """
    把计划格式化成人类可读的文本，用于展示给用户（带进度标记）。
    支持并行分组：同一批的步骤用 ‖ 标记表示可同时执行。

    Args:
        plan: 任务计划列表
        current_step: 当前执行到第几步（0表示还没开始）

    Returns:
        格式化后的文本
    """
    lines = []

    # 按 parallel_group 分组
    groups = {}
    for step in plan:
        pg = step.get("parallel_group", step["step"])
        groups.setdefault(pg, []).append(step)

    for batch_idx, (pg, steps) in enumerate(sorted(groups.items()), start=1):
        if len(steps) > 1:
            lines.append(f"  第{batch_idx}批（可并行）：")

        for step in steps:
            step_num = step["step"]
            desc = step["desc"]
            tool = step.get("tool")

            # 标记状态：已完成 ✓ / 进行中 → / 待执行 □
            if step_num < current_step:
                marker = "✓"
            elif step_num == current_step:
                marker = "→"
            else:
                marker = "□"

            tool_str = f"（调用工具：{tool}）" if tool else ""
            indent = "    " if len(steps) > 1 else "  "
            lines.append(f"{indent}{marker} 步骤{step_num}: {desc}{tool_str}")

    return "\n".join(lines)


def format_plan_for_prompt(plan: List[Dict]) -> str:
    """
    把计划格式化成给模型看的纯文本（不含动态进度，因为进度会变）。
    这个函数用于把计划作为 SystemMessage 注入到 messages 里，一次性注入后不需要再改。

    支持并行分组展示：parallel_group 相同的步骤归为一批，
    告诉模型这批工具可以同时调用。

    和 format_plan_for_display 的区别：
    - format_plan_for_display：带 ✓/→/□ 进度标记，给用户看
    - format_plan_for_prompt：纯步骤列表+并行标记，给模型看

    Args:
        plan: 任务计划列表

    Returns:
        格式化后的纯文本
    """
    lines = []

    # 按 parallel_group 分组
    groups = {}
    for step in plan:
        pg = step.get("parallel_group", step["step"])
        groups.setdefault(pg, []).append(step)

    # 按组号顺序输出
    for batch_idx, (pg, steps) in enumerate(sorted(groups.items()), start=1):
        if len(steps) > 1:
            # 多个步骤同一组 → 可以并行
            lines.append(f"第{batch_idx}批（以下工具可同时调用）：")
            for step in steps:
                tool = step.get("tool")
                tool_str = f"（调用工具：{tool}）" if tool else ""
                lines.append(f"  {step['step']}. {step['desc']}{tool_str}")
        else:
            # 单个步骤一组 → 串行
            step = steps[0]
            tool = step.get("tool")
            tool_str = f"（调用工具：{tool}）" if tool else ""
            lines.append(f"第{batch_idx}批：{step['step']}. {step['desc']}{tool_str}")

    return "\n".join(lines)


if __name__ == "__main__":
    # 测试规划器：传入真实工具列表，验证自动提取功能
    from app.agent.tools.agent_tools import (
        rag_summarize, get_weather, get_user_location, get_user_id,
        get_current_month, fetch_external_data, fill_context_for_report,
        query_robot_price,
    )

    tools = [
        rag_summarize, get_weather, get_user_location, get_user_id,
        get_current_month, fetch_external_data, fill_context_for_report,
        query_robot_price,
    ]

    print("=" * 50)
    print("自动生成的工具列表：")
    print("=" * 50)
    print(build_tool_list_text(tools))
    print()

    print("=" * 50)
    print("测试规划：生成使用报告")
    print("=" * 50)
    result = plan_task("生成使用报告", tools=tools)
    print("\n格式化展示：")
    print(format_plan_for_display(result, current_step=0))
