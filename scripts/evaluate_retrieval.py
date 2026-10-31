"""
检索效果评估脚本：纯向量 vs 混合检索+RRF vs 混合检索+RRF+Rerank

【学习要点】
1. 检索系统的 4 个核心评估指标：
   - Recall@K（召回率）：相关文档中被检索出的比例
   - Precision@K（精确率）：检索结果中相关文档的比例
   - Hit Rate@K（命中率）：Top-K 中至少有1篇相关的问题占比
   - MRR（平均倒数排名）：第一个相关文档排名的倒数的平均值

2. 评估流程：
   - 加载人工标注的测试集（问题 + 相关文档ID列表）
   - 对每个问题用三种方式检索
   - 计算每种方式的 4 个指标
   - 输出对比表格，看提升了多少

3. 文档ID说明：
   - ID 是 get_all_documents() 返回列表中的索引（从0开始）
   - 和 export_docs_for_annotation.py 导出的序号一致

【运行方式】
    # 第一步：导出文档预览，人工标注
    python scripts/export_docs_for_annotation.py

    # 第二步：创建测试集文件 scripts/test_queries.json，格式：
    # [
    #   {"query": "问题1", "relevant_doc_ids": [5, 12]},
    #   {"query": "问题2", "relevant_doc_ids": [33, 45, 67]}
    # ]

    # 第三步：运行评估
    python scripts/evaluate_retrieval.py
"""
import sys
import os
import json
from typing import List, Dict, Set

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.rag.vector_store import VectorStoreService
from app.rag.bm25_store import BM25Store
from app.rag.reranker import Reranker
from app.rag.hybrid_retriever import HybridRetriever


