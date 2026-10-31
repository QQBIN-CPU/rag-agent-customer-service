# 条件式三路 RRF：Web 召回改造方案

> 目标：在现有「向量 + BM25 → RRF → Rerank」两路混合检索基础上，
> **仅当本地知识库召回不足时**
> ，才调第三方 Web 搜索作为第三路并入 RRF。
> 手册内问题零延迟零成本，冷门 / 实时问题自动联网补召回。



***

## 0. 改造总览



| 文件                             | 动作     | 说明                                                      |
| ------------------------------ | ------ | ------------------------------------------------------- |
| `app/rag/web_search_client.py` | **新建** | 封装 Web 搜索 API 调用，对外暴露 `search(query) -> list[Document]` |
| `app/rag/hybrid_retriever.py`  | **修改** | 加 Web 路参数；本地两路 RRF 后判断阈值，不足才补 Web 第三路                   |
| `app/rag/rag_service.py`       | **修改** | 实例化 WebSearchClient 并传给 HybridRetriever                 |
| `.env`                         | **修改** | 加 `BOCHA_API_KEY`                                       |
| `requirements.txt`             | **不改** | `requests` 已经在 L50                                      |

> **关于 MCP**
> ：本 MVP 直接用 HTTP 调博查搜索（国内直连、按次付费、文档清晰）。
> WebSearchClient 对外只暴露
> `search(query)`
> 一个方法，后续要换成 MCP server 时，
> 只改这个文件内部，HybridRetriever 和 RAG 上层零改动。



***

## 1. 新增文件：`app/rag/web_search_client.py`

完整代码如下，直接新建文件粘贴：



```
"""
Web 搜索客户端：当本地知识库召回不足时，调第三方搜索 API 补充召回。

【设计要点】
- 对外只暴露 search(query) -> list[Document]，和本地两路接口对齐
- 失败/超时直接返回空列表，不抛异常——Web 召回是锦上添花，不能拖垮主流程
- 调用前对 query 脱敏（手机号/邮箱），避免把用户隐私发给第三方
- 当前实现：HTTP 直连博查搜索（bochaai.com，国内直连）
- 后续要换成 MCP server 时，只改本文件，HybridRetriever 不用动
"""
import re
import os
import requests
from langchain_core.documents import Document

from app.utils.logger_handler import logger


class WebSearchClient:
    def __init__(
        self,
        api_key: str | None = None,
        top_k: int = 5,
        timeout: int = 3,
    ):
        self.api_key = api_key or os.getenv("BOCHA_API_KEY", "")
        self.top_k = top_k
        self.timeout = timeout
        self.endpoint = "https://api.bochaai.com/v1/web-search"

        if not self.api_key:
            logger.warning("[WebSearch] 未配置 BOCHA_API_KEY，Web 召回将始终返回空")

    def search(self, query: str) -> list[Document]:
        """
        调 Web 搜索，返回 top_k 条网页结果。
        每条转成 LangChain Document，metadata 标 source=web。
        任何异常都返回空列表，不抛。
        """
        if not self.api_key:
            return []

        safe_query = self._sanitize(query)

        try:
            resp = requests.post(
                self.endpoint,
                headers={"Authorization": f"Bearer {self.api_key}"},
                json={
                    "query": safe_query,
                    "freshness": "oneYear",   # 只要近一年的结果，过滤过时内容
                    "summary": True,          # 让博查返回摘要，减少正文长度
                    "count": self.top_k,
                },
                timeout=self.timeout,
            )
            resp.raise_for_status()
            data = resp.json()
        except Exception as e:
            logger.warning(f"[WebSearch] 调用失败，跳过 Web 召回: {e}")
            return []

        # 博查返回结构：data.webPages.value[]
        items = (
            data.get("data", {})
                .get("webPages", {})
                .get("value", [])
        )

        docs: list[Document] = []
        for i, item in enumerate(items):
            title = item.get("name", "") or ""
            url = item.get("url", "") or ""
            snippet = item.get("snippet") or item.get("summary") or ""
            content = f"【网页】{title}\n{snippet}\n来源: {url}"
            docs.append(Document(
                page_content=content,
                metadata={"source": "web", "url": url, "web_rank": i + 1},
            ))

        logger.info(f"[WebSearch] 召回 {len(docs)} 条网页结果（query={safe_query[:30]}...）")
        return docs

    @staticmethod
    def _sanitize(text: str) -> str:
        """脱敏：手机号、邮箱替换成占位符，不发给第三方"""
        text = re.sub(r"1[3-9]\d{9}", "[手机号]", text)
        text = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "[邮箱]", text)
        return text
```

