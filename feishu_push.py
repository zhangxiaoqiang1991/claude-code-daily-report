#!/usr/bin/env python3
"""
飞书消息推送工具
用法: python3 feishu_push.py <title> <content> [content_file]
  - title: 消息卡片标题
  - content: 消息内容（或 content_file 路径）
  - content_file: 可选，读取文件作为内容
"""
import json, os, sys, subprocess

def push(title, content):
    # 获取飞书 token
    app_id = os.environ.get('FEISHU_APP_ID')
    app_secret = os.environ.get('FEISHU_APP_SECRET')
    if not app_id or not app_secret:
        print("❌ 未配置 FEISHU_APP_ID / FEISHU_APP_SECRET")
        return False

    result = subprocess.run([
        'curl', '-s', '-X', 'POST',
        'https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal',
        '-H', 'Content-Type: application/json',
        '-d', json.dumps({"app_id": app_id, "app_secret": app_secret})
    ], capture_output=True, text=True)
    token = json.loads(result.stdout).get('tenant_access_token', '')
    if not token:
        print("❌ 飞书 token 获取失败")
        return False

    USER_OPEN_ID = os.environ.get('FEISHU_OPEN_ID', '')
    if not USER_OPEN_ID:
        print("❌ 未配置 FEISHU_OPEN_ID（飞书用户 Open ID）")
        return False

    # 消息卡片（前 3000 字）
    first_part = content[:3000]
    card = {
        "config": {"wide_screen_mode": True},
        "header": {"title": {"tag": "plain_text", "content": title}, "template": "blue"},
        "elements": [{"tag": "markdown", "content": first_part}]
    }
    payload = {"receive_id": USER_OPEN_ID, "msg_type": "interactive",
               "content": json.dumps(card, ensure_ascii=False)}
    subprocess.run(['curl', '-s', '-X', 'POST',
        'https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type=open_id',
        '-H', f'Authorization: Bearer {token}', '-H', 'Content-Type: application/json',
        '-d', json.dumps(payload, ensure_ascii=False)])

    # 剩余内容分段推送
    remaining = content[3000:]
    for i in range(0, len(remaining), 3000):
        chunk = remaining[i:i+3000]
        payload = {"receive_id": USER_OPEN_ID, "msg_type": "text",
                   "content": json.dumps({"text": f"📎 续:\n\n{chunk}"}, ensure_ascii=False)}
        subprocess.run(['curl', '-s', '-X', 'POST',
            'https://open.feishu.cn/open-apis/im/v1/messages?receive_id_type=open_id',
            '-H', f'Authorization: Bearer {token}', '-H', 'Content-Type: application/json',
            '-d', json.dumps(payload, ensure_ascii=False)])
    return True

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("用法: python3 feishu_push.py <title> <content|->")
        sys.exit(1)
    title = sys.argv[1]
    if sys.argv[2] == "-":
        content = sys.stdin.read()
    elif len(sys.argv) > 3:
        with open(sys.argv[2]) as f:
            content = f.read()
    else:
        content = sys.argv[2]
    push(title, content)
