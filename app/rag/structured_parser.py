"""
结构化解析器：把 PDF/TXT 解析成统一的 blocks 列表。

block 结构：
    {"type": "heading"|"paragraph"|"table",
     "level": 1|2|3|None,      # heading 的层级，其他为 None
     "text": "...",             # heading/paragraph 的文本
     "rows": [[...],...],       # table 的二维数组，其他为 None
     "source_file": "...",
     "page": 1}
"""
import re
import os
import pdfplumber
from langchain_core.documents import Document
RE_H1 = re.compile(r"^#\s+(.+)")
RE_H2 = re.compile(r"^##\s+(.+)")
RE_H3 = re.compile(r"^###\s+(.+)")
# 编号条目：1.  2.  100.  1、  2、 （中文顿号也兼容）
# 前面不是数字或小数点（避免匹配 2.4G），点号/顿号后紧跟非数字（避免匹配 3.14）
RE_ENTRY = re.compile(r"(?<![\d.])(\d{1,3})[.、](?=\D)")

# 纯页码行："- 2 -"  "3"  "— 5 —"
RE_PAGE_NUM = re.compile(r"^[-—\s]*\d+[-—\s]*$")

# 句末标点：PDF 断行重组用
END_PUNCT = "。；！？"
def _lines_to_blocks(lines: list[str], filename: str, page: int = 1) -> list[dict]:
    """把一组文本行解析成 blocks（TXT 和 DOCX 共用）。"""
    blocks = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        # 1. markdown 标题
        m = RE_H3.match(stripped)
        if m:
            blocks.append({"type": "heading", "level": 3, "text": m.group(1).strip(),
                           "rows": None, "source_file": filename, "page": page})
            continue
        m = RE_H2.match(stripped)
        if m:
            blocks.append({"type": "heading", "level": 2, "text": m.group(1).strip(),
                           "rows": None, "source_file": filename, "page": page})
            continue
        m = RE_H1.match(stripped)
        if m:
            blocks.append({"type": "heading", "level": 1, "text": m.group(1).strip(),
                           "rows": None, "source_file": filename, "page": page})
            continue
        # 2. 编号条目：整条作为一个 paragraph block
        if RE_ENTRY.search(stripped):
            blocks.append({"type": "paragraph", "level": None, "text": stripped,
                           "rows": None, "source_file": filename, "page": page})
            continue
        # 2.5 答案行：- 开头的列表项，拼接到上一个 paragraph（问答不拆分）
        if (stripped.startswith("- ") or stripped.startswith("· ")) and blocks and blocks[-1]["type"] == "paragraph":
            blocks[-1]["text"] += "\n" + stripped
            continue
        # 2.6 非编号正文行：拼接到上一个 paragraph（DOCX 里答案跨多段的情况）
        if blocks and blocks[-1]["type"] == "paragraph":
            blocks[-1]["text"] += "\n" + stripped
            continue
        # 3. 其他正文：第一条非标题行当 level 1 heading
        if not blocks:
            blocks.append({"type": "heading", "level": 1, "text": stripped,
                           "rows": None, "source_file": filename, "page": page})
        else:
            blocks.append({"type": "paragraph", "level": None, "text": stripped,
                           "rows": None, "source_file": filename, "page": page})
    return blocks


def parse_txt(filepath: str) -> list[dict]:
    """把 TXT 文件解析成 blocks 列表"""
    filename = os.path.basename(filepath)
    with open(filepath, "r", encoding="utf-8") as f:
        lines = f.read().splitlines()
    return _lines_to_blocks(lines, filename)
# ---------- PDF 断行重组 ----------
def  _regroup_lines(lines:list[str])->list[str]:
    """把 PDF 里被版面宽度折断的视觉行重新拼成段落。

    分段规则：只在新编号条目（1. 1、）或 markdown 标题处切分。
    同一道题的所有答案行用换行连接，不再在句号处切断。
    """
    paras=[]
    buf=""
    for raw in lines:
        line=raw.strip()
        if not line:
            continue
        if RE_PAGE_NUM.match(line):
            continue
        # markdown 标题行：独立成段
        if line.startswith("#"):
            if buf:
                paras.append(buf)
                buf = ""
            paras.append(line)
            continue
        # 编号开头说明新条目开始，先收旧段
        if RE_ENTRY.match(line):
            if buf:
                paras.append(buf)
                buf = ""
            buf = line
            continue
        # 其他续行：拼接到当前条目，用换行分隔问题和答案
        if buf:
            buf += "\n" + line
        else:
            buf = line
    if buf:
        paras.append(buf)
    return paras