class RetrievalEvaluator:
    """检索效果评估器"""

    def __init__(self, top_k: int = 3):
        self.top_k = top_k

        # 初始化组件
        self.vector_store = VectorStoreService()
        self.all_docs = self.vector_store.get_all_documents()
        self.bm25_store = BM25Store(self.all_docs)
        self.reranker = Reranker()
        self.hybrid = HybridRetriever(
            vector_store=self.vector_store,
            bm25_store=self.bm25_store,
            reranker=self.reranker,
            vector_top_k=20,
            bm25_top_k=20,
            rerank_candidates=30,
            final_top_k=top_k,
        )

        # 建立文档内容到索引的映射（用于判断检索结果的ID）
        self.doc_content_to_id = {}
        for i, doc in enumerate(self.all_docs):
            self.doc_content_to_id[doc.page_content] = i

        # 分类别评估结果，evaluate() 执行后填充
        self.category_results = {}

    def _get_doc_ids(self, docs: list) -> Set[int]:
        """从文档列表中提取文档ID集合"""
        ids = set()
        for doc in docs:
            did = self.doc_content_to_id.get(doc.page_content)
            if did is not None:
                ids.add(did)
        return ids

    def _get_first_relevant_rank(self, docs: list, relevant_ids: Set[int]) -> int:
        """
        获取第一个相关文档的排名（从1开始）。
        如果没有相关文档，返回一个很大的数（倒数为0）。
        """
        for rank, doc in enumerate(docs, start=1):
            did = self.doc_content_to_id.get(doc.page_content)
            if did in relevant_ids:
                return rank
        return 999999

    def evaluate_query(self, query: str, relevant_ids: Set[int]) -> Dict[str, float]:
        """
        对单个问题评估，返回三种检索方式的指标。

        返回：
            {
                "vector": {"recall": ..., "precision": ..., "hit": ..., "mrr": ...},
                "hybrid_rrf": {...},
                "hybrid_rerank": {...}
            }
        """
        results = {}

        # ---------- 方式1：纯向量检索 ----------
        vector_docs = [doc for doc, _ in self.vector_store.search_with_scores(query, k=self.top_k)]
        results["vector"] = self._calc_metrics(vector_docs, relevant_ids)

        # ---------- 方式2：混合检索+RRF（不经过Rerank）----------
        # 用 search_debug 获取融合结果，取前 top_k 条（跳过 Rerank）
        debug_info = self.hybrid.search_debug(query)
        hybrid_docs = [item["doc"] for item in debug_info["fused_results"][:self.top_k]]
        results["hybrid_rrf"] = self._calc_metrics(hybrid_docs, relevant_ids)

        # ---------- 方式3：混合检索+RRF+Rerank ----------
        rerank_docs = debug_info["final_results"]  # 已经是 top_k 条
        results["hybrid_rerank"] = self._calc_metrics(rerank_docs, relevant_ids)

        return results

    def _calc_metrics(self, docs: list, relevant_ids: Set[int]) -> Dict[str, float]:
        """计算一组检索结果的 4 个指标"""
        retrieved_ids = self._get_doc_ids(docs)
        relevant_retrieved = retrieved_ids & relevant_ids  # 交集

        # Recall@K：相关文档中被检索出的比例
        recall = len(relevant_retrieved) / len(relevant_ids) if relevant_ids else 0.0

        # Precision@K：检索结果中相关的比例
        precision = len(relevant_retrieved) / len(docs) if docs else 0.0

        # Hit Rate@K：是否至少有1篇相关（0或1）
        hit = 1.0 if len(relevant_retrieved) > 0 else 0.0

        # MRR：第一个相关文档排名的倒数
        first_rank = self._get_first_relevant_rank(docs, relevant_ids)
        mrr = 1.0 / first_rank if first_rank != 999999 else 0.0

        return {
            "recall": recall,
            "precision": precision,
            "hit": hit,
            "mrr": mrr,
            "retrieved_ids": sorted(retrieved_ids),
            "relevant_retrieved": sorted(relevant_retrieved),
        }

    def evaluate(self, test_queries: List[Dict]) -> Dict[str, Dict[str, float]]:
        """
        对所有测试问题评估，返回三种方式的平均指标。
        同时按 category（error_code/semantic/hybrid）分组统计。

        返回：
            {
                "vector": {"recall": 平均, "precision": 平均, "hit_rate": 平均, "mrr": 平均},
                "hybrid_rrf": {...},
                "hybrid_rerank": {...}
            }
            分类别结果通过 self.category_results 获取
        """
        # 累积每个方式的指标（整体）
        accumulators = {
            "vector": {"recall": 0, "precision": 0, "hit": 0, "mrr": 0},
            "hybrid_rrf": {"recall": 0, "precision": 0, "hit": 0, "mrr": 0},
            "hybrid_rerank": {"recall": 0, "precision": 0, "hit": 0, "mrr": 0},
        }

        # 按类别累积：category_accumulators[category][method][metric]
        category_accumulators = {}
        category_counts = {}

        total = len(test_queries)
        print(f"\n开始评估 {total} 个测试问题...\n")

        for i, item in enumerate(test_queries, 1):
            query = item["query"]
            relevant_ids = set(item["relevant_doc_ids"])
            category = item.get("category", "unknown")
            print(f"[{i}/{total}] [{category}] {query}")

            metrics = self.evaluate_query(query, relevant_ids)

            # 整体累积
            for method in accumulators:
                for metric in ["recall", "precision", "hit", "mrr"]:
                    accumulators[method][metric] += metrics[method][metric]

            # 分类别累积
            if category not in category_accumulators:
                category_accumulators[category] = {
                    "vector": {"recall": 0, "precision": 0, "hit": 0, "mrr": 0},
                    "hybrid_rrf": {"recall": 0, "precision": 0, "hit": 0, "mrr": 0},
                    "hybrid_rerank": {"recall": 0, "precision": 0, "hit": 0, "mrr": 0},
                }
                category_counts[category] = 0
            for method in accumulators:
                for metric in ["recall", "precision", "hit", "mrr"]:
                    category_accumulators[category][method][metric] += metrics[method][metric]
            category_counts[category] += 1

            # 打印单个问题的命中情况
            for method in ["vector", "hybrid_rrf", "hybrid_rerank"]:
                m = metrics[method]
                hit_str = "✓" if m["hit"] else "✗"
                print(f"    {method:15s} 命中:{hit_str} 召回:{m['recall']:.2f} 精确:{m['precision']:.2f} MRR:{m['mrr']:.2f}  检索到:{m['retrieved_ids']} 相关命中:{m['relevant_retrieved']}")

        # 计算整体平均值
        averages = {}
        for method in accumulators:
            averages[method] = {
                "recall": accumulators[method]["recall"] / total,
                "precision": accumulators[method]["precision"] / total,
                "hit_rate": accumulators[method]["hit"] / total,
                "mrr": accumulators[method]["mrr"] / total,
            }

        # 计算分类别平均值
        self.category_results = {}
        for cat, cat_acc in category_accumulators.items():
            count = category_counts[cat]
            self.category_results[cat] = {}
            for method in cat_acc:
                self.category_results[cat][method] = {
                    "recall": cat_acc[method]["recall"] / count,
                    "precision": cat_acc[method]["precision"] / count,
                    "hit_rate": cat_acc[method]["hit"] / count,
                    "mrr": cat_acc[method]["mrr"] / count,
                }
            self.category_results[cat]["_count"] = count

        return averages


