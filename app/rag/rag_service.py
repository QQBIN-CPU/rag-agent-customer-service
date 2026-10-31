"""
RAG 总结服务：用户提问 -> 混合检索参考资料 -> 拼接提示词 -> 模型总结回答。

【阶段3升级说明】
原来用纯向量检索（self.retriever.invoke），现在升级为混合检索：
  向量检索 + BM25 关键词检索 → RRF 融合 → Rerank 精排 → Top-3

升级后的检索流程在 app/rag/hybrid_retriever.py 中实现。
"""
from langchain_core.documents import Document
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import PromptTemplate

from app.rag.vector_store import VectorStoreService
from app.rag.bm25_store import BM25Store
from app.rag.reranker import Reranker
from app.rag.hybrid_retriever import HybridRetriever
from app.utils.prompt_loader import load_rag_prompts
from app.model.factory import chat_model
from app.utils.logger_handler import logger
from app.rag.web_search_client import WebSearchClient

def print_prompt(prompt):
    """调试用：打印最终发送给模型的提示词"""
    print("=" * 20)
    print(prompt.to_string())
    print("=" * 20)
    return prompt


class RagSummarizeService(object):
    def __init__(self):
        # ---------- 1. 初始化向量库 ----------
        self.vector_store = VectorStoreService()

        # ---------- 2. 构建 BM25 索引 ----------
        # 从向量库获取所有文档，用同一批文档构建 BM25 关键词索引
        # 这样两路检索的文档集合一致，融合才有意义
        all_docs = self.vector_store.get_all_documents()
        logger.info(f"[RAG服务] 从向量库加载 {len(all_docs)} 篇文档，构建 BM25 索引")
        self.bm25_store = BM25Store(all_docs)

        # ---------- 3. 初始化 Reranker ----------
        self.reranker = Reranker()
        #新增：web搜索客户端
        from app.core.config import settings
        bocha_key = settings.bocha_api_key
        web_client = WebSearchClient(api_key=bocha_key) if bocha_key else None
        if web_client:
            logger.info("[RAG服务] Web 召回已启用（条件式触发）")
        else:
            logger.warning("[RAG服务] 未配置 BOCHA_API_KEY，Web 召回已禁用")
        # ---------- 4. 组装混合检索器 ----------
        self.hybrid_retriever = HybridRetriever(
            vector_store=self.vector_store,
            bm25_store=self.bm25_store,
            reranker=self.reranker,
            vector_top_k=20,      # 向量召回 20 条
            bm25_top_k=20,        # BM25 召回 20 条
            rerank_candidates=30, # 送 Rerank 30 条
            final_top_k=3,        # 最终返回 3 条
            web_search_client=web_client,
            web_weight=0.5,
            web_recall_threshold=0.0320,
            web_top_k=5,
        )

        # 保留原来的 retriever 作为备用（纯向量检索，方便对比）
        self.retriever = self.vector_store.get_retriever()

        # ---------- 5. 初始化 LLM 链 ----------
        self.prompt_text = load_rag_prompts()
        self.prompt_template = PromptTemplate.from_template(self.prompt_text)
        self.model = chat_model
        self.chain = self._init_chain()

    def _init_chain(self):
        chain = self.prompt_template | print_prompt | self.model | StrOutputParser()
        return chain

    def retriever_docs(self, query: str) -> list[Document]:
        """
        检索相关文档（使用混合检索）。

        【升级点】
        原来：self.retriever.invoke(query) —— 纯向量检索 Top-3
        现在：self.hybrid_retriever.search(query) —— 混合检索 + Rerank Top-3

        如果你想对比效果，可以临时改成：
            return self.retriever.invoke(query)  # 纯向量
        和混合检索的结果对比。
        """
        return self.hybrid_retriever.search(query)

    def rag_summarize(self, query: str) -> str:
        """
        RAG 问答：检索文档 → 拼提示词 → LLM 生成回答。
        """
        context_docs = self.retriever_docs(query)
        context = ""
        counter = 0
        for doc in context_docs:
            counter += 1
            context += f"【参考资料{counter}】: 参考资料：{doc.page_content} | 参考元数据：{doc.metadata}\n"
        return self.chain.invoke(
            {
                "input": query,
                "context": context,
            }
        )


if __name__ == '__main__':

    rag = RagSummarizeService()
    print(rag.rag_summarize("小米的扫地机器人那一款式好用"))