# ---------- PDF 解析 ----------
def parse_pdf(filepath:str)->list[dict]:
    """用pdfplumber 解析 PDF 文件解析pdf：断行重组+表格单提取"""
    filename=os.path.basename(filepath)
    blocks=[]

    # 第一遍：逐页抽正文行（排除表格区域），收集 (页码, 行文本)
    all_lines = []   # [(page_no, line)]
    tables_by_page = []  # [(page_no, table_rows)]
    with pdfplumber.open(filepath) as pdf:
        for page_no,page in enumerate(pdf.pages,start=1):
            tables = page.find_tables()
            text_area = page
            page_bbox = page.bbox
            for t in tables:
                if not (page_bbox[0] <= t.bbox[0] and t.bbox[2] <= page_bbox[2]
                        and page_bbox[1] <= t.bbox[1] and t.bbox[3] <= page_bbox[3]):
                    continue
                try:
                    text_area = text_area.outside_bbox(t.bbox)
                except Exception:
                    continue
            raw_text = text_area.extract_text() or ""
            raw_text = re.sub(r'(?<!\n)(#{1,3}\s)', r'\n\1', raw_text)
            for line in raw_text.split("\n"):
                all_lines.append((page_no, line))

            # 表格单独收集
            for t in tables:
                rows = t.extract()
                cleaned = [[(c or "").strip() for c in row] for row in rows]
                cleaned = [r for r in cleaned if any(r)]
                if not cleaned or len(cleaned) < 2:
                    continue
                cell_lens = [len(c) for r in cleaned for c in r if c]
                if cell_lens and sum(cell_lens) / len(cell_lens) > 200:
                    continue
                tables_by_page.append((page_no, cleaned))

    # 第二遍：对所有行统一断行重组（跨页不切断），记录每段起始页码
    pages_only = [p for p, _ in all_lines]
    lines_only = [l for _, l in all_lines]
    # 用一个带页码的 regroup：返回 [(page_no, para_text)]
    paras = []
    buf = ""
    buf_page = 1
    for page_no, raw in zip(pages_only, lines_only):
        line = raw.strip()
        if not line:
            continue
        if RE_PAGE_NUM.match(line):
            continue
        if line.startswith("#"):
            if buf:
                paras.append((buf_page, buf))
                buf = ""
            paras.append((page_no, line))
            continue
        if RE_ENTRY.match(line):
            if buf:
                paras.append((buf_page, buf))
                buf = ""
            buf = line
            buf_page = page_no
            continue
        if buf:
            buf += "\n" + line
        else:
            buf = line
            buf_page = page_no
    if buf:
        paras.append((buf_page, buf))

    # 第三遍：把重组后的段落转成 blocks
    for page_no, para in paras:
        stripped = para.strip()
        if not stripped:
            continue
        if re.match(r'^#{1,3}\s*$', stripped):
            continue
        m = RE_H3.match(stripped)
        if m:
            blocks.append({"type": "heading", "level": 3, "text": m.group(1).strip(),
                           "rows": None, "source_file": filename, "page": page_no})
            continue
        m = RE_H2.match(stripped)
        if m:
            blocks.append({"type": "heading", "level": 2, "text": m.group(1).strip(),
                           "rows": None, "source_file": filename, "page": page_no})
            continue
        m = RE_H1.match(stripped)
        if m:
            blocks.append({"type": "heading", "level": 1, "text": m.group(1).strip(),
                           "rows": None, "source_file": filename, "page": page_no})
            continue
        blocks.append({"type": "paragraph", "level": None, "text": stripped,
                       "rows": None, "source_file": filename, "page": page_no})

    # 第四遍：表格 blocks
    for page_no, rows in tables_by_page:
        blocks.append({"type": "table", "level": None, "text": None,
                       "rows": rows, "source_file": filename, "page": page_no})

    return blocks
# ---------- 统一入口：blocks → LangChain Document ----------

def parse_xlsx(filepath: str) -> list[dict]:
    """把 Excel 题库解析成 blocks：每行一道题，拼成完整问答文本。"""
    import openpyxl
    filename = os.path.basename(filepath)
    wb = openpyxl.load_workbook(filepath, read_only=True, data_only=True)
    blocks = []
    for ws in wb.worksheets:
        for row_idx, row in enumerate(ws.iter_rows(values_only=True)):
            if not row or not any(row):
                continue
            # 跳过表头行（第一行通常是"题型/题目/答案"等中文表头）
            cells = [str(c).strip() if c is not None else "" for c in row]
            if row_idx == 0 and ("题型" in cells[0] or "题目" in "".join(cells)):
                continue
            # 列结构：题型|题目|正确答案|选项A|选项B|选项C|选项D
            qtype = cells[0] if len(cells) > 0 else ""
            question = cells[1] if len(cells) > 1 else ""
            answer = cells[2] if len(cells) > 2 else ""
            if not question:
                continue
            parts = [f"【{qtype}】{question}"] if qtype else [question]
            for label, opt in zip("ABCD", cells[3:7] if len(cells) > 3 else []):
                if opt:
                    parts.append(f"{label}. {opt}")
            if answer:
                parts.append(f"答案：{answer}")
            text = "\n".join(parts)
            blocks.append({"type": "paragraph", "level": None, "text": text,
                           "rows": None, "source_file": filename, "page": row_idx + 1})
    wb.close()
    return blocks


def parse_docx(filepath: str) -> list[dict]:
    """把 Word 文档解析成 blocks：读段落，复用 TXT 的行解析逻辑。"""
    from docx import Document
    filename = os.path.basename(filepath)
    doc = Document(filepath)
    lines = [p.text for p in doc.paragraphs]
    return _lines_to_blocks(lines, filename)


def load_blocks(filepath: str) -> list[dict]:
    """根据扩展名分发到对应解析器。"""
    ext = filepath.lower()
    if ext.endswith(".txt"):
        return parse_txt(filepath)
    if ext.endswith(".pdf"):
        return parse_pdf(filepath)
    if ext.endswith(".xlsx") or ext.endswith(".xls"):
        return parse_xlsx(filepath)
    if ext.endswith(".docx"):
        return parse_docx(filepath)
    return []