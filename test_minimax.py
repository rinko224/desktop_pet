import os
import urllib.request
import json
from core.util.env_manager import read_env

env = read_env()
api_key = env.get("LLM_API_KEY")
base_url = env.get("LLM_BASE_URL", "https://api.minimaxi.com/v1")
model = env.get("LLM_MODEL", "MiniMax-M2.7")

payload = {
    "model": model,
    "messages": [
        {"role": "system", "content": "You are a helpful assistant."},
        {"role": "user", "content": "file:///D:/desktop_pet/others.md\n你能读一下这个吗"}
    ],
    "stream": True,
    "max_tokens": 100
}

data = json.dumps(payload).encode("utf-8")
req = urllib.request.Request(f"{base_url}/chat/completions", data=data, headers={
    "Content-Type": "application/json",
    "Authorization": f"Bearer {api_key}"
})

try:
    with urllib.request.urlopen(req) as response:
        print(f"Status: {response.status}")
        for line in response:
            print(line.decode("utf-8").strip())
except urllib.error.HTTPError as e:
    print(f"HTTPError: {e.code}")
    print(e.read().decode("utf-8"))
except Exception as e:
    print(f"Error: {e}")
