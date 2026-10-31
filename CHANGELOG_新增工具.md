# 改动说明

## 一、新增工具（query_order / create_repair_ticket）

### 改动概述

为 Agent 新增两个工具：`query_order`（订单物流查询）和 `create_repair_ticket`（售后工单创建）。
工具总数从 9 个增加到 11 个，Agent 从"只能查"升级为"能查也能写"。

### 新增文件

#### 1. `app/services/order_service.py`（订单查询服务）

**核心类**：`OrderService`
- `query_order(user_id="", order_id="") -> str`：按订单号精确查询，或按用户ID查询所有订单
- `get_user_city(user_id) -> str`：根据用户ID查询所在城市（供 get_user_location 工具调用）
- `_format_order(order) -> str`：格式化订单信息

**Mock 数据**：
- `ORDER_DB`：15 条订单（5条命令行用户1001~1004 + 10条前端注册用户1~10），覆盖已签收/配送中/待发货三种状态，含物流轨迹
- `USER_ADDRESS_BOOK`：20 个用户的城市映射（1001~1010 + 1~10），与订单物流目的地一致

#### 2. `app/services/repair_service.py`（售后工单服务）

**核心类**：`RepairService`
- `create_repair_ticket(...) -> str`：**写操作**，校验参数后生成工单号并写入内存数据库
- `query_ticket(ticket_id) -> str`：按工单号查询状态
- `_generate_ticket_id() -> str`：生成格式为 RT+年月日+3位序号的工单号

**参数校验**：故障类别必须在 8 个预定义类别内；5 个字段均不能为空。

#### 3. `scripts/test_new_tools.py`（新工具测试脚本）

---

## 二、改进工具（get_user_id / get_user_location / get_current_month）

### 改动概述

将三个原本返回随机数据的工具改为确定性逻辑，使同一用户在同一会话中的身份、城市、月份保持一致，数据之间可关联。

### 改进前后对比

| 工具 | 改进前 | 改进后 |
|---|---|---|
| `get_user_id` | `random.choice(user_ids)`，每次调用可能返回不同ID | 优先从 `current_user_id` 上下文获取，同一会话固定不变；首次调用（上下文未设置）才随机分配 |
| `get_user_location` | `random.choice(["深圳","合肥","杭州"])`，与用户无关 | 从上下文获取 user_id，查 `USER_ADDRESS_BOOK` 返回对应城市，与订单收货地址关联 |
| `get_current_month` | `random.choice(month_arr)`，返回随机月份 | `datetime.now().strftime("%Y-%m")`，返回系统真实月份 |

### 修改文件

#### 1. `app/services/order_service.py`

- 新增 `USER_ADDRESS_BOOK` 字典（10个用户ID→城市映射）
- 新增 `OrderService.get_user_city(user_id)` 方法
- 城市与订单物流轨迹中的目的地一致（如 1001 的订单经过深圳转运中心，城市为深圳）

#### 2. `app/agent/tools/agent_tools.py`

**get_user_id**：
```python
# 改进前
return random.choice(user_ids)

# 改进后
from app.agent.tools.memory_tools import current_user_id
uid = current_user_id.get()
if uid != "unknown":
    return uid            # 会话中已有用户ID，直接返回
return random.choice(user_ids)  # 首次调用，随机分配
```

**get_user_location**：
```python
# 改进前
return random.choice(["深圳", "合肥", "杭州"])

# 改进后
from app.agent.tools.memory_tools import current_user_id
from app.services.order_service import order_service
user_id = current_user_id.get()
if user_id == "unknown":
    return "未知"
return order_service.get_user_city(user_id)
```

**get_current_month**：
```python
# 改进前
month_arr = ["2025-01", ..., "2025-12"]
return random.choice(month_arr)

# 改进后
from datetime import datetime
return datetime.now().strftime("%Y-%m")
```

#### 3. `prompts/main_prompt.txt`

更新三个工具的描述：
- get_user_location：注明"基于用户ID关联的收货地址"、"同一用户同一会话城市固定不变"
- get_user_id：注明"同一用户在同一会话中ID固定不变"
- get_current_month：改为"获取系统当前的真实月份"

### 前端/后端兼容性

三个工具的**接口签名完全不变**（工具名、入参、出参类型均未改变），仅内部实现逻辑变化：
- 后端 FastAPI 路由和 SSE 流式接口无需修改
- 前端无需修改
- planner.py 无需修改（自动从工具对象提取信息）