def print_comparison(averages: Dict[str, Dict[str, float]]):
    """打印三种方式的对比表格"""
    print("\n" + "=" * 80)
    print("  检索效果对比结果（平均值）")
    print("=" * 80)

    methods = [
        ("vector", "纯向量检索"),
        ("hybrid_rrf", "混合检索+RRF"),
        ("hybrid_rerank", "混合+RRF+Rerank"),
    ]

    # 表头
    print(f"{'检索方式':<20} {'Recall@3':>10} {'Precision@3':>12} {'Hit Rate@3':>12} {'MRR':>8}")
    print("-" * 80)

    for method_key, method_name in methods:
        m = averages[method_key]
        print(f"{method_name:<20} {m['recall']:>10.2%} {m['precision']:>12.2%} {m['hit_rate']:>12.2%} {m['mrr']:>8.4f}")

    print("-" * 80)

    # 计算提升幅度
    base = averages["vector"]
    for method_key, method_name in methods[1:]:
        m = averages[method_key]
        recall_gain = (m["recall"] - base["recall"]) / base["recall"] * 100 if base["recall"] > 0 else 0
        precision_gain = (m["precision"] - base["precision"]) / base["precision"] * 100 if base["precision"] > 0 else 0
        hit_gain = (m["hit_rate"] - base["hit_rate"]) / base["hit_rate"] * 100 if base["hit_rate"] > 0 else 0
        mrr_gain = (m["mrr"] - base["mrr"]) / base["mrr"] * 100 if base["mrr"] > 0 else 0
        print(f"\n{method_name} 相比纯向量的提升：")
        print(f"  Recall:    {base['recall']:.2%} → {m['recall']:.2%}  ({recall_gain:+.1f}%)")
        print(f"  Precision: {base['precision']:.2%} → {m['precision']:.2%}  ({precision_gain:+.1f}%)")
        print(f"  Hit Rate:  {base['hit_rate']:.2%} → {m['hit_rate']:.2%}  ({hit_gain:+.1f}%)")
        print(f"  MRR:       {base['mrr']:.4f} → {m['mrr']:.4f}  ({mrr_gain:+.1f}%)")

    print("\n" + "=" * 80)


def print_category_comparison(category_results: Dict):
    """按问题类别分别打印三种检索方式的对比，验证BM25/向量各自的强项"""
    category_names = {
        "error_code": "错误码/精确关键词类（BM25强项）",
        "semantic": "语义类（向量强项）",
        "hybrid": "混合类",
    }
    methods = [
        ("vector", "纯向量检索"),
        ("hybrid_rrf", "混合检索+RRF"),
        ("hybrid_rerank", "混合+RRF+Rerank"),
    ]

    for cat_key, cat_label in category_names.items():
        if cat_key not in category_results:
            continue
        cat_data = category_results[cat_key]
        count = cat_data["_count"]

        print(f"\n{'=' * 80}")
        print(f"  分类别结果：{cat_label}（{count}个问题）")
        print(f"{'=' * 80}")
        print(f"{'检索方式':<20} {'Recall@3':>10} {'Precision@3':>12} {'Hit Rate@3':>12} {'MRR':>8}")
        print("-" * 80)

        for method_key, method_name in methods:
            m = cat_data[method_key]
            print(f"{method_name:<20} {m['recall']:>10.2%} {m['precision']:>12.2%} {m['hit_rate']:>12.2%} {m['mrr']:>8.4f}")

        print("-" * 80)

        # 输出关键结论：该类别下最优方案
        best_method = max(
            methods,
            key=lambda x: cat_data[x[0]]["recall"] + cat_data[x[0]]["mrr"]
        )
        print(f"  该类别综合最优：{best_method[1]}")

    print(f"\n{'=' * 80}")


def main():
    # 加载测试集
    test_file = os.path.join(os.path.dirname(__file__), "test_queries.json")
    if not os.path.exists(test_file):
        print(f"错误：测试集文件不存在: {test_file}")
        print("\n请先：")
        print("  1. 运行 python scripts/export_docs_for_annotation.py 导出文档预览")
        print("  2. 创建 scripts/test_queries.json，格式：")
        print('     [{"query": "问题", "relevant_doc_ids": [1, 5, 12]}]')
        return

    with open(test_file, "r", encoding="utf-8") as f:
        test_queries = json.load(f)

    print(f"加载测试集：{len(test_queries)} 个问题")

    # 运行评估
    evaluator = RetrievalEvaluator(top_k=3)
    averages = evaluator.evaluate(test_queries)

    # 打印整体对比
    print_comparison(averages)

    # 打印分类别对比
    print_category_comparison(evaluator.category_results)


if __name__ == "__main__":
    main()
