"""
多轮对话测试：验证创建售后工单的完整流程
第1轮：用户报修 → Agent追问电话
第2轮：用户给电话 → Agent应调用 query_order + create_repair_ticket
"""
import requests
import json
import time

BASE = "http://127.0.0.1:8000/api/v1"

# 注册新用户
username = f"repair_test_{int(time.time())}"
r = requests.post(f"{BASE}/auth/register", json={
    "username": username, "password": "123456", "confirm_password": "123456",
})
data = r.json()
token = data["data"]["access_token"]
user_id = data["data"]["user"]["id"]
headers = {"Authorization": f"Bearer {token}"}
print(f"用户: {username}, ID={user_id}")

def chat(message, conv_id=None):
    payload = {"message": message}
    if conv_id:
        payload["conversation_id"] = conv_id
    full_reply = ""
    cid = conv_id
    with requests.post(f"{BASE}/chat/send", json=payload, headers=headers, stream=True) as r:
        for line in r.iter_lines(decode_unicode=True):
            if line and line.startswith("data: "):
                evt = json.loads(line[6:])
                if evt["type"] == "start":
                    cid = evt["data"]["conversation_id"]
                elif evt["type"] == "content":
                    full_reply += evt["data"]
                elif evt["type"] == "error":
                    full_reply += f"\n[ERROR] {evt['data']}"
    return cid, full_reply

# 第1轮：报修
print("\n" + "=" * 60)
print("第1轮：我要报修，设备充不进电")
cid, reply1 = chat("我要报修，设备充不进电")
print(reply1[:600])

# 第2轮：给电话（使用同一个 conversation_id）
print("\n" + "=" * 60)
print("第2轮：我的电话是13800138000")
cid, reply2 = chat("我的电话是13800138000", conv_id=cid)
print(reply2[:800])

# 验证
print("\n" + "=" * 60)
print("验证结果：")
if "RT" in reply2 and "工单" in reply2:
    print("PASS: 第2轮成功调用 create_repair_ticket，返回了工单号")
    # 提取工单号
    import re
    m = re.search(r'RT\d+', reply2)
    if m:
        print(f"  工单号: {m.group()}")
else:
    print("FAIL: 第2轮没有创建工单")

if "保存失败" in reply2:
    print("FAIL: save_memory 仍然报错（ContextVar 问题未修复）")
else:
    print("PASS: save_memory 不再报'无法识别用户'")

if "13800138000" in reply2:
    print("PASS: 回复中包含用户提供的电话号码")
