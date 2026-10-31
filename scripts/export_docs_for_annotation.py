"""
导出所有文档的索引和内容预览，用于人工标注测试集。

【学习要点】
1. 评估检索效果必须有"标准答案"（标注数据）
2. 这个脚本把向量库里的所有文档导出成一个可读的文本文件
3. 你看着这个文件，对每个测试问题标注相关文档的 ID（就是这里的序号）

【运行方式】
    python scripts/export_docs_for_annotation.py

【输出】
    scripts/docs_preview.txt —— 每个文档有序号、来源、内容预览
    你标注时直接写序号即可，比如 relevant_doc_ids: [5, 12, 33]
"""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.rag.vector_store import VectorStoreService


def main():
    vs = VectorStoreService()
    docs = vs.get_all_documents()
    print(f"共导出 {len(docs)} 篇文档")

    output_path = os.path.join(os.path.dirname(__file__), "docs_preview.txt")
    with open(output_path, "w", encoding="utf-8") as f:
        f.write(f"知识库文档预览（共 {len(docs)} 篇）\n")
        f.write("=" * 80 + "\n\n")
        for i, doc in enumerate(docs):
            source = doc.metadata.get("source", "未知来源")
            # 只取文件名部分
            source_name = os.path.basename(source) if source else "未知"
            content = doc.page_content.replace("\n", " ")
            f.write(f"【文档ID: {i}】来源: {source_name}\n")
            f.write(f"内容: {content}\n")
            f.write("-" * 80 + "\n")

    print(f"已导出到: {output_path}")
    print("请打开这个文件，对照内容为你的测试问题标注相关文档ID。")


if __name__ == "__main__":
    main()