### 测试验证

`scripts/test_tool_upgrade.py` 覆盖以下测试：
- ✅ get_current_month 返回真实当前月份（2026-08）
- ✅ get_user_id 无上下文时随机分配，有上下文时返回固定值
- ✅ get_user_location 无上下文返回"未知"，有上下文返回对应城市
- ✅ 同一用户多次调用 get_user_location 返回相同城市
- ✅ 不同用户返回不同城市，与地址簿一致
- ✅ Agent 初始化成功，11 个工具全部注册
- ✅ FastAPI 应用导入正常

### 面试可讲的点

1. **上下文隔离**：用 `contextvars.ContextVar` 在异步/多线程环境中安全传递用户身份，工具自动读取，模型无需传 user_id
2. **数据一致性**：用户城市与订单物流地址关联，不再是孤立的随机值，Agent 调用链中 get_user_id → get_user_location → get_weather → query_order 的数据能互相对应
3. **首次调用降级**：get_user_id 在上下文未设置时（会话初始化）随机分配，设置后固定不变，兼容了 react_agent.py 中 `execute_stream` 的启动逻辑
4. **开闭原则**：工具接口不变，内部实现替换，planner 和前端都不需要改

---

## 三、前端联调 Bug 修复（get_user_id 线程池上下文丢失）

### 问题发现

在前端+后端端到端测试中发现：用户通过前端注册登录后（数据库用户ID=6），
Agent 调用 `get_user_id` 工具返回的是随机值 "1001"，而非真实用户ID "6"。
导致 `query_order` 查到了错误用户的订单，记忆系统也把错误数据关联到了当前用户。

### 根因分析

```
前端 POST /chat/send (user_id=6)
  → FastAPI async route
    → iterate_in_threadpool(agent.execute_stream(query, user_id=6))
      → 线程池线程A: current_user_id.set(6)  ← ContextVar 在线程A设置
      → 线程池线程B: get_user_id() → current_user_id.get() → None  ← 线程B读不到！
        → random.choice(user_ids) → "1001"  ← 走了随机降级分支
```

**核心原因**：`starlette.concurrency.iterate_in_threadpool` 底层使用 `anyio.to_thread.run_sync`，
每次 `next(generator)` 可能调度到线程池中的**不同线程**执行。
Python 的 `contextvars.ContextVar` 值不会跨线程自动传播，
导致在生成器第一步设置的 ContextVar，在后续步骤的工具调用中读取不到。

### 修复方案

**不依赖 ContextVar 传递 user_id，改用 LangGraph Runtime Context（图级上下文）。**

LangGraph 的 `agent.stream(input, context={"user_id": user_id})` 会将 context 注入到
Runtime 中，中间件通过 `request.runtime.context.get("user_id")` 可以稳定访问，
不受线程切换影响。

#### 修改文件 1：`app/agent/tools/middleware.py`

在 `monitor_tool`（wrap_tool_call 钩子）中新增 `get_user_id` 的特殊处理：

```python
# ---- 特殊处理：get_user_id 直接从 runtime context 返回真实用户ID ----
# ContextVar 在 iterate_in_threadpool 线程池中可能不传播，
# 因此通过 LangGraph runtime context 获取 HTTP 请求传入的 user_id
if tool_name == "get_user_id":
    ctx_user_id = request.runtime.context.get("user_id")
    if ctx_user_id is not None:
        uid = str(ctx_user_id)
        duration = time.time() - start_time
        logger.info(f"[工具] get_user_id 从 context 获取用户ID: {uid}（耗时 {duration:.4f}s）")
        if tracker:
            tracker.record_tool_call(
                tool_name=tool_name, tool_args=tool_args,
                result=uid, duration=duration, success=True,
            )
        return ToolMessage(
            content=uid,
            tool_call_id=request.tool_call.get("id", ""),
            name=tool_name,
        )
```

**为什么放在中间件而不是改工具函数**：
- 中间件已经能通过 `request.runtime.context` 稳定访问图级上下文
- 工具函数是普通的 `@tool` 装饰函数，不直接持有 Runtime 引用
- 在中间件层拦截，工具函数本身不需要任何改动（开闭原则）
- 同时绕过了工具缓存（get_user_id 不应该被缓存，因为不同用户ID不同）

