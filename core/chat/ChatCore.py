import json
import uuid
import requests
from core.util.load_persona import load_persona
from core.config import config

BACKEND_URL = "http://127.0.0.1:8080"


class ChatCore:
    def __init__(self):
        self.emotion = "neutral"
        self.session_id = str(uuid.uuid4())
        self.message_history = []

    def get_response_sync(self, message_history):
        url = f"{BACKEND_URL}/api/chat"
        persona_key = config.user_config.get("persona", "ran")
        persona = load_persona(persona_key)
        payload = {
            "messageHistory": message_history,
            "personaName": persona.get("name", persona_key) if isinstance(persona, dict) else persona_key,
            "sessionId": self.session_id
        }

        print(f"[ChatCore] 请求后端: {url}")
        print(f"[ChatCore] payload: {json.dumps(payload, ensure_ascii=False)[:200]}...")

        try:
            response = requests.post(url, json=payload, timeout=60)
        except requests.exceptions.ConnectionError as e:
            raise RuntimeError(f"无法连接到Java后端 ({BACKEND_URL})，请确认后端已启动: {e}")
        except requests.exceptions.Timeout:
            raise RuntimeError("连接Java后端超时")

        print(f"[ChatCore] 后端响应状态: {response.status_code}")
        response.raise_for_status()

        data = response.json()
        response_text = data.get("response", "")
        emotion = data.get("emotion", "neutral")

        print(f"[ChatCore] 完整回复长度: {len(response_text)}, 情感: {emotion}")
        self.emotion = emotion
        return response_text
