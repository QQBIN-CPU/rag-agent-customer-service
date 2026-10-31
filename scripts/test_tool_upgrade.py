"""验证三个工具改进后的逻辑"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from datetime import datetime

# 1. 测试 get_current_month
print("=" * 50)
print("1. 测试 get_current_month")
from app.agent.tools.agent_tools import get_current_month
month = get_current_month.invoke({})
expected = datetime.now().strftime("%Y-%m")
print(f"   返回值: {month}")
print(f"   期望值: {expected}")
assert month == expected, f"月份不匹配: {month} != {expected}"
print("   ✅ 返回真实当前月份")

# 2. 测试 get_user_id（无上下文时随机生成）
print("\n" + "=" * 50)
print("2. 测试 get_user_id")
from app.agent.tools.agent_tools import get_user_id
from app.agent.tools.memory_tools import current_user_id

# 2a. 无上下文时随机分配
uid1 = get_user_id.invoke({})
print(f"   无上下文时返回: {uid1}")
assert uid1 in ["1001","1002","1003","1004","1005","1006","1007","1008","1009","1010"]
print("   ✅ 无上下文时随机分配有效用户ID")

# 2b. 设置上下文后，返回固定值
token = current_user_id.set("1003")
uid2 = get_user_id.invoke({})
uid3 = get_user_id.invoke({})
print(f"   设置上下文(1003)后第一次: {uid2}")
print(f"   设置上下文(1003)后第二次: {uid3}")
assert uid2 == "1003", f"应返回1003，实际{uid2}"
assert uid3 == "1003", f"应返回1003，实际{uid3}"
print("   ✅ 有上下文时返回固定用户ID，多次调用一致")
current_user_id.reset(token)

# 3. 测试 get_user_location
print("\n" + "=" * 50)
print("3. 测试 get_user_location")
from app.agent.tools.agent_tools import get_user_location

# 3a. 无上下文时返回"未知"
# 注意：get_user_id 测试已经 reset 了 token，这里应该是 unknown
loc0 = get_user_location.invoke({})
print(f"   无上下文时返回: {loc0}")
assert loc0 == "未知", f"应返回'未知'，实际{loc0}"
print("   ✅ 无上下文时返回'未知'")

# 3b. 不同用户返回不同城市（和地址簿一致）
from app.services.order_service import USER_ADDRESS_BOOK
print(f"   地址簿: {USER_ADDRESS_BOOK}")

for test_uid in ["1001", "1002", "1003", "1005"]:
    token = current_user_id.set(test_uid)
    city = get_user_location.invoke({})
    expected_city = USER_ADDRESS_BOOK[test_uid]
    print(f"   用户{test_uid} → 城市: {city}（期望: {expected_city}）")
    assert city == expected_city, f"用户{test_uid}应返回{expected_city}，实际{city}"
    current_user_id.reset(token)
print("   ✅ 各用户城市与地址簿一致")

# 3c. 同一用户多次调用返回相同城市
token = current_user_id.set("1001")
cities = [get_user_location.invoke({}) for _ in range(3)]
print(f"   用户1001调用3次: {cities}")
assert all(c == "深圳" for c in cities)
current_user_id.reset(token)
print("   ✅ 同一用户城市固定不变")

# 4. 测试 Agent 初始化
print("\n" + "=" * 50)
print("4. 测试 Agent 初始化")
from app.agent.react_agent import ReactAgent
agent = ReactAgent()
tool_names = [t.name for t in agent.tools]
print(f"   Agent 注册了 {len(tool_names)} 个工具")
for name in ["get_user_id", "get_user_location", "get_current_month",
             "query_order", "create_repair_ticket"]:
    assert name in tool_names, f"{name} 未注册!"
print("   ✅ 所有工具注册成功")

# 5. 测试 FastAPI 应用导入
print("\n" + "=" * 50)
print("5. 测试 FastAPI 应用导入")
import main
print(f"   FastAPI app: {main.app.title} v{main.app.version}")
routes = [r.path for r in main.app.routes if hasattr(r, 'path')]
print(f"   路由数量: {len(routes)}")
print("   ✅ 后端应用导入正常")

print("\n" + "=" * 50)
print("✅ 所有测试通过，前后端兼容")
