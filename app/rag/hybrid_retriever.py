"""
混合检索器：向量检索 + BM25 关键词检索 → RRF 融合 → Rerank 精排

【学习要点】
1. 混合检索的完整流程：
   用户问题
      │
      ├──→ 向量检索（语义匹配）→ Top-20
      │
      └──→ BM25 检索（关键词匹配）→ Top-20
                 │
                 ↓
           合并去重（两路结果可能有重复）
                 │
                 ↓
           RRF 融合排序（用排名算总分，不是直接加分数）
                 │
                 ↓
           取 Top-30 候选（太多了 Rerank 慢，太少了可能漏）
                 │
                 ↓
           Rerank 精排（交叉编码器精确打分）
                 │
                 ↓
           Top-3 最终文档 → 拼提示词给 LLM

2. 为什么用 RRF 而不是直接加分数？
   - 向量检索的分数是余弦相似度（0~1）或欧氏距离
   - BM25 的分数是整数（可能是 0~几十）
   - 两者量纲不同，直接加会被 BM25 的大分数主导
   - RRF 用排名（第1名、第2名...）而不是分数，消除了量纲差异
   - 公式：score = 1/(k + rank)，k=60 是经验值

3. 为什么要先融合再 Rerank？
   - 向量和 BM25 各召回 20 条，合并后可能 30+ 条
   - 全部丢给 Rerank 太慢（每条都要跑一次模型）
   - 先用 RRF 粗排到 30 条，再用 Rerank 精排到 3 条
   - 这就是"粗排 + 精排"的两阶段检索架构，搜索引擎都是这么做的

4. 去重策略：
   - 向量检索和 BM25 检索可能返回同一条文档
   - 用文档内容（page_content）做唯一标识去重
   - 同一条文档如果两路都召回了，它会有两个排名，RRF 分数会更高
     （这正是我们想要的：两个检索器都觉得好的文档，应该排更前）
"""
from typing import List, Dict, Any

from langchain_core.documents import Document

from app.rag.vector_store import VectorStoreService
from app.rag.bm25_store import BM25Store
from app.rag.reranker import Reranker
from app.rag.web_search_client import WebSearchClient
from app.utils.logger_handler import logger


