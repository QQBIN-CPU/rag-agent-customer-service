"""
BM25 关键词检索器

【学习要点】
1. BM25 是什么？
   - 传统信息检索算法，Elasticsearch 默认用的就是 BM25
   - 核心思想：关键词在文档中出现越多越相关（TF），关键词越稀有权重越高（IDF）
   - 和向量检索互补：向量懂语义，BM25 懂精确关键词匹配

2. 为什么中文需要分词？
   - BM25 以"词"为单位统计频率
   - 英文天然用空格分词，中文没有空格，必须用 jieba 等分词器
   - 比如"扫地机器人怎么连WiFi" → jieba 分成 ["扫地", "机器人", "怎么", "连", "wifi"]
   - 不分词的话，整句话当一个词，几乎匹配不到任何文档

3. BM25 的分数怎么算？
   - score(D, Q) = Σ IDF(qi) * (f(qi,D) * (k1+1)) / (f(qi,D) + k1*(1-b+b*|D|/avgdl))
   - 看起来复杂，其实 rank_bm25 库帮我们算好了，我们只需要调用
   - k1=1.5, b=0.75 是经典默认参数，不用改

4. 和向量检索的区别：
   - 向量检索：问题和文档分别转成向量，算余弦相似度（语义匹配）
   - BM25：统计关键词出现频率（字面匹配）
   - 混合检索把两者结合，取长补短
"""
import jieba
from rank_bm25 import BM25Okapi
from langchain_core.documents import Document

# 关闭 jieba 的初始化日志，避免干扰输出
jieba.setLogLevel(20)


class BM25Store:
    """
    BM25 关键词检索器。

    用法：
        docs = vector_store.get_all_documents()  # 从向量库拿所有文档
        bm25 = BM25Store(docs)
        results = bm25.search("X100 Pro 报错 E03", k=20)
    """

    def __init__(self, documents: list[Document]):
        """
        构建 BM25 索引。

        参数：
            documents：文档列表，和向量库里的文档是同一批
        """
        self.documents = documents

        # ---------- 第一步：对每个文档分词 ----------
        # jieba.cut 返回生成器，转成 list
        # lower() 统一小写，这样 "WiFi" 和 "wifi" 能匹配上
        # strip() 去掉首尾空白，过滤掉空字符串
        self.corpus: list[list[str]] = []
        for doc in documents:
            tokens = [token.strip().lower() for token in jieba.cut(doc.page_content)]
            tokens = [t for t in tokens if t]  # 过滤空字符串
            self.corpus.append(tokens)

        # ---------- 第二步：构建 BM25 索引 ----------
        # BM25Okapi 接收分词后的语料，内部计算每个词的 IDF 和文档长度等
        # 这一步是离线的，构建一次后可以反复查询
        self.bm25 = BM25Okapi(self.corpus)

    def search(self, query: str, k: int = 20) -> list[tuple[Document, float]]:
        """
        BM25 检索，返回 Top-K 文档及其分数。

        参数：
            query：用户问题
            k：返回数量
        返回：
            [(Document, score), ...]，按 BM25 分数从高到低排序
        """
        # ---------- 对查询分词 ----------
        # 和文档分词保持一致：jieba 分词 + 小写 + 去空
        query_tokens = [t.strip().lower() for t in jieba.cut(query)]
        query_tokens = [t for t in query_tokens if t]  #去空

        # ---------- 计算每个文档的 BM25 分数 ----------
        # get_scores 返回一个数组，scores[i] 是第 i 个文档的分数
        scores = self.bm25.get_scores(query_tokens)

        # ---------- 按分数排序，取 Top-K ----------
        # zip 把文档和分数配对，sorted 按分数降序
        ranked = sorted(
            zip(self.documents, scores),
            key=lambda x: x[1],  # x = (doc, score)，按 score 排序
            reverse=True,        # 降序，分数高的在前
        )

        # 过滤掉分数为 0 的文档（完全不相关）
        ranked = [(doc, score) for doc, score in ranked if score > 0]

        return ranked[:k]

    def __len__(self) -> int:
        """返回索引中的文档数量"""
        return len(self.documents)