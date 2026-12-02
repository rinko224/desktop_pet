import json
import os
from pathlib import Path

PERSONA_DIR = Path("resource/persona")


def list_personas() -> list[str]:
    """列出 resource/persona 下所有可用人设名（不含 .json 后缀）"""
    if not PERSONA_DIR.exists():
        return ["ran"]
    names = sorted(p.stem for p in PERSONA_DIR.glob("*.json"))
    return names or ["ran"]


def load_persona(name: str = "ran") -> dict:
    path = PERSONA_DIR / f"{name}.json"
    if not path.exists():
        path = PERSONA_DIR / "ran.json"
    if not path.exists():
        return {"name": name or "ran", "system_prompt": ""}
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)