class HybridRetriever:
    """
    混合检索器。

    组合向量检索、BM25 检索、RRF 融合、Rerank 精排。

    用法：
            web_recall_threshold=0.0320,
        bm25_store = BM25Store(vector_store.get_all_documents())
        reranker = Reranker()
        hybrid = HybridRetriever(vector_store, bm25_store, reranker)
        docs = hybrid.search("用户问题")
    """

    def __init__(
        self,
        vector_store: VectorStoreService,
        bm25_store: BM25Store,
        reranker: Reranker,
        vector_top_k: int = 20,      # 向量检索召回数量
        bm25_top_k: int = 20,        # BM25 检索召回数量
        rerank_candidates: int = 30, # 送进 Rerank 的候选数量
        final_top_k: int = 3,        # 最终返回数量
        rrf_k: int = 60,             # RRF 融合的 k 参数
        web_search_client:WebSearchClient|None=None, #传None则不启用Web路
        web_weight:float=0.5,   #web路在rrf里的权重
        web_recall_threshold:float=0.0320,  #本地top1rrf分数低于此值才触发web搜索
        web_top_k:int=5,             #web召回条数

    ):
        """
        初始化混合检索器。

        参数说明（都是可调的超参数，效果不好可以调）：
            vector_top_k：向量检索召回多少条，越大召回率越高但噪音越多
            bm25_top_k：BM25 检索召回多少条
            rerank_candidates：送进 Rerank 的候选数，越大越准但越慢
            final_top_k：最终返回给 LLM 的文档数
            rrf_k：RRF 融合的 k，越大排名差异越平滑，60 是业界常用值
        """
        self.vector_store = vector_store
        self.bm25_store = bm25_store
        self.reranker = reranker
        self.vector_top_k = vector_top_k
        self.bm25_top_k = bm25_top_k
        self.rerank_candidates = rerank_candidates
        self.final_top_k = final_top_k
        self.rrf_k = rrf_k
        self.web_search_client = web_search_client
        self.web_weight = web_weight
        self.web_recall_threshold = web_recall_threshold
        self.web_top_k = web_top_k

    def search(self, query: str) -> List[Document]:
        """
        执行混合检索，返回最相关的 Top-K 文档。

        参数：
            query：用户问题
        返回：
            最终文档列表（已按相关性排序）
        """
        logger.info(f"[混合检索] 查询: {query}")

        # ============================================================
        # 第一步：两路召回
        # ============================================================

        # --- 向量检索（语义匹配）---
        # 返回 [(Document, score), ...]，按相似度从高到低
        vector_results = self.vector_store.search_with_scores(query, k=self.vector_top_k)
        logger.info(f"[混合检索] 向量检索召回 {len(vector_results)} 条")

        # --- BM25 检索（关键词匹配）---
        # 返回 [(Document, score), ...]，按 BM25 分数从高到低
        bm25_results = self.bm25_store.search(query, k=self.bm25_top_k)
        logger.info(f"[混合检索] BM25 检索召回 {len(bm25_results)} 条")

        # ============================================================
        # 第二步：RRF 融合排序
        # ============================================================
        # 用字典合并两路结果，key 是文档内容，value 是 {doc, vector_rank, bm25_rank}
        # 用内容做 key 来去重（同一条文档两路都召回时合并）
        fused: Dict[str, Dict[str, Any]] = {}

        # 记录向量检索的排名（rank 从 1 开始）
        for rank, (doc, _score) in enumerate(vector_results, start=1):
            key = doc.page_content
            if key not in fused:
                fused[key] = {"doc": doc, "vector_rank": rank, "bm25_rank": None}
            else:
                fused[key]["vector_rank"] = rank

        # 记录 BM25 检索的排名
        for rank, (doc, _score) in enumerate(bm25_results, start=1):
            key = doc.page_content
            if key not in fused:
                fused[key] = {"doc": doc, "vector_rank": None, "bm25_rank": rank}
            else:
                fused[key]["bm25_rank"] = rank

        # 计算 RRF 分数
        # score = 1/(k + vector_rank) + 1/(k + bm25_rank)
        # 只在一路出现的文档，另一路的排名视为无穷大（那项为 0）
        for item in fused.values():
            score = 0.0
            if item["vector_rank"] is not None:
                score += 1.0 / (self.rrf_k + item["vector_rank"])
            if item["bm25_rank"] is not None:
                score += 1.0 / (self.rrf_k + item["bm25_rank"])
            item["rrf_score"] = score

        # 按 RRF 分数降序排序
        sorted_items = sorted(fused.values(), key=lambda x: x["rrf_score"], reverse=True)
        #判断是否需要触发web第三路
        top1_local_score=sorted_items[0]["rrf_score"]if sorted_items else 0.0
        need_web=(
            self.web_search_client is not None
            and top1_local_score < self.web_recall_threshold
        )
        web_docs: list[Document] = []
        if need_web:
            logger.info(
            f"[混合检索] 本地 Top1 RRF={top1_local_score:.4f} < 阈值 "
            f"{self.web_recall_threshold}，触发 Web 召回"
            )
            web_docs = self.web_search_client.search(query)
            if web_docs:
                logger.info(f"[混合检索] Web 召回 {len(web_docs)} 条，直接送 Rerank")
        else:
            if sorted_items:
                logger.info(
                    f"[混合检索] 本地 Top1 RRF={top1_local_score:.4f} >= 阈值，不触发 Web"
                )

        # ============================================================
        # 第三步：本地 RRF 候选 + Web 结果，一起送 Rerank
        # ============================================================
        # Web 结果不参与 RRF 排序（量纲和本地两路不可比），直接追加到候选末尾，
        # 由 Rerank(cross-encoder) 根据 query 相关性统一打分——
        # Web 真相关就浮上来，不相关就被压下去。
        local_take = max(0, self.rerank_candidates - len(web_docs))
        local_candidates = [item["doc"] for item in sorted_items[:local_take]]
        candidates = local_candidates + web_docs
        logger.info(
            f"[混合检索] 送 Rerank 候选 {len(candidates)} 条"
            f"（本地 {len(local_candidates)} + Web {len(web_docs)}）"
        )

        # ============================================================
        # 第四步：Rerank 精排
        # ============================================================
        final_docs = self.reranker.rerank(query, candidates, top_k=self.final_top_k)
        logger.info(f"[混合检索] 最终返回 {len(final_docs)} 条")

        return final_docs

    def search_debug(self, query: str) -> Dict[str, Any]:
        """
        调试版检索：返回每一步的详细结果，用于对比分析。

        和 search() 的区别：不只是返回最终文档，还返回中间结果，
        方便你对比纯向量、纯 BM25、融合后、Rerank 后的差异。

        返回：
            {
                "query": 查询,
                "vector_results": [(doc, score), ...],
                "bm25_results": [(doc, score), ...],
                "fused_results": [{doc, vector_rank, bm25_rank, rrf_score}, ...],
                "final_results": [doc, ...],
            }
        """
        # 向量检索
        vector_results = self.vector_store.search_with_scores(query, k=self.vector_top_k)

        # BM25 检索
        bm25_results = self.bm25_store.search(query, k=self.bm25_top_k)

        # RRF 融合（和 search 里一样）
        fused: Dict[str, Dict[str, Any]] = {}
        for rank, (doc, score) in enumerate(vector_results, start=1):
            key = doc.page_content
            fused[key] = {"doc": doc, "vector_rank": rank, "vector_score": float(score), "bm25_rank": None, "bm25_score": None}
        for rank, (doc, score) in enumerate(bm25_results, start=1):
            key = doc.page_content
            if key in fused:
                fused[key]["bm25_rank"] = rank
                fused[key]["bm25_score"] = float(score)
            else:
                fused[key] = {"doc": doc, "vector_rank": None, "vector_score": None, "bm25_rank": rank, "bm25_score": float(score)}

        for item in fused.values():
            s = 0.0
            if item["vector_rank"] is not None:
                s += 1.0 / (self.rrf_k + item["vector_rank"])
            if item["bm25_rank"] is not None:
                s += 1.0 / (self.rrf_k + item["bm25_rank"])
            item["rrf_score"] = s

        sorted_items = sorted(fused.values(), key=lambda x: x["rrf_score"], reverse=True)
        candidates = [item["doc"] for item in sorted_items[:self.rerank_candidates]]
        final_docs = self.reranker.rerank(query, candidates, top_k=self.final_top_k)

        return {
            "query": query,
            "vector_results": vector_results,
            "bm25_results": bm25_results,
            "fused_results": sorted_items,
            "final_results": final_docs,
        }

