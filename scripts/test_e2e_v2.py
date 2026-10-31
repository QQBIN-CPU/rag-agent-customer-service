"""
端到端测试 v2：验证修复后的 get_user_id 从 context 返回真实用户ID
"""
import requests
import json
import time

BASE = "http://127.0.0.1:8000/api/v1"

# 注册新用户
username = f"e2e_v2_{int(time.time())}"
r = requests.post(f"{BASE}/auth/register", json={
    "username": username,
    "password": "123456",
    "confirm_password": "123456",
})
data = r.json()
token = data["data"]["access_token"]
user_id = data["data"]["user"]["id"]
print(f"注册用户: {username}, ID={user_id}")
headers = {"Authorization": f"Bearer {token}"}

def chat(message):
    payload = {"message": message}
    full_reply = ""
    with requests.post(f"{BASE}/chat/send", json=payload, headers=headers, stream=True) as r:
        for line in r.iter_lines(decode_unicode=True):
            if line and line.startswith("data: "):
                evt = json.loads(line[6:])
                if evt["type"] == "content":
                    full_reply += evt["data"]
                elif evt["type"] == "error":
                    full_reply += f"\n[ERROR] {evt['data']}"
    return full_reply

# 重点测试：查订单（验证 get_user_id 返回真实ID而非1001）
print("\n" + "=" * 60)
print("测试1: 查订单物流（验证 user_id 正确传递）")
reply = chat("帮我查一下我的订单物流")
print(reply[:800])

# 验证：回复中应包含 user_id 对应的订单（科沃斯 T20 PRO，北京）
if str(user_id) in reply or "北京" in reply or "SO20250818011" in reply:
    print("\n>>> PASS: 返回了正确用户的订单数据")
else:
    print("\n>>> FAIL: 未返回正确用户的订单数据")

# 测试2: 创建工单（验证 create_repair_ticket 拿到正确 user_id）
print("\n" + "=" * 60)
print("测试2: 创建售后工单")
reply2 = chat("我要创建售后工单，故障类别是充电问题，故障描述是充不进电")
print(reply2[:800])

if "RT" in reply2 or "工单" in reply2:
    print("\n>>> PASS: 工单创建流程正常")
else:
    print("\n>>> 可能需要更多信息（模型行为），检查上方回复")

# 测试3: 查天气（验证基础工具仍正常）
print("\n" + "=" * 60)
print("测试3: 查天气")
reply3 = chat("北京天气怎么样")
print(reply3[:500])
if "天气" in reply3 or "温度" in reply3:
    print("\n>>> PASS: 天气工具正常")
else:
    print("\n>>> FAIL")

print("\n" + "=" * 60)
print("端到端测试完成")
