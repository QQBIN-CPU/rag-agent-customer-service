"""
进度追踪器（ProgressTracker）
============================
统一管理 Agent 执行过程中的进度信息。
原来进度计数和展示散落在各个中间件钩子里，现在集中到这里，
钩子只需要调用 tracker 的方法，不需要知道进度怎么算的。

职责：
1. 记录任务计划（plan）
2. 追踪已执行的工具调用次数（current_step）
3. 记录每次工具调用的详细信息（工具名、参数、耗时、结果、批次）
4. 支持并行工具调用的批次追踪（同一批=同一轮模型调用触发的多个工具）
5. 记录缓存命中情况
6. 提供进度状态文本（给日志用）
7. 会话结束时生成执行摘要（给 on_agent_end 用）
"""
import time
from typing import List, Dict, Any, Optional


class ProgressTracker:
    """
    进度追踪器。
    一个 Agent 会话对应一个 ProgressTracker 实例，存在 runtime.context 里。
    """

    def __init__(self, plan: List[Dict]):
        """
        Args:
            plan: 任务计划列表，每个元素是
                  {"step":1, "desc":"...", "tool":"...", "parallel_group":1}
        """
        self.plan = plan
        self.total_steps = len(plan)
        self.current_step = 0          # 已执行的工具调用次数
        self.tool_calls: List[Dict] = []  # 每次工具调用的记录
        self.start_time = None         # 会话开始时间
        self.end_time = None           # 会话结束时间
        self.total_tokens = 0          # 累计token消耗
        self.current_batch = 0         # 当前批次号（每轮模型调用前+1，同一批=并行）
        self.cache_hits = 0            # 缓存命中次数

    def start(self):
        """标记会话开始，记录开始时间"""
        self.start_time = time.time()

    def finish(self):
        """标记会话结束，记录结束时间"""
        self.end_time = time.time()

    def start_new_batch(self):
        """
        开始新的工具调用批次。
        每轮模型调用前触发，同一批次的工具是并行执行的。
        """
        self.current_batch += 1

    @property
    def duration(self) -> float:
        """会话总耗时（秒）"""
        if self.start_time is None:
            return 0.0
        end = self.end_time or time.time()
        return end - self.start_time

    def record_tool_call(
        self,
        tool_name: str,
        tool_args: Dict,
        result: str,
        duration: float,
        success: bool = True,
        reflection: Optional[Dict] = None,
        cached: bool = False,
    ):
        """
        记录一次工具调用。

        Args:
            tool_name: 工具名
            tool_args: 工具参数
            result: 工具返回结果（截断存储，避免内存过大）
            duration: 执行耗时（秒）
            success: 是否成功
            reflection: 反思结果 {"quality","reason","action"}，没有反思则为None
            cached: 是否命中缓存（命中缓存时duration接近0）
        """
        self.current_step += 1
        if cached:
            self.cache_hits += 1
        # 结果截断到200字符，太长的不存全量
        result_preview = str(result)[:200] + "..." if len(str(result)) > 200 else str(result)
        self.tool_calls.append({
            "step": self.current_step,
            "batch": self.current_batch,
            "tool": tool_name,
            "args": tool_args,
            "result": result_preview,
            "duration": duration,
            "success": success,
            "reflection": reflection,
            "cached": cached,
        })

    def add_tokens(self, tokens: int):
        """累加token消耗"""
        self.total_tokens += tokens

    def current_status(self) -> str:
        """
        返回当前进度状态文本，给 before_model 打日志用。
        例如："进度 2/5（已执行2个工具）"
        """
        if self.total_steps == 0:
            return "无计划"
        return f"进度 {self.current_step}/{self.total_steps}（已执行{self.current_step}个工具）"

    def next_step_desc(self) -> str:
        """
        返回下一步的描述，如果计划已完成则返回空字符串。
        给 before_model 打日志用，让开发者知道模型接下来该做什么。
        """
        next_idx = self.current_step  # current_step 是已完成数，下一个索引就是它
        if next_idx < len(self.plan):
            return self.plan[next_idx].get("desc", "")
        return "计划步骤已完成，正在生成最终回答"

    def summary(self) -> str:
        """
        生成执行摘要，给 on_agent_end 用。
        包含：总耗时、工具调用次数、缓存命中、每个工具的耗时、反思结果。
        并行执行的工具会标注在同一批次。
        """
        lines = [
            f"计划步数：{self.total_steps}",
            f"实际工具调用：{self.current_step}次",
            f"缓存命中：{self.cache_hits}次",
            f"总耗时：{self.duration:.2f}秒",
            f"总token消耗：{self.total_tokens}",
        ]

        if self.tool_calls:
            lines.append("\n工具调用明细：")
            for call in self.tool_calls:
                status = "✓" if call["success"] else "✗"
                cached_tag = " [缓存]" if call.get("cached") else ""
                # 每个工具都显示批次号，同一批的工具用 ‖ 连接表示并行
                batch_tag = f"[第{call['batch']}批"
                if self._is_parallel(call["batch"]):
                    batch_tag += "·并行"
                batch_tag += "] "
                line = (
                    f"  {status} {batch_tag}步骤{call['step']}: {call['tool']}{cached_tag} "
                    f"({call['duration']:.2f}s) - {str(call['args'])[:50]}"
                )
                # 如果有反思结果，追加显示
                ref = call.get("reflection")
                if ref:
                    ref_icon = {"good": "✅", "bad": "⚠️"}.get(ref.get("quality", ""), "?")
                    action_text = {"continue": "通过", "retry": "重试", "skip": "跳过",
                                   "retry_success": "重试成功", "retry_failed": "重试失败"}.get(
                        ref.get("action", ""), ref.get("action", "")
                    )
                    line += f"\n     {ref_icon} 反思: {action_text} - {ref.get('reason', '')[:60]}"
                lines.append(line)

        return "\n".join(lines)

    def _is_parallel(self, batch_id: int) -> bool:
        """判断某个批次是否包含多个工具（即并行执行）"""
        count = sum(1 for c in self.tool_calls if c["batch"] == batch_id)
        return count > 1

    def __repr__(self):
        return f"ProgressTracker(step={self.current_step}/{self.total_steps}, duration={self.duration:.1f}s)"
