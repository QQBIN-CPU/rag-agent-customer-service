"""
Agent 生命周期与钩子机制演示代码
================================
本文件模拟一个简化版 ReAct Agent 的完整运行流程，
不依赖任何外部库，不调用真实大模型，纯 Python 可直接运行。

运行方式：python agent_lifecycle_demo.py

你将看到：
1. 三个钩子（before_model / dynamic_prompt / wrap_tool_call）的触发时机
2. 工具调用结果如何写入记忆（messages）并影响下一轮决策
3. context 如何在中间件之间传递状态
4. 完整的 ReAct 思考-行动循环
"""

from typing import Callable, Any
import functools


# ============================================================================
# 第一部分：钩子装饰器的实现
# 模拟 langchain 中的 @before_model、@dynamic_prompt、@wrap_tool_call
# ============================================================================

# 全局注册表：存放所有已注册的钩子函数
_registered_hooks = {
    "before_model": [],      # 模型调用前钩子列表
    "dynamic_prompt": [],    # 动态提示词钩子列表
    "wrap_tool_call": [],    # 工具调用环绕钩子列表
}


def before_model(func):
    """
    模型调用前钩子装饰器。
    被装饰的函数会在每次调用大模型之前自动执行。
    函数签名：func(state, runtime) -> None
    """
    _registered_hooks["before_model"].append(func)
    return func


def dynamic_prompt(func):
    """
    动态提示词钩子装饰器。
    被装饰的函数可以修改发给大模型的 system prompt。
    函数签名：func(request) -> str（返回新的 prompt）
    """
    _registered_hooks["dynamic_prompt"].append(func)
    return func


def wrap_tool_call(func):
    """
    工具调用环绕钩子装饰器。
    被装饰的函数会包裹住真实工具的执行，可以在执行前后插入逻辑。
    函数签名：func(request, handler) -> result
        - request: 包含工具名、参数、runtime 等信息
        - handler: 真实工具的执行函数，调用它才会真正执行工具
    """
    _registered_hooks["wrap_tool_call"].append(func)
    return func


# ============================================================================
# 第二部分：工具注册机制
# 模拟 langchain 中的 @tool 装饰器
# ============================================================================

# 全局工具注册表：工具名 -> 工具函数
_tool_registry = {}


def tool(name: str, description: str):
    """
    工具装饰器，把普通函数注册为 Agent 可调用的工具。
    """
    def decorator(func):
        _tool_registry[name] = {
            "func": func,
            "description": description,
            "name": name,
        }
        # 给函数绑定名字，方便日志打印
        func._tool_name = name
        return func
    return decorator


# ============================================================================
# 第三部分：定义具体的工具（模拟你的项目中的工具）
# ============================================================================

@tool(name="get_user_id", description="获取用户ID")
def get_user_id() -> str:
    """模拟获取用户ID"""
    return "用户1003"


@tool(name="get_current_month", description="获取当前月份")
def get_current_month() -> str:
    """模拟获取当前月份"""
    return "2025-06"


@tool(name="fetch_external_data", description="获取用户使用记录")
def fetch_external_data(user_id: str, month: str) -> str:
    """模拟从外部系统获取用户使用数据"""
    return f"[{user_id} 在 {month} 的使用记录] 特征:高频使用, 效率:95%, 耗材:正常"


@tool(name="fill_context_for_report", description="触发报告模式切换")
def fill_context_for_report() -> str:
    """
    这个工具本身不返回有用数据，它的作用是触发中间件把 context.report 设为 True，
    从而让 dynamic_prompt 钩子切换到报告提示词。
    """
    return "已触发报告模式"


# ============================================================================
# 第四部分：定义中间件（钩子函数）
# 对应你的项目 middleware.py 中的三个函数
# ============================================================================

@wrap_tool_call
def monitor_tool(request: dict, handler: Callable) -> Any:
    """
    工具调用监控中间件（对应你的 monitor_tool）。
    包裹工具执行，打印日志，并在特定工具调用后修改 context。
    """
    tool_name = request["tool_name"]
    tool_args = request["tool_args"]

    print(f"  📌 [wrap_tool_call] 工具执行前 → 工具名: {tool_name}, 参数: {tool_args}")

    # handler(request) 才是真正执行工具的地方
    result = handler(request)

    print(f"  📌 [wrap_tool_call] 工具执行后 → 工具名: {tool_name}, 结果: {result}")

    # 特殊逻辑：如果调用了 fill_context_for_report，就把 report 标记设为 True
    if tool_name == "fill_context_for_report":
        request["runtime"]["context"]["report"] = True
        print(f"  📌 [wrap_tool_call] 检测到报告工具，已设置 context.report = True")

    return result


