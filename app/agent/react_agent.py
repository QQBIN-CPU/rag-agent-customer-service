"""
ReAct Agent 封装：Plan-and-Execute 两阶段架构 + 长期记忆。

阶段1（Plan）：调用规划器生成任务步骤清单
阶段2（Execute）：注入长期记忆+计划，然后按计划逐步执行
结束后：自动从对话中提取值得记住的信息保存

中间件采用6钩子分层架构，每个钩子职责单一：
  before_agent → before_model → dynamic_prompt → 调模型 → after_model → wrap_tool_call → after_agent
"""
from langchain.agents import create_agent
from langchain_core.messages import SystemMessage, AIMessage

from app.model.factory import chat_model
from app.utils.prompt_loader import load_system_prompts
from app.agent.planner import plan_task, format_plan_for_display, format_plan_for_prompt
from app.agent.tools.agent_tools import (
    rag_summarize, get_user_location, get_user_id,
    query_robot_price, create_repair_ticket,
    query_repair_ticket, query_my_tickets,
)
from app.agent.tools.memory_tools import save_memory, current_user_id
from app.agent.tools.middleware import (
    on_agent_start, log_before_model, report_prompt_switch,
    on_after_model, monitor_tool, on_agent_end,
)
# memory_service 延迟导入（在 execute_stream 内部），避免 services 包循环依赖
from app.utils.logger_handler import logger

# 每个域的工具和专属提示词
DOMAIN_CONFIG = {
    "product": {
        "tools": [rag_summarize, query_robot_price, save_memory],
        "system_prompt_extra": (
            "\n【你当前是产品咨询客服】"
            "你的职责是回答产品参数、价格、选购建议。"
            "用 rag_summarize 查知识库，用 query_robot_price 查价格。"
            "如果用户要报修，引导他说'我要报修'。"
        ),
    },
    "repair": {
        "tools": [rag_summarize, create_repair_ticket, save_memory],
        "system_prompt_extra": (
            "\n【你当前是故障诊断客服】"
            "你的职责是帮用户排查故障。先用 rag_summarize 查故障解决方法，"
            "如果知识库解决不了，主动询问是否需要报修，用 create_repair_ticket 建工单。"
        ),
    },
    "aftersale": {
        "tools": [query_repair_ticket, query_my_tickets, get_user_id, save_memory],
        "system_prompt_extra": (
            "\n【你当前是售后工单客服】"
            "你的职责是查工单状态、处理进度。"
            "用户有工单号就用 query_repair_ticket，没有就用 query_my_tickets 查他名下所有工单。"
        ),
    },
    "unknown": {
        # 降级：全量工具
        "tools": None,
        "system_prompt_extra": "",
    },
}
class ReactAgent:
    def __init__(self):
        self.base_system_prompt = load_system_prompts()
        self.middlewares = [
            on_agent_start,
            log_before_model,
            report_prompt_switch,
            on_after_model,
            monitor_tool,
            on_agent_end,
        ]
        self._agent_cache = {}  # 域 → agent 实例的缓存

    def _get_agent(self, domain: str):
        """按域获取（或创建并缓存）对应 agent。"""
        if domain in self._agent_cache:
            return self._agent_cache[domain]

        cfg = DOMAIN_CONFIG[domain]
        tools = cfg["tools"] if cfg["tools"] is not None else [
            rag_summarize, query_robot_price,
            create_repair_ticket, query_repair_ticket, query_my_tickets,
            get_user_location, get_user_id, save_memory,
        ]
        system_prompt = self.base_system_prompt + cfg["system_prompt_extra"]

        agent = create_agent(
            model=chat_model,
            system_prompt=system_prompt,
            tools=tools,
            middleware=self.middlewares,
        )
        self._agent_cache[domain] = agent
        logger.info(f"[Agent] 创建域 agent: {domain}, 工具数={len(tools)}")
        return agent

    def execute_stream(self, query: str, user_id=None, conversation_id: int = None):
        """
        流式执行：Plan-and-Execute 两阶段 + 长期记忆。

        Args:
            query: 用户问题
            user_id: 用户ID，为None时自动调用 get_user_id 获取
            conversation_id: 对话ID，用于从 MySQL 加载当前对话历史；
                             为None时（CLI模式）不加载对话历史
        """
        # ================================================================
        # 0. 获取用户ID + 设置上下文（记忆工具需要通过它识别用户）
        # ================================================================
        if user_id is None:
            user_id = get_user_id.invoke({})
        # 设置 contextvar，save_memory 工具会自动读取
        token = current_user_id.set(user_id)