#### 修改文件 2：`app/services/order_service.py`

扩展 mock 数据，让数据库自增ID（1~10）的前端注册用户也能查到订单和地址：

- `ORDER_DB`：从 5 条增加到 15 条（新增 user_id 为 "1"~"10" 的 10 条订单）
- `USER_ADDRESS_BOOK`：从 10 个增加到 20 个（新增 "1"~"10" 的城市映射）

### 测试验证

#### 后端直连测试（`scripts/test_e2e_v2.py`）

注册新用户（ID=7），通过 HTTP API 测试：
- ✅ **查订单**：get_user_id 返回 "7"，query_order 查到石头G20订单（待发货）
- ✅ **创建工单**：get_user_id 返回 "7"，Agent 识别到用户设备并要求补充联系电话
- ✅ **查天气**：get_weather 正常返回北京天气

后端日志确认：
```
[工具] get_user_id 从 context 获取用户ID: 7（耗时 0.0000s）
[工具] 传入参数：{'user_id': '7'}
[OrderService] 查询订单：user_id=7
```

#### 前端代理测试（`scripts/test_frontend_e2e.py`）

通过 Vite 代理（localhost:5173 → localhost:8000）测试：
- ✅ 前端页面可访问（HTTP 200）
- ✅ API 代理正常（注册用户ID=8）
- ✅ SSE 流式对话正常（20个SSE事件，1143字回复）
- ✅ 对话列表接口正常（1条对话）
- ✅ get_user_id 从 context 返回 "8"，query_order 查到追觅X30 PRO订单

### 面试可讲的点

1. **ContextVar 在线程池中的局限性**：Python ContextVar 是协程上下文变量，
   在 `asyncio` 事件循环内传播良好，但通过 `run_in_executor` / `anyio.to_thread`
   调度到线程池时，每次调用可能在不同线程执行，ContextVar 值不保证可见。
   这是异步Python中一个经典的"看起来没问题但实际有坑"的场景。

2. **LangGraph Runtime Context 的优势**：LangGraph 的 context 是图级别的，
   存储在 Runtime 对象中，中间件和工具节点通过函数参数访问，
   不依赖线程局部存储，天然跨线程安全。

3. **中间件层拦截模式**：在 wrap_tool_call 钩子中拦截特定工具调用，
   直接构造 ToolMessage 返回，不执行原始工具函数。
   这和 Web 框架中的中间件拦截请求是同一个设计模式，
   体现了对 Agent 执行链路的控制力。

4. **端到端测试的重要性**：单元测试中 get_user_id 表现正常
   （因为单元测试在同一线程中直接调用 execute_stream），
   但在真实的 HTTP + 线程池环境中才暴露问题。
   这说明 Agent 项目不能只做工具级单测，必须做全链路集成测试。


---

## 四、save_memory 上下文修复 + 多轮工单续接

### 问题发现

前端测试中发现两个问题：
1. 用户补充电话号码后，`save_memory` 工具返回"保存失败：无法识别用户"——和 get_user_id 相同的 ContextVar 线程池传播问题
2. 模型在第二轮没有调用 `create_repair_ticket`，而是调了 save_memory 后直接编造了一个工单号（RT20260828001），实际上并未创建工单

### 修复1：中间件统一设置 ContextVar（middleware.py）

之前只在中间件中拦截了 `get_user_id`，但 `save_memory` 等工具仍然直接读 `current_user_id.get()`，
在线程池中拿到 "unknown"。

改为在 `monitor_tool` 开头统一从 runtime context 获取 user_id 并设置到当前线程的 ContextVar：

```python
# 中间件与工具在同一线程同步执行，在这里设置可保证 save_memory 等工具读到
_ctx_uid = request.runtime.context.get("user_id")
if _ctx_uid is not None:
    current_user_id.set(str(_ctx_uid))
```

这样所有读 `current_user_id` 的工具（save_memory、get_user_location 等）都能拿到正确值，
不需要逐个工具修改。无需 reset（每次工具调用开始都会重新 set，线程复用时自动覆盖）。

### 修复2：系统提示词加强多轮续接规则（prompts/main_prompt.txt）

在第6条「售后工单强约束」中新增三条子规则：