### 博查 API Key 申请



1. 打开 [https://open.bochaai.com/](https://open.bochaai.com/)

2. 注册 → 控制台 → 创建 API Key

3. 新用户有免费额度，够测试用



***

## 2. 修改 `app/rag/hybrid_retriever.py`

### 2.1 改 `__init__` 签名（L70-98）

在现有参数后面追加 4 个新参数，**不要删原有参数**：



```
def __init__(
    self,
    vector_store: VectorStoreService,
    bm25_store: BM25Store,
    reranker: Reranker,
    vector_top_k: int = 20,
    bm25_top_k: int = 20,
    rerank_candidates: int = 30,
    final_top_k: int = 3,
    rrf_k: int = 60,
    # ===== 新增参数 =====
    web_search_client: WebSearchClient | None = None,   # 传 None 则不启用 Web 路
    web_weight: float = 0.5,                            # Web 路在 RRF 里的权重（降权）
    web_recall_threshold: float = 0.020,                 # 本地 Top1 RRF 分数低于此值才触发 Web
    web_top_k: int = 5,                                  # Web 路召回条数
):
    self.vector_store = vector_store
    self.bm25_store = bm25_store
    self.reranker = reranker
    self.vector_top_k = vector_top_k
    self.bm25_top_k = bm25_top_k
    self.rerank_candidates = rerank_candidates
    self.final_top_k = final_top_k
    self.rrf_k = rrf_k
    # 新增
    self.web_search_client = web_search_client
    self.web_weight = web_weight
    self.web_recall_threshold = web_recall_threshold
    self.web_top_k = web_top_k
```

文件顶部 import 加一行：



```
from app.rag.web_search_client import WebSearchClient
```

### 2.2 改 `search()` 方法（L100-179）

把原来的 `search()` 整体替换成下面这个版本。关键改动：



* 本地两路 RRF 先算完

* 看 Top1 分数是否低于阈值

* 低于阈值才调 Web 路，Web 结果并入 fused 字典（web\_rank 项乘 web\_weight）

* 重新排序后再送 Rerank



```
def search(self, query: str) -> List[Document]:
    logger.info(f"[混合检索] 查询: {query}")

    # ---------- 第一步：本地两路召回（和原来一样） ----------
    vector_results = self.vector_store.search_with_scores(query, k=self.vector_top_k)
    logger.info(f"[混合检索] 向量召回 {len(vector_results)} 条")

    bm25_results = self.bm25_store.search(query, k=self.bm25_top_k)
    logger.info(f"[混合检索] BM25 召回 {len(bm25_results)} 条")

    # ---------- 第二步：本地两路 RRF 融合 ----------
    fused: Dict[str, Dict[str, Any]] = {}
    for rank, (doc, _score) in enumerate(vector_results, start=1):
        key = doc.page_content
        if key not in fused:
            fused[key] = {"doc": doc, "vector_rank": rank, "bm25_rank": None}
        else:
            fused[key]["vector_rank"] = rank

    for rank, (doc, _score) in enumerate(bm25_results, start=1):
        key = doc.page_content
        if key not in fused:
            fused[key] = {"doc": doc, "vector_rank": None, "bm25_rank": rank}
        else:
            fused[key]["bm25_rank"] = rank

    for item in fused.values():
        score = 0.0
        if item["vector_rank"] is not None:
            score += 1.0 / (self.rrf_k + item["vector_rank"])
        if item["bm25_rank"] is not None:
            score += 1.0 / (self.rrf_k + item["bm25_rank"])
        item["rrf_score"] = score

    sorted_items = sorted(fused.values(), key=lambda x: x["rrf_score"], reverse=True)

    # ---------- 第三步：判断是否需要触发 Web 第三路 ----------
    top1_local_score = sorted_items[0]["rrf_score"] if sorted_items else 0.0
    need_web = (
        self.web_search_client is not None
        and top1_local_score < self.web_recall_threshold
    )

    if need_web:
        logger.info(
            f"[混合检索] 本地 Top1 RRF={top1_local_score:.4f} < 阈值 "
            f"{self.web_recall_threshold}，触发 Web 召回"
        )
        web_docs = self.web_search_client.search(query)

        # Web 结果并入 fused，web_rank 项乘 web_weight 降权
        for rank, doc in enumerate(web_docs, start=1):
            key = doc.page_content
            if key not in fused:
                fused[key] = {"doc": doc, "vector_rank": None, "bm25_rank": None, "web_rank": rank}
            else:
                # 本地和 Web 命中同一条（概率极低），补一个 web_rank
                fused[key]["web_rank"] = rank

        # 重新算 RRF 分数（含 Web 路）
        for item in fused.values():
            score = 0.0
            if item["vector_rank"] is not None:
                score += 1.0 / (self.rrf_k + item["vector_rank"])
            if item["bm25_rank"] is not None:
                score += 1.0 / (self.rrf_k + item["bm25_rank"])
            if item.get("web_rank") is not None:
                score += self.web_weight / (self.rrf_k + item["web_rank"])
            item["rrf_score"] = score

        sorted_items = sorted(fused.values(), key=lambda x: x["rrf_score"], reverse=True)
    else:
        if sorted_items:
            logger.info(
                f"[混合检索] 本地 Top1 RRF={top1_local_score:.4f} >= 阈值，不触发 Web"
            )

    # ---------- 第四步：取候选送 Rerank（和原来一样） ----------
    candidates = [item["doc"] for item in sorted_items[:self.rerank_candidates]]
    logger.info(f"[混合检索] 送 Rerank 候选 {len(candidates)} 条")

    final_docs = self.reranker.rerank(query, candidates, top_k=self.final_top_k)
    logger.info(f"[混合检索] 最终返回 {len(final_docs)} 条")
    return final_docs
```

### 2.3 阈值怎么定（重要）

`web_recall_threshold=0.020` 是经验起始值，**你必须根据自己的知识库调一次**：



1. 先把 `web_search_client` 传成 `None`（不启用 Web），跑下面这段脚本：



```
# 在 hybrid_retriever.py 底部 __main__ 里临时加
if __name__ == '__main__':
    hybrid = HybridRetriever(...)  # 你原来的初始化
    # 拿 10 个"知识库肯定有答案"的问题测一遍
    known_questions = [
        "小户型怎么选扫地机器人",
        "X100 Pro 报错 E03 怎么办",
        "保修政策是多久",
        # ... 再加 7 个你业务里常见的问题
    ]
    for q in known_questions:
        debug = hybrid.search_debug(q)
        top1 = debug["fused_results"][0]["rrf_score"] if debug["fused_results"] else 0
        print(f"{top1:.4f}  {q}")
```



1. 看这 10 个分数的**最小值**，阈值设成这个最小值的 **80%**。

* 比如 10 个问题里最低是 0.025，那阈值设 0.020。

* 这样知识库内问题永远不会误触发 Web，只有真正冷门的问题才联网。



***

## 3. 修改 `app/rag/rag_service.py`

### 3.1 顶部 import 加一行



```
from app.rag.web_search_client import WebSearchClient
```

### 3.2 改 `__init__`（L31-64）

在 `self.hybrid_retriever = HybridRetriever(...)` 之前实例化 WebSearchClient，然后传进去：



```
def __init__(self):
    self.vector_store = VectorStoreService()
    all_docs = self.vector_store.get_all_documents()
    logger.info(f"[RAG服务] 从向量库加载 {len(all_docs)} 篇文档，构建 BM25 索引")
    self.bm25_store = BM25Store(all_docs)
    self.reranker = Reranker()

    # ===== 新增：Web 搜索客户端 =====
    # BOCHA_API_KEY 从环境变量读，没配就传 None，Web 路自动禁用
    import os
    bocha_key = os.getenv("BOCHA_API_KEY", "")
    web_client = WebSearchClient(api_key=bocha_key) if bocha_key else None
    if web_client:
        logger.info("[RAG服务] Web 召回已启用（条件式触发）")
    else:
        logger.warning("[RAG服务] 未配置 BOCHA_API_KEY，Web 召回已禁用")

    self.hybrid_retriever = HybridRetriever(
        vector_store=self.vector_store,
        bm25_store=self.bm25_store,
        reranker=self.reranker,
        vector_top_k=20,
        bm25_top_k=20,
        rerank_candidates=30,
        final_top_k=3,
        # 新增
        web_search_client=web_client,
        web_weight=0.5,
        web_recall_threshold=0.020,   # 按第 2.3 节调好后改这里
        web_top_k=5,
    )

    self.retriever = self.vector_store.get_retriever()
    self.prompt_text = load_rag_prompts()
    self.prompt_template = PromptTemplate.from_template(self.prompt_text)
    self.model = chat_model
    self.chain = self._init_chain()
```



***

## 4. 修改 `.env`

在 `.env` 末尾加一行（Key 自己去博查控制台申请）：



```
BOCHA_API_KEY=sk-xxxxxxxxxxxxxxxx
```

`.env.example` 里也加一行注释版本：



```
# --- Web 搜索（条件式 RAG 召回，可选）---
# 申请地址：https://open.bochaai.com/
# 不配则 Web 召回自动禁用，不影响原有功能
BOCHA_API_KEY=
```



***

## 5. 验证方法

敲完后用这两个用例验证：

### 用例 A：知识库内问题（**不应该**触发 Web）



```
from app.rag.rag_service import RagSummarizeService
rag = RagSummarizeService()
print(rag.rag_summarize("小户型怎么选扫地机器人"))
```

看日志应该出现：



```
[混合检索] 本地 Top1 RRF=0.02xx >= 阈值，不触发 Web
```

**不应该**出现 `[WebSearch] 召回 ... 条网页结果`。

### 用例 B：知识库外问题（**应该**触发 Web）



```
print(rag.rag_summarize("2026 年扫地机器人双 11 有什么促销"))
```

看日志应该出现：



```
[混合检索] 本地 Top1 RRF=0.00xx < 阈值 0.020，触发 Web 召回
[WebSearch] 召回 5 条网页结果
```

### 用例 C：Web 服务挂了（降级）

把 `BOCHA_API_KEY` 改错一位再问用例 B：



```
[WebSearch] 调用失败，跳过 Web 召回
```

主流程不崩，退化成原来的两路 RRF。



***

## 6. 后续：换成 MCP server（可选）

等 HTTP 直连跑通后，如果想走 MCP 协议（比如接一个第三方托管的搜索 MCP server），只需要改 `web_search_client.py` 内部：



```
# 伪代码示意：把 _call_bocha 换成 MCP client 调用
from langchain_mcp_adapters.client import MultiServerMCPClient

class WebSearchClient:
    def __init__(self, ...):
        self.client = MultiServerMCPClient({
            "search": {
                "transport": "streamable_http",
                "url": "https://你的-mcp-server/mcp",
                "headers": {"Authorization": "Bearer xxx"},
            }
        })

    async def _load_tools(self):
        self.tools = await self.client.get_tools()

    def search(self, query: str) -> list[Document]:
        # 调用 MCP 的 web_search 工具，结果转 Document
        ...
```

**对外接口 \`search (query) -> list \[Document] 不变，HybridRetriever 和 rag\_service 一行都不用改。**

这就是把 Web 这一路封装成独立 client 的好处。



***

## 7. 你手敲时的检查清单



* [ ] 新建 `app/rag/web_search_client.py`，完整粘贴

* [ ] `hybrid_retriever.py` 顶部 import WebSearchClient

* [ ] `hybrid_retriever.py` `__init__` 追加 4 个参数和赋值

* [ ] `hybrid_retriever.py` `search()` 整体替换成新版本

* [ ] `rag_service.py` import WebSearchClient，`__init__` 里实例化并传参

* [ ] `.env` 加 `BOCHA_API_KEY`

* [ ] 跑用例 A 确认不触发 Web

* [ ] 跑用例 B 确认触发 Web 并返回网页内容

* [ ] 跑用例 C 确认降级不崩

* [ ] 按 2.3 节方法调一次 `web_recall_threshold`