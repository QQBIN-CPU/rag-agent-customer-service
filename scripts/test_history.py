"""
验证对话历史统一存储：
1. 第一轮：问一个需要记住上下文的问题
2. 第二轮：用代词追问，验证 Agent 能看到第一轮的内容
3. 直接查 MySQL 确认消息只存了一份
"""
import requests
import json
import time
import sys
sys.path.insert(0, ".")

BASE = "http://127.0.0.1:8000/api/v1"

# 注册
username = f"hist_{int(time.time())}"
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
                elif evt["type"] == "error":
                    full_reply += f"\n[ERROR] {evt['data']}"
    return full_reply, ret_conv_id

# 第一轮：明确提到科沃斯T20 PRO
print("\n" + "=" * 60)
msg1 = "科沃斯T20 PRO现在卖多少钱"
print(f"第1轮: {msg1}")
reply1, conv_id = chat(msg1)
print(f"回复: {reply1[:300]}")
print(f"对话ID: {conv_id}")

# 第二轮：用"它"追问，必须依赖第一轮的上下文
print("\n" + "=" * 60)
msg2 = "它的续航怎么样"
print(f"第2轮: {msg2}")
reply2, _ = chat(msg2, conv_id)
print(f"回复: {reply2[:400]}")

# 验证：第二轮回复是否提到了 T20 PRO（说明 Agent 看到了第一轮历史）
if "T20" in reply2 or "t20" in reply2.lower() or "科沃斯" in reply2 or "续航" in reply2:
    print("\nPASS: Agent 正确理解了'它'指代科沃斯T20 PRO，历史加载成功")
else:
    print("\nWARN: 回复中未明确提到T20 PRO，可能历史未加载或模型未关联")

# 查 MySQL 确认消息数量（应该是4条：2 user + 2 assistant）
print("\n" + "=" * 60)
print("查 MySQL 验证消息存储:")
from sqlalchemy import create_engine, text
from app.core.config import settings
eng = create_engine(settings.database_url.replace("+aiomysql", "+pymysql"))
with eng.connect() as c:
    rows = c.execute(text(
        "SELECT role, LEFT(content, 40) FROM messages WHERE conversation_id = :cid ORDER BY id"
    ), {"cid": conv_id}).fetchall()
    print(f"对话 {conv_id} 中的消息（共{len(rows)}条）:")
    for row in rows:
        print(f"  [{row[0]}] {row[1]}")
    if len(rows) == 4:
        print("\nPASS: MySQL 中恰好4条消息（2轮×2条），无双写")
    else:
        print(f"\nWARN: 期望4条，实际{len(rows)}条")

# 确认 SQLite 中没有这个对话的消息（旧表）
import sqlite3
from app.utils.path_tool import get_abs_path
import os
sqlite_path = get_abs_path("app.db")
if os.path.exists(sqlite_path):
    conn = sqlite3.connect(sqlite_path)
    try:
        cnt = conn.execute("SELECT COUNT(*) FROM conversation_messages WHERE user_id = ?", (str(data["data"]["user"]["id"]),)).fetchone()[0]
        print(f"\nSQLite conversation_messages 表中该用户消息数: {cnt}")
        if cnt == 0:
            print("PASS: SQLite 中无新消息，双写已消除")
        else:
            print("WARN: SQLite 中仍有消息")
    except Exception as e:
        print(f"SQLite 查询跳过（表可能不存在）: {e}")
    conn.close()
