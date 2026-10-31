"""演示 QAStructuredSplitter 如何把1个Document切成约200个"""
import re
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from langchain_community.document_loaders import TextLoader
from app.rag.qa_splitter import QAStructuredSplitter

# 基于脚本位置定位项目根目录，避免相对路径依赖工作目录
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_FILE = os.path.join(PROJECT_ROOT, "data", "故障排除.txt")

# ===== 步骤1: TextLoader 读入，得到1个Document =====
docs = TextLoader(DATA_FILE, encoding="utf-8").load()
doc = docs[0]
print("===== 输入：1个Document =====")
print(f"page_content长度: {len(doc.page_content)} 字符")
print(f"metadata: {doc.metadata}")
print(f"前150字符: {doc.page_content[:150]}")
print()

# ===== 步骤2: 正则扫描所有编号位置 =====
ENTRY_PATTERN = re.compile(r'(?<![\d.])(\d{1,3}\.\s)')
matches = list(ENTRY_PATTERN.finditer(doc.page_content))
print("===== 步骤2: 正则匹配编号 =====")
print(f"共匹配到 {len(matches)} 个编号")
print()
print("前5个匹配（编号在文本中的位置）:")
for m in matches[:5]:
    snippet = doc.page_content[m.start():m.start()+50]
    print(f"  位置 {m.start():5d} | 编号={m.group().strip()!r:6s} | 内容: {snippet}...")
print()

# ===== 步骤3: 按编号之间的位置切分 =====
print("===== 步骤3: 按编号位置切分 =====")
print("切分逻辑: 当前编号start ~ 下一个编号start 之间的文本 = 一个条目")
print()
for i in range(3):
    start = matches[i].start()
    end = matches[i+1].start()
    entry = doc.page_content[start:end].strip()
    print(f"--- chunk[{i}] ---")
    print(f"  文本区间: [{start}:{end}]，长度 {len(entry)} 字符")
    print(f"  内容: {entry}")
    print()

# ===== 步骤4: 标题提取（故障排除.txt没有markdown标题，所以为空）=====
print("===== 步骤4: 标题提取 =====")
HEADER_PATTERN = re.compile(r'#{1,3}\s+([^#]+?)(?=\s*#{1,3}\s|\s*\d{1,3}\.\s|$)')
text_before_first = doc.page_content[:matches[0].start()]
headers = HEADER_PATTERN.findall(text_before_first)
print(f"第一个编号之前的文本: {text_before_first!r}")
print(f"匹配到的标题: {headers}")
print("故障排除.txt没有#标题，所以section为空，不附加标题前缀")
print()

# ===== 步骤5: 用真正的Splitter切分 =====
splitter = QAStructuredSplitter(chunk_size=500, chunk_overlap=50)
chunks = splitter.split_documents(docs)
print("===== 步骤5: QAStructuredSplitter 最终输出 =====")
print(f"输入: {len(docs)} 个Document（{len(doc.page_content)}字符）")
print(f"输出: {len(chunks)} 个Document")
print()
lengths = [len(c.page_content) for c in chunks]
print(f"chunk长度: 最短{min(lengths)}, 最长{max(lengths)}, 平均{sum(lengths)//len(lengths)}字符")
print(f"超过750字符(降级阈值)的chunk数: {sum(1 for l in lengths if l > 750)}")
print()
print("前3个最终chunk:")
for i, c in enumerate(chunks[:3]):
    print(f"  chunk[{i}]: {c.page_content}")
    print(f"  metadata: {c.metadata}")
    print()

print("最后1个chunk:")
print(f"  chunk[{len(chunks)-1}]: {chunks[-1].page_content}")
