"""
向量库服务：封装 Chroma 的初始化、文档入库（带 MD5 去重）与检索器获取。
"""
import os

from langchain_chroma import Chroma
from langchain_core.documents import Document

from app.utils.config_handler import chroma_conf
from app.model.factory import embed_model
from app.utils.path_tool import get_abs_path
from app.utils.file_handler import pdf_loader, txt_loader, listdir_with_allowed_type, get_file_md5_hex
from app.utils.logger_handler import logger
from app.rag.qa_splitter import StructuredChunker


class VectorStoreService:
    def __init__(self):
        self.vector_store = Chroma(
            collection_name=chroma_conf["collection_name"],
            embedding_function=embed_model,
            persist_directory=get_abs_path(chroma_conf["persist_directory"]),
        )
        # 结构化分块器：按编号条目切分，保证问答对完整，不被拆散
        # 原来用 RecursiveCharacterTextSplitter(chunk_size=200) 按字符盲切，
        # 会把"问题+答案"拆到两个chunk，导致检索只命中半段
        self.spliter = StructuredChunker(
            chunk_size=chroma_conf["chunk_size"],
            chunk_overlap=chroma_conf["chunk_overlap"],
        )

    def get_retriever(self):
        return self.vector_store.as_retriever(search_kwargs={"k": chroma_conf["k"]})

    def search_with_scores(self, query: str, k: int = 20) -> list[tuple[Document, float]]:
        """
        带分数的向量检索。

        【学习要点】
        - similarity_search_with_score 返回 [(Document, score), ...]
        - Chroma 的 score 是欧氏距离（L2距离），越小越相似（不是余弦相似度）
        - 这里我们只需要排名，分数具体值不重要，RRF 融合用排名不用分数
        - k=20 是混合检索的召回量，比最终给 LLM 的 3 条多很多，给 Rerank 留筛选空间

        参数：
            query：用户问题
            k：召回数量
        返回：
            [(文档, 分数), ...]，按相似度从高到低排序
        """
        return self.vector_store.similarity_search_with_score(query, k=k)

    def get_all_documents(self) -> list[Document]:
        """
        获取向量库里的所有文档。

        【学习要点】
        - Chroma 的 get() 方法返回 {'ids': [...], 'documents': [...], 'metadatas': [...]}
        - 我们把它重新组装成 LangChain 的 Document 对象列表
        - 这个方法给 BM25 索引用：BM25 需要从同一批文档构建关键词索引
        - 生产环境文档量大时不应该全量加载，应该用增量索引或外部搜索引擎
        """
        raw = self.vector_store.get()
        documents = []
        for doc_text, metadata in zip(raw["documents"], raw["metadatas"]):
            documents.append(Document(page_content=doc_text, metadata=metadata or {}))
        return documents

    def load_document(self):
        """
        从数据文件夹读取文件，分块后转为向量存入向量库。
        通过文件 MD5 做去重，避免重复入库。
        """

        def check_md5_hex(md5_for_check: str):
            if not os.path.exists(get_abs_path(chroma_conf["md5_hex_store"])):
                open(get_abs_path(chroma_conf["md5_hex_store"]), "w", encoding="utf-8").close()
                return False  # md5 未处理过
            with open(get_abs_path(chroma_conf["md5_hex_store"]), "r", encoding="utf-8") as f:
                for line in f.readlines():
                    line = line.strip()
                    if line == md5_for_check:
                        return True  # md5 已处理过
                return False  # md5 未处理过

        def save_md5_hex(md5_for_check: str):
            with open(get_abs_path(chroma_conf["md5_hex_store"]), "a", encoding="utf-8") as f:
                f.write(md5_for_check + "\n")

        def get_file_documents(read_path: str):
            if read_path.endswith("txt"):
                return txt_loader(read_path)
            if read_path.endswith("pdf"):
                return pdf_loader(read_path)
            if read_path.endswith(("xlsx", "docx")):
                from app.rag.structured_parser import load_blocks
                return load_blocks(read_path)
            return []

        allowed_files_path: list[str] = listdir_with_allowed_type(
            get_abs_path(chroma_conf["data_path"]),
            tuple(chroma_conf["allow_knowledge_file_type"]),
        )
        for path in allowed_files_path:
            md5_hex = get_file_md5_hex(path)
            if check_md5_hex(md5_hex):
                logger.info(f"[加载知识库]{path}内容已经存在知识库内，跳过")
                continue
            try:
                # 判断文件类型：PDF/XLSX/DOCX 直接返回 blocks，TXT 返回 Document 需转换
                if path.lower().endswith((".pdf", ".xlsx", ".docx")):
                    blocks = get_file_documents(path)  # list[dict]
                    split_document = self.spliter.split_blocks(blocks)
                else:
                    # TXT：还是返回 Document，先转成 blocks 再切
                    raw_docs = get_file_documents(path)  # list[Document]
                    blocks = self._docs_to_blocks(raw_docs, path)
                    split_document = self.spliter.split_blocks(blocks)

                if not split_document:
                    logger.warning(f"[加载知识库]{path}分片后没有有效文本内容，跳过")
                    continue
                # embedding API 批量限制20条，分批写入
                BATCH_SIZE = 20
                for i in range(0, len(split_document), BATCH_SIZE):
                    batch = split_document[i:i+BATCH_SIZE]
                    self.vector_store.add_documents(batch)
                save_md5_hex(md5_hex)
                logger.info(f"[加载知识库]{path} 内容加载成功")
            except Exception as e:
                logger.error(f"[加载知识库]{path}加载失败：{str(e)}", exc_info=True)
                continue

    def _docs_to_blocks(self, docs: list[Document], filepath: str) -> list[dict]:
        """把 TXT 文件解析成 blocks。
        TextLoader 对整个 TXT 返回一个 Document，但我们直接用 parse_txt
        重新按行解析（识别 markdown 标题和编号条目）。
        """
        from app.rag.structured_parser import parse_txt
        return parse_txt(filepath)

if __name__ == '__main__':
    vs = VectorStoreService()
    vs.load_document()
    retriever = vs.get_retriever()
    res = retriever.invoke("什么是RARP？工作原理")
    for r in res:
        print(r.page_content)
        print("-" * 20)