if __name__ == '__main__':

    # 1. 初始化向量库
    vector_store = VectorStoreService()
    all_docs = vector_store.get_all_documents()
    # 2. 构建 BM25 索引
    bm25_store = BM25Store(all_docs)
    # 3. 初始化 Reranker
    reranker = Reranker()
    # 4. 组装混合检索器
    hybrid = HybridRetriever(
        vector_store=vector_store,
        bm25_store=bm25_store,
        reranker=reranker,
        vector_top_k=20,
        bm25_top_k=20,
        rerank_candidates=30,
        final_top_k=3,
    )
   # a = hybrid.search_debug("小户型怎么选扫地机器人")
    known_questions = [
        "小户型怎么选扫地机器人",
        "扫拖一体机器人的保修范围包括拖地模组吗",
        "为什么叫‘扫地机器人’而不是‘吸尘机器人’？",
        "扫地机器人是如何实现自主导航的？",
        "机器人找不到充电座",
        "机器人工作时噪音过大",
        "扫地机器人能清扫哪些类型的地面？",
        "不同地面清洁效果不一致怎么处理？",
        "驱动轮打滑、不转怎么处理？",
        "定点清扫功能不精准怎么处理？",
    ]
    for q in known_questions:
        debug = hybrid.search_debug(q)
        top1 = debug["fused_results"][0]["rrf_score"] if debug["fused_results"] else 0
        print(f"{top1:.4f}  {q}")