- **多轮续接**：用户在后续对话中补充追问的信息后，必须立即调用 create_repair_ticket 完成创建，不能只调 save_memory 或口头回复"已记录"
- **设备型号自动获取**：device_model 不需要追问用户，应先调 query_order 从订单中获取
- **禁止编造**：工单号只能来自工具返回，严禁未调用工具就编造 RT 开头的工单号

同时新增第7条「多轮对话续接」通用规则：用户补充了上一轮追问的信息后，必须回顾对话历史继续完成未完成的工具调用。

### 测试验证（3轮完整工单流程）

```
第1轮："我要报修，设备充不进电"
  → get_user_id(返回13) → query_order(无订单) → 追问电话和设备型号

第2轮："我的电话是13800138000"
  → save_memory(保存电话成功) → 追问设备型号

第3轮："设备是科沃斯T20 PRO"
  → get_user_id(返回13) → create_repair_ticket(创建成功)
  → 工单号 RT20260828001，5个参数全部正确
```

- ✅ save_memory 不再报"无法识别用户"
- ✅ create_repair_ticket 被真正调用（工单号来自工具返回，非编造）
- ✅ 工单5个参数全部正确：user_id=13, device_model=科沃斯T20 PRO, fault_category=充电/回充问题, fault_description=设备充不进电, contact_phone=13800138000

### 面试可讲的点

1. **一次修复覆盖所有工具**：不是头痛医头地给每个工具加 context 读取，而是在中间件层统一注入，
   体现了"在正确的层级解决问题"的工程思维。
2. **提示词工程中的多轮状态管理**：LLM 不会自动记住"上一轮我在等用户补信息以便调用某个写工具"，
   需要在系统提示词中显式编码"补全信息后必须继续执行待办操作"和"禁止编造工具结果"两条规则。
3. **模型幻觉的工程约束**：模型在信息不足时倾向于编造看似合理的结果（如工单号），
   除了提示词约束，还可以在工程层做校验（如检查回复中的 RT 编号是否有对应的工具调用记录）。


---

## 五、工单持久化到 MySQL

### 改动概述

将售后工单从内存列表（`REPAIR_TICKET_DB`）迁移到 MySQL 数据库，重启后端后工单不丢失。
同时新增 `query_user_tickets` 方法（按用户查所有工单），为后续"查我的工单"功能预留。

### 新增文件

#### `app/models/repair_ticket.py`（工单表模型）

继承 `Base + TimestampMixin`，表名 `repair_tickets`，字段：

| 字段 | 类型 | 说明 |
|---|---|---|
| id | Integer PK | 自增主键 |
| ticket_id | String(20) UNIQUE | 工单号 RT+年月日+序号 |
| user_id | String(50) INDEX | 用户ID（和 get_user_id 返回值对应） |
| device_model | String(100) | 设备品牌型号 |
| fault_category | String(50) | 故障类别 |
| fault_description | Text | 故障描述 |
| contact_phone | String(20) | 联系电话 |
| status | String(20) | 工单状态（默认"已受理"） |
| estimated_hours | Integer | 预计处理时间（小时） |
| created_at / updated_at | DateTime | 自动时间戳（TimestampMixin） |

### 修改文件

#### 1. `app/models/__init__.py`

新增 `from app.models.repair_ticket import RepairTicket`，让 `init_db()` 自动建表。
数据库表从 3 张增加到 4 张（users / conversations / messages / repair_tickets）。

#### 2. `app/services/repair_service.py`（完全重写存储层）

| 改动点 | 旧版（内存） | 新版（MySQL） |
|---|---|---|
| 存储 | `REPAIR_TICKET_DB = []` Python 列表 | MySQL `repair_tickets` 表 |
| 数据库引擎 | 无 | 同步引擎 `mysql+pymysql`（独立于异步引擎） |
| 工单号生成 | 统计内存列表中当天数量 | `SELECT COUNT(*) ... WHERE ticket_id LIKE 'RT20260828%'` |
| 创建工单 | `list.append(ticket)` | `session.add(ticket)` + `commit` |
| 查询工单 | 遍历列表 | `SELECT ... WHERE ticket_id = ?` |
| 重启后 | 工单丢失 | 工单持久化 |
| 新增方法 | 无 | `query_user_tickets(user_id)` 查用户所有工单 |

**为什么用同步引擎而不是异步引擎**：repair_service 由 LangGraph 同步工具链调用
（`agent.stream()` 是同步的，工具函数也是同步的），不能在同步上下文中使用 async session。
和 memory_service 使用独立同步引擎的模式一致。