@before_model
def log_before_model(state: dict, runtime: dict):
    """
    模型调用前日志中间件（对应你的 log_before_model）。
    打印当前记忆中有多少条消息。
    """
    msg_count = len(state["messages"])
    print(f"  📌 [before_model] 即将调用模型，当前记忆中有 {msg_count} 条消息")
    # 打印最后一条消息的内容，方便观察记忆变化
    last_msg = state["messages"][-1]
    print(f"  📌 [before_model] 最后一条消息: [{last_msg['role']}] {str(last_msg['content'])[:60]}")


@dynamic_prompt
def report_prompt_switch(request: dict) -> str:
    """
    动态提示词切换中间件（对应你的 report_prompt_switch）。
    根据 context.report 的值，返回不同的系统提示词。
    """
    is_report = request["runtime"]["context"].get("report", False)
    if is_report:
        prompt = "【报告模式提示词】你是一个专业报告撰写助手，请基于已有数据生成结构化使用报告。"
        print(f"  📌 [dynamic_prompt] 检测到 report=True，切换为报告模式提示词")
    else:
        prompt = "【普通模式提示词】你是一个智能助手，可以调用工具获取信息来回答用户问题。"
        print(f"  📌 [dynamic_prompt] report=False，使用普通模式提示词")
    return prompt


# ============================================================================
# 第五部分：模拟大模型
# 不调用真实 API，用规则模拟模型的决策过程
# ============================================================================

def mock_llm(messages: list, system_prompt: str) -> dict:
    """
    模拟大模型的思考过程。
    根据历史消息决定下一步：调用工具 or 输出最终回答。

    返回格式：
    - 工具调用: {"type": "tool_call", "tool": "工具名", "args": {...}}
    - 最终回答: {"type": "final", "content": "回答内容"}
    """
    print(f"  🤖 [模拟大模型] 正在思考... (system_prompt: {system_prompt[:20]}...)")

    # 统计已经调用过哪些工具
    called_tools = [m["content"] for m in messages if m["role"] == "tool"]
    has_user_id = any("用户1003" in str(m) for m in called_tools)
    has_month = any("2025-06" in str(m) for m in called_tools)
    has_data = any("使用记录" in str(m) for m in called_tools)
    report_mode = "报告模式" in system_prompt

    # 按顺序决策：先拿用户ID → 再拿月份 → 再查数据 → 再触发报告模式 → 最后生成报告
    if not has_user_id:
        print(f"  🤖 [模拟大模型] 决策: 还没有用户ID，调用 get_user_id")
        return {"type": "tool_call", "tool": "get_user_id", "args": {}}

    if not has_month:
        print(f"  🤖 [模拟大模型] 决策: 已有用户ID，还需要月份，调用 get_current_month")
        return {"type": "tool_call", "tool": "get_current_month", "args": {}}

    if not has_data:
        print(f"  🤖 [模拟大模型] 决策: 已有用户ID和月份，调用 fetch_external_data 获取数据")
        return {"type": "tool_call", "tool": "fetch_external_data",
                "args": {"user_id": "用户1003", "month": "2025-06"}}

    if not report_mode:
        print(f"  🤖 [模拟大模型] 决策: 数据已齐全，调用 fill_context_for_report 切换报告模式")
        return {"type": "tool_call", "tool": "fill_context_for_report", "args": {}}

    # 报告模式下，输出最终报告
    print(f"  🤖 [模拟大模型] 决策: 所有数据齐全且已进入报告模式，生成最终报告")
    return {
        "type": "final",
        "content": """
═══════════════════════════════════════════
           用户使用报告
═══════════════════════════════════════════
用户ID: 用户1003
统计月份: 2025-06

【使用特征】高频使用
【使用效率】95%
【耗材状态】正常

结论: 该用户本月使用情况良好，效率较高，建议保持当前使用习惯。
═══════════════════════════════════════════
"""
    }


# ============================================================================
# 第六部分：Agent 核心运行循环
# 模拟 langchain create_agent 生成的执行图
# ============================================================================

