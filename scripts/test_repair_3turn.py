"""
3轮对话测试：验证创建售后工单完整流程
第1轮：报修 → Agent追问电话和设备型号
第2轮：给电话 → Agent追问设备型号（用户12无订单）
第3轮：给设备型号 → Agent必须调用 create_repair_ticket
"""
import requests
import json
import time
import re

BASE = "http://127.0.0.1:8000/api/v1"

username = f"repair3_{int(time.time())}"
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

# 第1轮
print("\n" + "=" * 60)
cid, r1 = chat("我要报修，设备充不进电")
print(r1[:400])

# 第2轮：给电话
print("\n" + "=" * 60)
cid, r2 = chat("我的电话是13800138000", conv_id=cid)
print(r2[:500])

# 第3轮：给设备型号
print("\n" + "=" * 60)
cid, r3 = chat("设备是科沃斯T20 PRO", conv_id=cid)
print(r3[:800])

# 验证
print("\n" + "=" * 60)
print("验证结果：")
m = re.search(r'RT\d+', r3)
if m:
    print(f"PASS: 第3轮成功创建工单，工单号: {m.group()}")
else:
    print("FAIL: 第3轮没有创建工单")

if "科沃斯" in r3 and "T20" in r3:
    print("PASS: 工单包含正确的设备型号")
if "13800138000" in r3:
    print("PASS: 工单包含正确的电话号码")
if "充电" in r3:
    print("PASS: 工单包含正确的故障类别")
if "保存失败" in r3 or "无法识别用户" in r3:
    print("FAIL: save_memory 仍有错误")
else:
    print("PASS: save_memory 正常")
