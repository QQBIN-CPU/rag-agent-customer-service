"""
验证双重规划修复：
1. 两轮对话
2. 检查第二轮输出中没有重复的规划阶段
3. 检查数据库中 AI 消息只包含纯回答（不含规划脚手架）
"""
import requests
import json
import time
import sys
sys.path.insert(0, ".")

BASE = "http://127.0.0.1:8000/api/v1"

username = f"fix_{int(time.time())}"
r = requests.post(f"{BASE}/auth/register", json={
    "username": username, "password": "123456", "confirm_password": "123456",
})
data = r.json()
token = data["data"]["access_token"]
headers = {"Authorization": f"Bearer {token}"}
print(f"用户: {username}")

def chat(message, conv_id=None):
    payload = {"message": message}
    if conv_id:
        payload["conversation_id"] = conv_id
    full_reply = ""
    ret_conv_id = None
    with requests.post(f"{BASE}/chat/send", json=payload, headers=headers, stream=True) as r:
        for line in r.iter_lines(decode_unicode=True):
            if line and line.startswith("data: "):
                evt = json.loads(line[6:])
                if evt["type"] == "start":
                    ret_conv_id = evt["data"]["conversation_id"]
                elif evt["type"] == "content":
                    full_reply += evt["data"]
    return full_reply, ret_conv_id

# 第一轮
print("\n" + "=" * 60)
msg1 = "科沃斯T20 PRO多少钱"
print(f"第1轮: {msg1}")
reply1, conv_id = chat(msg1)
# 检查第一轮有几个规划阶段
plan_count_1 = reply1.count("【阶段1：任务规划】")
exec_count_1 = reply1.count("【阶段2：任务执行】")
print(f"第1轮 - 规划阶段出现次数: {plan_count_1}, 执行阶段出现次数: {exec_count_1}")
print(f"第1轮回复末尾: ...{reply1[-200:]}")

# 第二轮（用代词追问，触发历史加载）
print("\n" + "=" * 60)
msg2 = "它的续航怎么样"
print(f"第2轮: {msg2}")
reply2, _ = chat(msg2, conv_id)
plan_count_2 = reply2.count("【阶段1：任务规划】")
exec_count_2 = reply2.count("【阶段2：任务执行】")
print(f"第2轮 - 规划阶段出现次数: {plan_count_2}, 执行阶段出现次数: {exec_count_2}")
print(f"第2轮回复末尾: ...{reply2[-300:]}")

# 验证结果
print("\n" + "=" * 60)
if plan_count_1 == 1 and exec_count_1 == 1:
    print("PASS: 第1轮只有1个规划+1个执行阶段")
else:
    print(f"FAIL: 第1轮规划{plan_count_1}次/执行{exec_count_1}次")

if plan_count_2 == 1 and exec_count_2 == 1:
    print("PASS: 第2轮只有1个规划+1个执行阶段（双重规划已修复）")
else:
    print(f"FAIL: 第2轮规划{plan_count_2}次/执行{exec_count_2}次")

# 检查数据库中 AI 消息不包含规划脚手架
print("\n" + "=" * 60)
from sqlalchemy import create_engine, text
from app.core.config import settings
eng = create_engine(settings.database_url.replace("+aiomysql", "+pymysql"))
with eng.connect() as c:
    rows = c.execute(text(
        "SELECT id, role, content FROM messages WHERE conversation_id = :cid ORDER BY id"
    ), {"cid": conv_id}).fetchall()
    print(f"数据库中消息数: {len(rows)}")
    for row in rows:
        has_scaffold = "阶段1" in row[2] or "========" in row[2]
        print(f"  id={row[0]} role={row[1]} 含脚手架={has_scaffold} 前80字: {row[2][:80]}")
        if row[1] == "assistant" and has_scaffold:
            print("  FAIL: AI消息仍包含规划脚手架！")
        elif row[1] == "assistant" and not has_scaffold:
            print("  PASS: AI消息只包含纯回答")
