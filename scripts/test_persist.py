"""
工单持久化验证：
1. 单轮创建工单（信息完整）
2. 查询工单确认
3. 直接查数据库确认持久化
"""
import requests
import json
import time
import re

BASE = "http://127.0.0.1:8000/api/v1"

# 注册
username = f"persist_{int(time.time())}"
r = requests.post(f"{BASE}/auth/register", json={
    "username": username, "password": "123456", "confirm_password": "123456",
})
data = r.json()
token = data["data"]["access_token"]
user_id = data["data"]["user"]["id"]
headers = {"Authorization": f"Bearer {token}"}
print(f"用户: {username}, ID={user_id}")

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

# 一次性提供所有信息
print("\n" + "=" * 60)
msg = "我要报修，设备是科沃斯T20 PRO，故障类别是充电/回充问题，故障描述是充电时指示灯闪烁但充不进电，已经3天了，我的电话是13800138000"
print(f"发送: {msg}")
reply = chat(msg)
print(reply[:800])

# 提取工单号
m = re.search(r'RT\d+', reply)
ticket_id = m.group() if m else None
print(f"\n工单号: {ticket_id}")

# 直接查数据库验证持久化
print("\n" + "=" * 60)
print("直接查 MySQL 验证持久化:")
import sys
sys.path.insert(0, ".")
from sqlalchemy import create_engine, text
from app.core.config import settings
eng = create_engine(settings.database_url.replace("+aiomysql", "+pymysql"))
with eng.connect() as c:
    rows = c.execute(text(
        "SELECT ticket_id, user_id, device_model, fault_category, status, contact_phone "
        "FROM repair_tickets WHERE ticket_id = :tid"
    ), {"tid": ticket_id}).fetchall()
    if rows:
        for row in rows:
            print(f"  工单号: {row[0]}")
            print(f"  用户ID: {row[1]}")
            print(f"  设备型号: {row[2]}")
            print(f"  故障类别: {row[3]}")
            print(f"  状态: {row[4]}")
            print(f"  电话: {row[5]}")
        print("\nPASS: 工单已持久化到 MySQL")
    else:
        print("FAIL: 数据库中未找到工单")
