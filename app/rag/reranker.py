"""
Rerank 重排序器（DashScope Rerank API）

【学习要点】
1. 为什么需要 Rerank？
   - 混合检索召回了 30 条候选文档，但不能全给 LLM（上下文太长、噪音多）
   - 需要再精筛一次，选出最相关的 Top-3
   - Rerank 用交叉编码器，把"问题+文档"一起输入模型，直接输出相关性分数

2. 向量检索 vs Rerank 的本质区别：
   - 向量检索（双塔）：问题和文档分别编码成向量，再算余弦相似度
     优点：快，文档向量可预计算缓存
     缺点：精度一般，因为编码时问题和文档没有交互
   - Rerank（交叉编码器）：问题和文档拼在一起输入模型，直接输出分数
     优点：精度高，能捕捉问题和文档的细粒度匹配
     缺点：慢，每条候选都要跑一次模型
   - 所以 Rerank 只用于最后一步精排：从 30 条里选 Top-3

3. DashScope Rerank API：
   - 模型：gte-rerank（通用文本重排）
   - 输入：query + documents 列表
   - 输出：每条文档的 relevance_score（0~1，越大越相关）
   - 和通义千问用同一个 API Key，直接复用

4. 为什么不直接用向量分数排序？
   - 向量分数是语义相似度，Rerank 分数是"问题-文档匹配度"
   - 比如问题"X100 Pro 报错 E03"，文档里含"E03"但语义不完全一致
   - 向量可能给低分，但 Rerank 能识别出关键词匹配的重要性，给高分
"""
import os
from typing import List, Optional

from dashscope import TextReRank
from langchain_core.documents import Document

from app.utils.logger_handler import logger


class Reranker:
    """
    Rerank 重排序器。

    用法：
        reranker = Reranker()
        results = reranker.rerank("用户问题", [doc1, doc2, doc3], top_k=3)
    """

    def __init__(self, model: str = "gte-rerank-v2", api_key: Optional[str] = None):
        """
        初始化 Reranker。

        参数：
            model：Rerank 模型名，默认 gte-rerank
            api_key：DashScope API Key，默认从环境变量 DASHSCOPE_API_KEY 读取
        """
        self.model = model
        self.api_key = api_key or os.getenv("DASHSCOPE_API_KEY", "")

    def rerank(self, query: str, documents: List[Document], top_k: int = 3) -> List[Document]:
        """
        对候选文档进行重排序，返回最相关的 Top-K。

        【流程】
        1. 把 Document 对象的 page_content 提取成字符串列表
        2. 调用 DashScope Rerank API，传入 query + documents
        3. API 返回每条文档的相关性分数和排名
        4. 按排名重新排序，取 Top-K

        参数：
            query：用户问题
            documents：候选文档列表（来自混合检索的融合结果）
            top_k：返回数量
        返回：
            重排序后的 Top-K 文档列表
        """
        if not documents:
            return []

        # 如果候选数量 <= top_k，不用重排，直接返回
        if len(documents) <= top_k:
            return documents

        # ---------- 1. 提取文档内容 ----------
        # TextReRank 需要字符串列表，从 Document 对象里取 page_content
        doc_texts = [doc.page_content for doc in documents]

        try:
            # ---------- 2. 调用 DashScope Rerank API ----------
            # model：模型名
            # query：用户问题
            # documents：文档内容列表
            # top_n：返回前 N 条
            # return_documents：是否返回文档内容（我们不需要，用 index 映射回原文档）
            response = TextReRank.call(
                model=self.model,
                query=query,
                documents=doc_texts,
                top_n=top_k,
                return_documents=False,
                api_key=self.api_key,
            )

            # ---------- 3. 检查响应状态 ----------
            # DashScope API 用 status_code 表示状态，200 表示成功
            if response.status_code != 200:
                logger.error(f"[Rerank] API 调用失败: {response.status_code} - {response.message}")
                return self._fallback(documents, top_k)

            # ---------- 4. 解析返回结果 ----------
            # response.output.results 是一个列表，每个元素有：
            #   - index：文档在原始列表中的索引
            #   - relevance_score：相关性分数（0~1）
            # 结果已经按分数从高到低排好序了
            results = response.output.results

            # ---------- 5. 按排名映射回原 Document 对象 ----------
            # 用 index 从原始 documents 列表里取对应的 Document
            reranked_docs = []
            for item in results:
                idx = item.index  # 原始文档的索引
                score = item.relevance_score
                doc = documents[idx]
                # 把 rerank 分数存到 metadata 里，方便调试和后续分析
                doc.metadata["rerank_score"] = round(score, 4)
                reranked_docs.append(doc)

            logger.info(
                f"[Rerank] 输入 {len(documents)} 条，输出 {len(reranked_docs)} 条，"
                f"Top1 分数: {results[0].relevance_score:.4f}"
            )
            return reranked_docs

        except Exception as e:
            # ---------- 6. 异常降级 ----------
            # API 调用失败时，不中断整个流程，返回原始文档的前 top_k 条
            # 生产环境可以加告警，学习阶段打印日志即可
            logger.error(f"[Rerank] 调用异常: {e}", exc_info=True)
            return self._fallback(documents, top_k)

    def _fallback(self, documents: List[Document], top_k: int) -> List[Document]:
        """
        降级方案：Rerank API 不可用时，直接返回前 top_k 条。

        【学习要点】
        - 生产系统必须有降级机制，不能因为一个辅助服务挂了就整体不可用
        - 这里简单返回前 top_k 条（混合检索已经按 RRF 排过序了，前几条质量也不错）
        - 更完善的降级可以用向量分数做二次排序
        """
        logger.warning(f"[Rerank] 降级：直接返回前 {top_k} 条")
        return documents[:top_k]
