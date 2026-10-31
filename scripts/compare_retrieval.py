"""
检索效果对比脚本：纯向量检索 vs 混合检索+Rerank

【学习要点】
1. 这个脚本不调用 LLM，只对比"检索阶段"的结果
2. 用不同类型的问题测试，看两种检索方式各自的优劣
3. 打印每一步的详细结果，方便理解混合检索的工作原理

【运行方式】
    python scripts/compare_retrieval.py

【输出】
    对每个测试问题，打印：
    - 纯向量检索 Top-5
    - BM25 检索 Top-5
    - RRF 融合后 Top-5
    - Rerank 精排后 Top-3
    你可以直观对比哪种方式召回的文档更相关
"""
import sys
import os

# 把项目根目录加入 path，方便 import
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.rag.vector_store import VectorStoreService
from app.rag.bm25_store import BM25Store
from app.rag.reranker import Reranker
from app.rag.hybrid_retriever import HybridRetriever


def print_doc_list(title, docs, max_show=5):
    """打印文档列表，带序号和内容摘要"""
    print(f"\n{'='*60}")
    print(f"  {title}")
    print(f"{'='*60}")
    for i, doc in enumerate(docs[:max_show], 1):
        content = doc.page_content.replace("\n", " ")[:80]
        print(f"  [{i}] {content}...")
        if hasattr(doc, 'metadata') and doc.metadata:
            meta = {k: v for k, v in doc.metadata.items() if k in ('source', 'rerank_score')}
            if meta:
                print(f"      元数据: {meta}")
    if len(docs) > max_show:
        print(f"  ... 还有 {len(docs) - max_show} 条")


def main():
    print("正在初始化检索组件...")

    # 1. 初始化向量库
    vector_store = VectorStoreService()
    all_docs = vector_store.get_all_documents()
    print(f"向量库共有 {len(all_docs)} 篇文档")

    if len(all_docs) == 0:
        print("错误：向量库为空，请先运行 python -m app.rag.vector_store 构建知识库")
        return

    # 2. 构建 BM25 索引
    bm25_store = BM25Store(all_docs)

    print(f"BM25 索引构建完成，共 {len(bm25_store)} 篇文档")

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

    # ---------- 测试问题（覆盖不同类型）----------
    test_queries = [
        "小户型适合哪些扫地机器人",        # 语义型问题
        "X100 Pro 报错 E03 怎么办",        # 型号+错误码（关键词型）
        "滤网多久换一次",                   # 零件+周期（关键词型）
        "扫地机器人连不上WiFi",             # 常见故障（语义型）
    ]

    for query in test_queries:
        print(f"\n\n{'#'*70}")
        print(f"# 测试问题: {query}")
        print(f"{'#'*70}")

        # --- 纯向量检索 Top-5 ---
        vector_results = vector_store.search_with_scores(query, k=5)
        vector_docs = [doc for doc, _ in vector_results]
        print_doc_list("【1. 纯向量检索 Top-5】", vector_docs)

        # --- BM25 检索 Top-5 ---
        bm25_results = bm25_store.search(query, k=5)
        bm25_docs = [doc for doc, _ in bm25_results]
        print_doc_list("【2. BM25 关键词检索 Top-5】", bm25_docs)

        # --- 混合检索（RRF融合 + Rerank）---
        # 用 search_debug 获取每一步的详细结果
        debug_info = hybrid.search_debug(query)

        # RRF 融合后 Top-5
        fused_docs = [item["doc"] for item in debug_info["fused_results"][:5]]
        print_doc_list("【3. RRF 融合后 Top-5】", fused_docs)

        # Rerank 最终 Top-3
        final_docs = debug_info["final_results"]
        print_doc_list("【4. Rerank 精排后 Top-3（最终结果）】", final_docs)

        # 打印融合详情（前3条的排名和分数）
        print(f"\n  --- 融合详情（前3条）---")
        for i, item in enumerate(debug_info["fused_results"][:3], 1):
            v_rank = item["vector_rank"] or "-"
            b_rank = item["bm25_rank"] or "-"
            content = item["doc"].page_content.replace("\n", " ")[:50]
            print(f"  [{i}] 向量排名:{v_rank} BM25排名:{b_rank} RRF分:{item['rrf_score']:.4f}")
            print(f"      {content}...")

    print("\n\n" + "="*60)
    print("对比完成！观察上面的结果，思考：")
    print("  1. 哪些问题纯向量检索效果好？哪些 BM25 效果好？")
    print("  2. 融合后的结果是否综合了两者的优点？")
    print("  3. Rerank 后的排序和融合后的排序有什么不同？")
    print("="*60)


if __name__ == "__main__":
    main()