**方法签名和返回格式完全不变**：`create_repair_ticket()` 和 `query_ticket()` 的入参、
返回字符串格式与旧版完全一致，`agent_tools.py` 和前端无需任何改动。

### 测试验证

- ✅ 后端启动自动建表（日志显示 4 张表，含 repair_tickets）
- ✅ Agent 创建工单后，直接查 MySQL 确认记录存在
- ✅ 工单号、用户ID、设备型号、故障类别、电话全部正确持久化
- ✅ 重启后端后工单仍在数据库中


---

## 六、对话历史统一存储到 MySQL（消除双写）

### 改动背景

之前对话消息同时写两份：
- **MySQL** `messages` 表：由 API 路由层写入，供前端展示
- **SQLite** `app.db` 的 `conversation_messages` 表：由 Agent 写入，供 Agent 加载历史

Agent 读 SQLite、前端读 MySQL，两套存储可能不一致；且 Agent 按 `user_id` 加载历史，
同一用户不同对话的历史会串在一起。

### 改动概述

Agent 改为直接从 MySQL `messages` 表按 `conversation_id` 加载历史，
消息的写入统一由 API 路由层负责，Agent 不再单独写 SQLite。

### 修改文件

#### 1. `app/services/chat_history_service.py`（完全重写）

| 改动点 | 旧版 | 新版 |
|---|---|---|
| 数据库 | SQLite `app.db` | MySQL（pymysql 同步引擎） |
| ORM 模型 | `ConversationMessage`（app.db.models） | `Message`（app.models，和前端共用） |
| 查询维度 | 按 `user_id`（跨对话混在一起） | 按 `conversation_id`（精确到当前对话） |
| 写入方法 | 有 `save_message()` | **删除**，写入由 API 层统一负责 |
| 其他方法 | `clear_history` / `count_messages` | 删除（无人调用，对话删除由 API 级联处理） |
| 引擎参数 | 默认 | 加了 `pool_pre_ping` / `pool_recycle` 防断连 |

保留 `get_recent_messages(conversation_id, limit=20)` 方法签名（参数从 user_id 改为 conversation_id），
返回 LangChain `HumanMessage` / `AIMessage` 列表，行为不变。

#### 2. `app/agent/react_agent.py`

- `execute_stream()` 新增 `conversation_id: int = None` 参数
- 历史加载从 `chat_history_service.get_recent_messages(user_id)` 改为 `get_recent_messages(conversation_id)`
- `conversation_id=None` 时（CLI 模式）不加载历史
- **删除**了 `chat_history_service.save_message()` 两次调用（用户消息 + AI回复），
  改由 API 层统一持久化
- 保留 AI 回答提取逻辑（仍需供记忆提取 `extract_and_save` 使用）

#### 3. `app/services/chat_service.py`

- `chat()` 和 `chat_stream()` 新增 `conversation_id` 参数，透传给 `execute_stream()`

#### 4. `app/api/chat.py`（核心时序调整）

**旧时序**（有双写问题）：
```
1. 保存用户消息到 MySQL
2. Agent 从 SQLite 加载历史（不含当前消息）
3. Agent 执行
4. Agent 保存用户消息 + AI回复到 SQLite  ← 双写
5. API 保存 AI回复到 MySQL
```

**新时序**（单一数据源）：
```
1. 创建/获取对话（MySQL）
2. Agent 从 MySQL 加载历史（此时当前消息尚未保存，不会重复）
3. Agent 执行
4. API 统一保存用户消息 + AI回复到 MySQL  ← 只写一次
```

关键改动：用户消息的保存从"Agent 调用前"移到"Agent 执行后"，
和 AI 回复在同一个事务中提交。即使 Agent 出错，用户消息也会保存。

### 数据流对比

```
旧：前端 → API(写MySQL) → Agent(读SQLite + 写SQLite) → API(写MySQL)
                          ↑ 两套存储，可能不一致

新：前端 → API → Agent(读MySQL) → API(写MySQL)
                    ↑ 一套存储，读写一致
```

### 测试验证

- ✅ 多轮对话：第二轮用"它"追问，Agent 正确识别指代科沃斯T20 PRO
- ✅ MySQL 中恰好 4 条消息（2轮×2条），无双写
- ✅ SQLite `conversation_messages` 表无新消息
- ✅ 后端启动无报错，4张表正常
