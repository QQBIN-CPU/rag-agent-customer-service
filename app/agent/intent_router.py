"""
意图分类器：在进 Agent 之前先判断问题类型。

三种意图：
  chitchat   — 闲聊/问候/致谢，直接小模型答
  simple_qa  — 简单知识问答，直接走 RAG，不做 Plan
  complex_task — 需要多步推理/工具调用，走完整 Plan-and-Execute

分类策略：先规则匹配，规则拿不准再调小模型二选一。
"""
import re
from app.model.factory import chat_model
from app.utils.logger_handler import logger


# ---------- 规则层：关键词 ----------

# 闲聊关键词（开头匹配即可命中）
CHITCHAT_PATTERNS = [
    r"^(你好|您好|hi|hello|在吗|在不在|嗨|早上好|晚上好)",
    r"^(谢谢|感谢|辛苦了|多谢)",
    r"^(再见|拜拜|bye|下次聊|退出)",
    r"^(你是谁|你叫什么|你会什么|你能干什么|介绍一下你自己)",
]

# 复杂任务信号（出现即命中 complex_task）
COMPLEX_PATTERNS = [
    r"工单|报修|维修|售后|我上次|我之前|我的订单|我的维修",
    r"对比|比较|区别|哪个好|选哪个",
    r"帮我|帮我查|帮我看|帮我处理",
    r"为什么.*不行|为什么.*不能|怎么办|怎么解决",
    r"我的.*怎么样|我的.*到哪了|查.*进度",
]

# ---------- 域分类（complex_task 内部用） ----------

# 产品咨询：价格、参数、选购
PRODUCT_PATTERNS = [
    r"多少钱|价格|价位|报价|优惠|促销|双11|618",
    r"参数|配置|规格|区别|对比|比较|哪个好|选哪个|推荐",
    r"续航|吸力|导航|避障|水箱|拖布|电池",
]

# 故障诊断：报错、怎么修
REPAIR_PATTERNS = [
    r"报错|错误|故障|坏了|不了|不动|不转|不吸|不走|异响|漏水|充不进",
    r"怎么修|怎么办|怎么解决|排查|维修方法",
    r"E\d{2}|错误码|指示灯.*闪|报警",
]

# 售后工单：工单、进度
AFTERSALE_PATTERNS = [
    r"工单|报修|售后|维修记录|我的订单|进度|到哪了|处理结果",
]
def classify_by_rule(query: str) -> str | None:
    """规则匹配，命中返回意图，拿不准返回 None。"""
    q = query.strip().lower()

    for p in CHITCHAT_PATTERNS:
        if re.search(p, q):
            return "chitchat"

    for p in COMPLEX_PATTERNS:
        if re.search(p, q):
            return "complex_task"

    return None  # 规则拿不准


# ---------- 小模型 fallback ----------

INTENT_PROMPT = """你是一个客服路由分类器。判断用户问题属于哪一类，只输出一个词。

分类标准：
- chitchat：问候、致谢、告别、闲聊、问AI本身。不需要查知识库，不需要调工具。
- simple_qa：关于扫地机器人的简单事实问题。一个问题一次RAG就能回答，不需要多步推理。
  例：怎么连WiFi、尘盒多久清一次、石头G20多少钱、故障E03什么意思
- complex_task：需要多步推理、调多个工具、查工单/订单/历史记录的问题。
  例：我上次报修的怎么样了、帮我对比G20和X20、我家机器人坏了帮我排查一下

用户问题：{query}

只输出 chitchat、simple_qa 或 complex_task 中的一个，不要解释。"""


def classify_by_llm(query: str) -> str:
    """规则拿不准时，调小模型分类。"""
    from langchain_core.messages import HumanMessage, SystemMessage
    resp = chat_model.invoke([
        SystemMessage(content=INTENT_PROMPT),
        HumanMessage(content=query),
    ])
    result = resp.content.strip().lower()
    # 容错：模型可能多说了几个字，取关键词
    if "chitchat" in result:
        return "chitchat"
    if "complex" in result:
        return "complex_task"
    return "simple_qa"

def classify_domain(query: str) -> str:
    """
    complex_task 内部再分域。
    返回: product / repair / aftersale / unknown
    """
    q = query.lower()

    if any(re.search(p, q) for p in AFTERSALE_PATTERNS):
        return "aftersale"
    if any(re.search(p, q) for p in REPAIR_PATTERNS):
        return "repair"
    if any(re.search(p, q) for p in PRODUCT_PATTERNS):
        return "product"

    # 规则拿不准，小模型兜底
    from langchain_core.messages import HumanMessage, SystemMessage
    domain_prompt = (
        "你是客服路由。判断用户问题属于哪个域，只输出一个词：\n"
        "- product：问价格、参数、选购、对比\n"
        "- repair：问故障、报错、怎么修\n"
        "- aftersale：问工单、报修记录、进度\n"
        "- unknown：都不像\n\n"
        f"问题：{query}\n只输出一个词："
    )
    resp = chat_model.invoke([SystemMessage(content=domain_prompt),
                              HumanMessage(content=query)])
    r = resp.content.strip().lower()
    if r in ("product", "repair", "aftersale", "unknown"):
        return r
    return "unknown"

# ---------- 对外主入口 ----------

def classify_intent(query: str) -> str:
    """意图分类主入口：先规则，后小模型。"""
    result = classify_by_rule(query)
    if result:
        logger.info(f"[意图路由] 规则命中: {result} | query={query[:30]}")
        return result

    result = classify_by_llm(query)
    logger.info(f"[意图路由] 模型分类: {result} | query={query[:30]}")
    return result
