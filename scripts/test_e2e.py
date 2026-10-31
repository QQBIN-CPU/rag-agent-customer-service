"""
端到端测试：通过 FastAPI HTTP 接口（模拟前端）测试 SSE 对话
覆盖：RAG问答、query_order、create_repair_ticket、get_user_id/get_user_location/get_current_month
"""
import requests
import json
import time

BASE = "http://127.0.0.1:8000/api/v1"

# 1. 注册/登录
print("=" * 60)
print("1. 注册测试用户")
r = requests.post(f"{BASE}/auth/register", json={
    "username": f"e2e_test_{int(time.time())}",
    "password": "123456",
    "confirm_password": "123456",
})
data = r.json()
token = data["data"]["access_token"]
user_id = data["data"]["user"]["id"]
print(f"   用户ID: {user_id}, Token: {token[:30]}...")

headers = {"Authorization": f"Bearer {token}"}

def chat(message, conv_id=None):
    """发送消息，收集 SSE 流"""
    payload = {"message": message}
    if conv_id:
        payload["conversation_id"] = conv_id

    full_reply = ""
    cid = None
    tool_calls = []
    with requests.post(f"{BASE}/chat/send", json=payload, headers=headers, stream=True) as r:
        for line in r.iter_lines(decode_unicode=True):
            if line and line.startswith("data: "):
                evt = json.loads(line[6:])
                if evt["type"] == "start":
                    cid = evt["data"]["conversation_id"]
                elif evt["type"] == "content":
                    full_reply += evt["data"]
                elif evt["type"] == "end":
                    pass
                elif evt["type"] == "error":
                    full_reply += f"\n[ERROR] {evt['data']}"
    return cid, full_reply


# 测试用例
test_cases = [
    ("RAG问答", "扫地机器人充电时指示灯闪烁正常吗？"),
    ("查订单(可能无数据)", "帮我查一下我的订单物流"),
    ("创建工单", "我要报修，设备开不了机，故障类别是开机故障，描述是按电源键没反应"),
    ("天气工具", "深圳今天天气怎么样？"),
]

for name, msg in test_cases:
    print("\n" + "=" * 60)
    print(f"测试: {name}")
    print(f"用户: {msg}")
    t0 = time.time()
    cid, reply = chat(msg)
    elapsed = time.time() - t0
    print(f"AI回复 ({elapsed:.1f}s): {reply[:500]}")
    if len(reply) > 500:
        print(f"   ...(共{len(reply)}字)")
    print(f"对话ID: {cid}")

print("\n" + "=" * 60)
print("端到端测试完成")