# 在你项目里，`iterate_in_threadpool`把同步的Agent生成器丢到线程池跑，防止阻塞事件循环；但因为 async 的await 可能让代码在不同线程间切换，ContextVar
# 的`set`和`reset`可能不在同一个线程的Context里，导致reset报错 —— 所以用try/ except 吞掉，并且每次入口都重新 set 来覆盖残留值
        logger.info(f"[Agent] 当前用户ID：{user_id}")

        # 延迟导入记忆服务和对话历史服务（避免循环依赖）
        from app.services.memory_service import memory_service
        from app.services.chat_history_service import chat_history_service

        try:
            # ================================================================
            # 阶段0：意图分类（先路由，再决定走哪条路）
            # ================================================================
            from app.agent.intent_router import classify_intent
            intent = classify_intent(query)
            logger.info(f"[Agent] 意图={intent}, query={query[:30]}")

            # 分支1：闲聊 → 直接小模型答，不走 RAG/Plan/工具

            if intent == "chitchat":
                from langchain_core.messages import HumanMessage as HM, SystemMessage as SM
                chit_prompt = (
                    "你是智扫通客服小通，一个扫地机器人售后客服。"
                    "用户在和你打招呼或闲聊，用1-2句话友好回应，"
                    "并引导用户问扫地机器人相关问题（如怎么使用、故障排查、报修）。"
                )
                resp = chat_model.invoke([
                    SM(content=chit_prompt),
                    HM(content=query),
                ])
                ai_answer = resp.content.strip()
                yield ai_answer + "\n"
                yield f"__DB_SAVE__{ai_answer}"
                return

            # 分支2：简单问答 → 直接 RAG，不做 Plan
            from app.rag.rag_service import RagSummarizeService
            rag = RagSummarizeService()

            if intent == "simple_qa":
                yield "🔍 正在查询知识库...\n"
                result = rag.rag_summarize(query)
                yield result + "\n"
                yield f"__DB_SAVE__{result}"
                return

            # 分支3：complex_task → 走现有 Plan-and-Execute（下面原封不动）
            # ================================================================
            # complex_task 分支
            from app.agent.intent_router import classify_domain
            domain = classify_domain(query)
            logger.info(f"[Agent] 域={domain}")

            # 选对应域的 agent
            agent = self._get_agent(domain)

            # Plan 也要用对应域的工具
            domain_tools = DOMAIN_CONFIG[domain]["tools"]
            if domain_tools is None:
                domain_tools = [rag_summarize, query_robot_price, create_repair_ticket,
                                query_repair_ticket, query_my_tickets,
                                get_user_location, get_user_id, save_memory]
            # ================================================================
            # 阶段1：任务规划（Plan）
            # ================================================================
            yield "=" * 60 + "\n"
            yield "📋 【阶段1：任务规划】正在分析问题并制定执行计划...\n"
            yield "=" * 60 + "\n\n"

            plan = plan_task(query, tools=domain_tools)

            yield f"✅ 规划完成，共 {len(plan)} 步：\n"
            yield format_plan_for_display(plan, current_step=0) + "\n\n"

            # ================================================================
            # 阶段2：任务执行（Execute）
            # ================================================================
            yield "=" * 60 + "\n"
            yield "🚀 【阶段2：任务执行】开始按计划逐步执行...\n"
            yield "=" * 60 + "\n\n"

            # ---- 构造消息列表 ----
            messages = []

            # 2a. 长期记忆注入（画像 + 相关历史）
            memory_text = memory_service.build_memory_context(user_id, query)
            if memory_text:
                memory_msg = SystemMessage(content=memory_text)
                messages.append(memory_msg)
                logger.info(f"[记忆] 已注入用户 {user_id} 的长期记忆")

            # 2b. 对话历史注入（滑动窗口 + 滚动摘要，从 MySQL 加载）
            if conversation_id is not None:
                history_messages = chat_history_service.get_messages_with_summary(conversation_id)
                if history_messages:
                    messages.extend(history_messages)
                    logger.info(f"[对话历史] 已加载对话 {conversation_id} 的历史（摘要+窗口共 {len(history_messages)} 条）")

            # 2c. 任务计划注入
            plan_text = format_plan_for_prompt(plan)
            plan_message = SystemMessage(
                content=(
                    f"【任务执行计划】\n{plan_text}\n\n"
                    "执行规则：\n"
                    "1. 严格按照以上计划逐步执行，已完成的步骤不要重复调用工具\n"
                    "2. 标注「可同时调用」的同一批工具，必须在同一轮中一起调用（并行）\n"
                    "3. 后一批工具必须等前一批的结果返回后再调用"
                )
            )
            messages.append(plan_message)

            # 2d. 用户提问
            messages.append({"role": "user", "content": query})

            input_dict = {"messages": messages}

            # context 传递给中间件
            context = {
                "plan": plan,
                "report": False,
                "user_id": user_id,
            }
            # ---- 执行 Agent 循环（流式输出）----
            # 记录输入消息数量，只输出 Agent 运行过程中新产生的消息，
            # 避免把输入的用户消息/历史消息回显出来
            input_msg_count = len(messages)
            seen_count = input_msg_count
            final_messages = []
            for chunk in agent.stream(input_dict, stream_mode="values", context=context):
                final_messages = chunk["messages"]
                # 只处理本次新增的消息（每条只输出一次）
                while seen_count < len(final_messages):
                    msg = final_messages[seen_count]
                    seen_count += 1
                    if msg.content and isinstance(msg.content, str):
                        content = msg.content.strip()
                        if content:
                            yield content + "\n"

            # ================================================================
            # 3. 提取AI最终回答（供记忆提取使用）
            # 注意：对话消息的持久化由 API 路由层统一负责（写入 MySQL messages 表），
            # Agent 不再单独写 SQLite，避免双写不一致。
            # ================================================================
            ai_answer = ""
            for msg in reversed(final_messages):
                if isinstance(msg, AIMessage) and msg.content and isinstance(msg.content, str):
                    ai_answer = msg.content.strip()
                    break

            # ================================================================
            # 4. 对话结束后：自动提取记忆（不阻塞流式输出）
            # ================================================================
            yield "\n" + "=" * 60 + "\n"
            yield "🏁 【执行完成】正在保存对话记忆...\n"
            yield "=" * 60 + "\n"

            try:
                saved = memory_service.extract_and_save(user_id, final_messages)
                if saved > 0:
                    yield f"💾 已从本次对话中提取 {saved} 条记忆\n"
                else:
                    yield "💾 本次对话没有需要保存的新信息\n"
            except Exception as e:
                logger.warning(f"[Agent] 记忆提取失败（不影响对话结果）: {e}")
                yield "💾 记忆保存跳过（提取过程出现异常）\n"

            # ================================================================
            # 5. 传递最终回答给 API 层（用于持久化到数据库）
            # 用特殊标记包裹，API 层解析后只把纯回答存库，不存规划脚手架
            # ================================================================
            if ai_answer:
                yield f"__DB_SAVE__{ai_answer}"

        finally:
            # 重置 contextvar，避免影响下一次对话
            # 注意：通过 iterate_in_threadpool 在线程池中运行时，
            # token 可能在不同的 Context 中创建，reset 会抛 ValueError，
            # 这里用 try/except 安全处理
            try:
                current_user_id.reset(token)
            except (ValueError, LookupError):
                pass


if __name__ == '__main__':
    agent = ReactAgent()

    # 在整个会话期间固定一个 user_id，避免每轮对话随机切换用户
    # 真实项目中，这个ID应该从登录系统获取；学习阶段随机分配一个并保持不变
    current_uid = get_user_id.invoke({})
    print("\n智扫通智能客服（输入 exit 退出）")
    print(f"当前用户ID：{current_uid}（本次会话的记忆将保存在此用户下）")
    print("-" * 40)

    while True:
        user_input = input("\n👤 你：").strip()
        if user_input.lower() in ("exit", "quit", "退出"):
            print("👋 再见！")
            break
        if not user_input:
            continue
        print("\n🤖 智扫通：")
        # 传入固定的 user_id，确保多轮对话的记忆存在同一个用户下
        for chunk in agent.execute_stream(user_input, user_id=current_uid):
            print(chunk, end="", flush=True)
