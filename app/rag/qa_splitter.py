"""
结构感知切块器：按标题层级切块，每个 chunk 自带完整标题路径。

输入：structured_parser 产出的 blocks 列表
输出：LangChain Document 列表

切分规则：
1. 维护标题栈 {层级: 标题文本}，遇到标题就弹栈到同级以下
2. 遇到条目段落 → chunk = "[路径1 / 路径2]\n条目内容"
3. 遇到表格 → 转成"表头：值"格式，整体成块
4. 超长条目（>chunk_size*1.5）→ 按句号二次切分
"""
import re
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter


class StructuredChunker:
    def __init__(self, chunk_size: int = 500, chunk_overlap: int = 50):
        self.chunk_size = chunk_size
        self._fallback = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            separators=["\n\n", "\n", "。", "；", "！", "？", ".", " ", ""],
            length_function=len,
        )

    def split_blocks(self, blocks: list[dict]) -> list[Document]:
        """把 blocks 切成 Document 列表。"""
        chunks = []
        heading_stack = {}   # {层级: 标题文本}

        for block in blocks:
            if block["type"] == "heading":
                level = block["level"]
                # 弹栈：删掉同级和更深的标题
                heading_stack = {k: v for k, v in heading_stack.items() if k < level}
                heading_stack[level] = block["text"]
            elif block["type"] == "paragraph":
                result = self._make_paragraph_chunk(block, heading_stack)
                if result is None:
                    continue
                if isinstance(result, list):       # 超长二次切分
                    chunks.extend(result)
                else:
                    chunks.append(result)
            elif block["type"] == "table":
                doc = self._make_table_chunk(block, heading_stack)
                if doc:
                    chunks.append(doc)

        return chunks

    def _path_str(self, heading_stack: dict) -> str:
        """把标题栈拼成 '路径1 / 路径2' 字符串。"""
        if not heading_stack:
            return ""
        return " / ".join(heading_stack[k] for k in sorted(heading_stack))

    def _make_paragraph_chunk(self, block: dict, heading_stack: dict) -> Document | None:
        """把一个段落 block 转成 Document，超长则二次切分。"""
        path = self._path_str(heading_stack)
        text = block["text"]

        # chunk 内容 = 路径前缀 + 正文
        content = f"[{path}]\n{text}" if path else text

        # metadata
        metadata = {
            "source": block["source_file"],
            "page": block.get("page", 1),
            "chunk_type": "paragraph",
        }
        if path:
            metadata["heading_path"] = path

        # 超长二次切分
        if len(content) > self.chunk_size * 1.5:
            sub_docs = self._fallback.split_documents([
                Document(page_content=content, metadata=metadata)
            ])
            return sub_docs  # list，外层要 extend

        return Document(page_content=content, metadata=metadata)

    def _make_table_chunk(self, block: dict, heading_stack: dict) -> Document | None:
        """把表格转成 '表头：值' 文本，整体成块。"""
        rows = block["rows"]
        if not rows or len(rows) < 2:
            return None

        header = rows[0]
        lines = []
        for row in rows[1:]:
            pairs = []
            for i in range(min(len(header), len(row))):
                if row[i]:
                    pairs.append(f"{header[i]}：{row[i]}")
            if pairs:
                lines.append("；".join(pairs))

        body = "\n".join(lines)
        path = self._path_str(heading_stack)
        content = f"[{path}]\n{body}" if path else body

        return Document(
            page_content=content,
            metadata={
                "source": block["source_file"],
                "page": block.get("page", 1),
                "chunk_type": "table",
                "heading_path": path,
            },
        )