class SimpleReActAgent:
    """
    简化版 ReAct Agent，模拟 LangChain create_agent 的核心行为。
    """

    def __init__(self):
        self.tools = _tool_registry
        self.hooks = _registered_hooks

    def _execute_tool(self, tool_name: str, tool_args: dict, runtime: dict) -> str:
        """
        执行工具，会被 wrap_tool_call 钩子包裹。
        这是最内层的真实工具执行函数。
        """
        tool_info = self.tools[tool_name]
        return tool_info["func"](**tool_args)

    def _run_with_hooks(self, tool_name: str, tool_args: dict, runtime: dict) -> str:
        """
        用 wrap_tool_call 钩子包裹工具执行。
        洋葱模型：最外层钩子先执行前置逻辑，然后调用内层，最后执行后置逻辑。
        """
        request = {
            "tool_name": tool_name,
            "tool_args": tool_args,
            "runtime": runtime,
        }

        # 最内层 handler：真正执行工具
        def final_handler(req):
            return self._execute_tool(req["tool_name"], req["tool_args"], req["runtime"])

        # 从内向外包裹钩子（洋葱模型）
        # 比如有钩子 A、B，注册顺序是 [A, B]，执行顺序是 A前置 → B前置 → 工具 → B后置 → A后置
        handler = final_handler
        for hook in reversed(self.hooks["wrap_tool_call"]):
            # 用闭包保存当前 hook 和内层 handler
            def make_wrapper(h, inner_handler):
                @functools.wraps(h)
                def wrapper(req):
                    return h(req, inner_handler)
                return wrapper
            handler = make_wrapper(hook, handler)

        return handler(request)

    def run(self, user_query: str):
        """
        Agent 主循环：思考 → 行动 → 观察 → 思考 → ... → 最终回答
        """
        print("=" * 70)
        print("🚀 Agent 启动")
        print("=" * 70)

        # 初始化状态（state）：Agent 的记忆本
        state = {
            "messages": [
                {"role": "user", "content": user_query}
            ]
        }

        # 初始化运行时（runtime）：中间件之间共享的临时变量
        runtime = {
            "context": {"report": False}
        }

        round_num = 0
        max_rounds = 10  # 防止死循环

        while round_num < max_rounds:
            round_num += 1
            print(f"\n{'─' * 70}")
            print(f"🔄 第 {round_num} 轮循环开始")
            print(f"{'─' * 70}")

            # ─────────────────────────────────────────
            # 阶段1: 触发 before_model 钩子
            # ─────────────────────────────────────────
            for hook in self.hooks["before_model"]:
                hook(state, runtime)

            # ─────────────────────────────────────────
            # 阶段2: 触发 dynamic_prompt 钩子，获取系统提示词
            # ─────────────────────────────────────────
            system_prompt = "你是一个智能助手。"  # 默认提示词
            request_for_prompt = {"runtime": runtime, "messages": state["messages"]}
            for hook in self.hooks["dynamic_prompt"]:
                system_prompt = hook(request_for_prompt)

            # ─────────────────────────────────────────
            # 阶段3: 调用大模型（模拟）
            # ─────────────────────────────────────────
            llm_response = mock_llm(state["messages"], system_prompt)

            # ─────────────────────────────────────────
            # 阶段4: 解析模型输出
            # ─────────────────────────────────────────
            if llm_response["type"] == "final":
                # 模型输出了最终回答，循环结束
                print(f"\n{'=' * 70}")
                print("✅ Agent 完成，最终回答:")
                print("=" * 70)
                print(llm_response["content"])

                # 把最终回答也写入记忆
                state["messages"].append({
                    "role": "assistant",
                    "content": llm_response["content"]
                })
                break

            elif llm_response["type"] == "tool_call":
                # 模型决定调用工具
                tool_name = llm_response["tool"]
                tool_args = llm_response["args"]

                # 把模型的工具调用决策写入记忆（AI 消息）
                state["messages"].append({
                    "role": "assistant",
                    "content": f"[决定调用工具] {tool_name}({tool_args})"
                })

                # ─────────────────────────────────────────
                # 阶段5: 执行工具（被 wrap_tool_call 钩子包裹）
                # ─────────────────────────────────────────
                tool_result = self._run_with_hooks(tool_name, tool_args, runtime)

                # ─────────────────────────────────────────
                # 阶段6: 把工具结果写入记忆（关键！这就是记忆传递的机制）
                # ─────────────────────────────────────────
                state["messages"].append({
                    "role": "tool",
                    "content": tool_result
                })
                print(f"  💾 [记忆更新] 工具结果已写入 messages，当前共 {len(state['messages'])} 条消息")

        print(f"\n{'=' * 70}")
        print(f"📊 执行统计: 共进行 {round_num} 轮循环，最终记忆中有 {len(state['messages'])} 条消息")
        print("=" * 70)

        # 打印完整的记忆内容，让你看到每一步都存了什么
        print("\n📖 完整记忆（messages）内容:")
        print("-" * 70)
        for i, msg in enumerate(state["messages"]):
            print(f"  [{i}] role={msg['role']:10s} | content={str(msg['content'])[:50]}")

        return state


# ============================================================================
# 第七部分：主程序入口
# ============================================================================

if __name__ == "__main__":
    agent = SimpleReActAgent()
    agent.run("给我生成我的使用报告")
