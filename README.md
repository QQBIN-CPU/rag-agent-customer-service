# 智扫通智能客服系统

面向家电售后场景的智能客服系统，基于 RAG 混合检索 + LangChain Agent 架构，支持故障知识问答、维修工单创建、用户画像记忆、联网搜索等能力。

![登录页](docs/images/login.png)

![对话界面](docs/images/chat.png)

## 技术栈

- **后端**：Python 3.11+ / FastAPI / Pydantic / SSE 流式输出
- **Agent**：LangChain（create_agent + 自定义中间件）
- **RAG**：Chroma（向量库）+ BGE-small-zh-v1.5（本地 Embedding）+ BM25（关键词检索）+ gte-rerank-v2（重排序）+ Bocha Web Search
- **数据存储**：MySQL（对话/工单）+ SQLite（长期记忆）+ Chroma（向量）
- **并发隔离**：ContextVar 用户身份传递 + 线程池上下文复制

## 核心功能

| 功能 | 说明 |
|---|---|
| 知识问答 | 故障排查、使用说明、保养建议，覆盖扫地机器人产品知识库 |
| 产品咨询 | 品牌型号价格查询、选购推荐，结合用户画像给出个性化建议 |
| 维修工单 | 创建工单、查询工单状态、查看历史报修记录 |
| 联网搜索 | 知识库未命中时自动调用 Bocha Web Search 兜底 |
| 用户记忆 | 自动保存用户设备型号、偏好、城市等画像，跨会话生效 |
| 多轮对话 | 滑动窗口 + 滚动摘要，长对话不丢失上下文 |

## 技术亮点

### 1. 意图路由 + 域路由双层决策

第一层用规则+小模型区分 **闲聊 / RAG问答 / 复杂任务**：
- 闲聊：直接回复，不调工具
- RAG问答：走知识库检索，不做 Plan
- 复杂任务：进入 Plan-and-Execute 流程，先拆解步骤再逐步执行

第二层按问题归属域选择对应工具子集，避免把所有工具一次性塞入 Prompt。

### 2. 结构化文档解析与 Q&A 感知切块

自研 `structured_parser.py` + `qa_splitter.py`，替代通用递归字符切分：

- **PDF**：跨页断行重组、中文顿号编号识别（`1、` `1.`）、表格 bbox 校验与假表格过滤
- **XLSX**：openpyxl 逐行读取，每行选择题拼成"【题型】题目\n选项\n答案"
- **DOCX**：python-docx 段落读取，非编号正文自动拼接到上一个问答条目
- 切块以"一个完整问题+答案"为最小单位，避免 Q&A 被拆到两个 chunk

### 3. 三路混合检索 + Rerank

```
用户问题
  ├── 向量检索（Chroma + BGE 本地嵌入）→ 语义相似
  ├── BM25 关键词检索 → 错误码/型号精确匹配
  └── Bocha Web Search → 知识库未命中时联网兜底
        ↓ RRF 融合
        ↓ Rerank 重排序（gte-rerank-v2）
        ↓ Top-3 送入 LLM
```

### 4. Reflection 反思与自动重试

工具返回后，调用 LLM 评估结果质量，输出 `continue / retry / skip`：
- **retry**：自动修正参数重跑一次（如商品名不完整→补全后重查）
- **skip**：在结果前加警告标记，防止模型基于无效数据产生幻觉
- 三级容错解析模型返回的 JSON（直接解析→markdown 代码块→正则提取）

### 5. 六层中间件架构

基于 LangChain `wrap_tool_call` 中间件，将横切关注点从业务逻辑剥离：

1. ContextVar 用户身份注入
2. 工具结果缓存（内存/Redis 双后端）
3. Reflection 反思 + 重试
4. 进度追踪记录
5. 异常捕获
6. Token 统计

### 6. 两级记忆系统

- **短期记忆**：对话摘要存 MySQL，滑动窗口保留最近 6 条消息
- **长期记忆**：用户画像与偏好存 SQLite，按 user_id 关联；Agent 启动时自动注入 SystemMessage
- 对话历史超出窗口后用 LLM 压缩为摘要，20+ 轮对话 Token 控制在单轮 2 倍以内

### 7. ContextVar 并发用户隔离

针对 `iterate_in_threadpool` 线程池跨线程执行导致 ContextVar 传播不稳定的问题，在 Agent 入口与工具中间件双重设置 `current_user_id`，确保并发请求下工具读取到正确用户身份，避免记忆串用户。

## 项目结构

```
├── app/
│   ├── agent/           # Agent 核心
│   │   ├── react_agent.py      # 主 Agent 入口
│   │   ├── planner.py          # Plan-and-Execute 规划
│   │   ├── intent_router.py    # 意图分类
│   │   ├── reflection.py       # 工具结果反思
│   │   ├── tool_cache.py       # 工具结果缓存
│   │   ├── progress_tracker.py # 进度追踪
│   │   └── tools/              # 工具定义
│   │       ├── agent_tools.py  # RAG/价格/工单工具
│   │       ├── memory_tools.py # 记忆工具
│   │       └── middleware.py   # 六层中间件
│   ├── rag/             # RAG 模块
│   │   ├── structured_parser.py # 多格式结构化解析
│   │   ├── qa_splitter.py       # Q&A 感知切块
│   │   ├── vector_store.py      # Chroma 向量库
│   │   ├── bm25_store.py        # BM25 索引
│   │   ├── hybrid_retriever.py  # 混合检索
│   │   ├── reranker.py          # Rerank 重排序
│   │   ├── web_search_client.py # Bocha 联网搜索
│   │   └── rag_service.py       # RAG 服务封装
│   ├── services/        # 业务服务
│   ├── models/          # 数据模型
│   ├── api/             # FastAPI 路由
│   └── model/           # LLM/Embedding 工厂
├── config/              # 配置文件
├── data/                # 知识库文档
└── docs/images/         # 截图
```

## 快速启动

```bash
# 1. 安装依赖
pip install -r requirements.txt

# 2. 配置环境变量
cp .env.example .env
# 填入 DASHSCOPE_API_KEY、BOCHA_API_KEY 等

# 3. 初始化数据库
python -m app.db.init_db

# 4. 构建向量库
python just_load.py

# 5. 启动服务
python main.py
```
