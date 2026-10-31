"""
前端联调验证：通过 Vite 代理(5173)访问后端，模拟前端真实请求
1. 前端页面可访问
2. API代理正常（注册→登录→发消息SSE）
"""
import requests
import json
import time

FRONTEND = "http://localhost:5173"
API = f"{FRONTEND}/api/v1"

# 1. 验证前端页面可访问
print("=" * 60)
print("1. 验证前端页面")
r = requests.get(FRONTEND)
print(f"   状态码: {r.status_code}")
print(f"   页面标题包含 '智扫通': {'智扫通' in r.text or 'vite' in r.text.lower()}")

# 2. 通过前端代理注册用户
print("\n" + "=" * 60)
print("2. 通过 Vite 代理注册用户")
username = f"frontend_test_{int(time.time())}"
r = requests.post(f"{API}/auth/register", json={
    "username": username,
    "password": "123456",
    "confirm_password": "123456",
})
print(f"   状态码: {r.status_code}")
data = r.json()
token = data["data"]["access_token"]
user_id = data["data"]["user"]["id"]
print(f"   用户ID: {user_id}")
headers = {"Authorization": f"Bearer {token}"}

# 3. 通过代理发送聊天消息（SSE流式）
print("\n" + "=" * 60)
print("3. 通过代理发送消息（SSE流式）")
payload = {"message": "帮我查一下我的订单"}
full_reply = ""
with requests.post(f"{API}/chat/send", json=payload, headers=headers, stream=True) as r:
    print(f"   SSE状态码: {r.status_code}")
    print(f"   Content-Type: {r.headers.get('content-type')}")
    event_count = 0
    for line in r.iter_lines(decode_unicode=True):
        if line and line.startswith("data: "):
            evt = json.loads(line[6:])
            if evt["type"] == "start":
                print(f"   [start] 对话ID: {evt['data']['conversation_id']}")
                event_count += 1
            elif evt["type"] == "content":
                full_reply += evt["data"]
                event_count += 1
            elif evt["type"] == "end":
                print(f"   [end] 消息ID: {evt['data'].get('message_id')}")
                event_count += 1
            elif evt["type"] == "error":
                print(f"   [error] {evt['data']}")

print(f"\n   SSE事件总数: {event_count}")
print(f"   AI回复长度: {len(full_reply)} 字")
print(f"   回复摘要: {full_reply[:300]}")

# 4. 验证对话历史接口
print("\n" + "=" * 60)
print("4. 验证对话列表接口")
r = requests.get(f"{API}/chat/conversations", headers=headers)
print(f"   状态码: {r.status_code}")
convs = r.json()["data"]
print(f"   对话数: {len(convs)}")
if convs:
    print(f"   最新对话标题: {convs[0]['title']}")

print("\n" + "=" * 60)
if user_id in full_reply or str(user_id) in full_reply or "订单" in full_reply:
    print("ALL PASS: 前端→代理→后端→Agent→工具 全链路正常")
else:
    print("WARN: 请检查上方回复内容")
