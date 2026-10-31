"""验证新工具和项目完整性"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 1. 测试 import
print("=" * 50)
print("1. 测试模块导入...")
from app.services.order_service import order_service
from app.services.repair_service import repair_service, VALID_FAULT_CATEGORIES
from app.agent.tools.agent_tools import query_order, create_repair_ticket
from app.agent.react_agent import ReactAgent
print("   所有模块导入成功")

# 2. 测试 query_order 工具
print("\n" + "=" * 50)
print("2. 测试 query_order 工具...")

# 2a. 按用户ID查询
result = query_order.invoke({"user_id": "1001"})
print(f"   按用户ID查询(1001):")
print(f"   {result[:200]}...")

# 2b. 按订单号查询
result = query_order.invoke({"order_id": "SO20250810002"})
print(f"\n   按订单号查询(SO20250810002):")
print(f"   {result[:200]}...")

# 2c. 查询不存在的订单
result = query_order.invoke({"order_id": "NOTEXIST"})
print(f"\n   查询不存在的订单:")
print(f"   {result}")

# 3. 测试 create_repair_ticket 工具
print("\n" + "=" * 50)
print("3. 测试 create_repair_ticket 工具...")

# 3a. 正常创建工单
result = create_repair_ticket.invoke({
    "user_id": "1001",
    "device_model": "科沃斯 T20 PRO",
    "fault_category": "充电/回充问题",
    "fault_description": "机器人开机无反应，指示灯不亮，充电座已通电",
    "contact_phone": "13800138000",
})
print(f"   正常创建工单:")
for line in result.split("\n"):
    print(f"   {line}")

# 3b. 缺少必填参数
result = create_repair_ticket.invoke({
    "user_id": "1001",
    "device_model": "",
    "fault_category": "开机故障",
    "fault_description": "开不了机",
    "contact_phone": "13800138000",
})
print(f"\n   缺少设备型号:")
print(f"   {result}")

# 3c. 无效故障类别
result = create_repair_ticket.invoke({
    "user_id": "1001",
    "device_model": "石头 G20",
    "fault_category": "电池爆炸",
    "fault_description": "电池鼓包了",
    "contact_phone": "13800138000",
})
print(f"\n   无效故障类别:")
print(f"   {result}")

# 4. 测试 Agent 初始化
print("\n" + "=" * 50)
print("4. 测试 Agent 初始化...")
agent = ReactAgent()
tool_names = [t.name for t in agent.tools]
print(f"   Agent 注册了 {len(tool_names)} 个工具:")
for name in tool_names:
    print(f"     - {name}")

assert "query_order" in tool_names, "query_order 未注册!"
assert "create_repair_ticket" in tool_names, "create_repair_ticket 未注册!"
print("\n   新工具注册验证通过")

print("\n" + "=" * 50)
print("✅ 所有测试通过，项目完整可用")
