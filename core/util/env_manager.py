import os
from pathlib import Path

ENV_PATH = Path(__file__).parent.parent.parent / ".env"

def read_env():
    """读取 .env 文件返回字典，如果文件不存在则返回空字典"""
    env_vars = {}
    if not ENV_PATH.exists():
        return env_vars
    
    with open(ENV_PATH, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
                value = value[1:-1]
            env_vars[key] = value
            
    return env_vars

def write_env(updates):
    """更新 .env 文件。保持原有注释和顺序，更新存在的键，追加新的键"""
    if not ENV_PATH.exists():
        ENV_PATH.touch()
        
    lines = []
    with open(ENV_PATH, "r", encoding="utf-8") as f:
        lines = f.readlines()
        
    new_lines = []
    updated_keys = set()
    
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            new_lines.append(line)
            continue
            
        key = stripped.partition("=")[0].strip()
        if key in updates:
            new_lines.append(f"{key}={updates[key]}\n")
            updated_keys.add(key)
        else:
            new_lines.append(line)
            
    # 追加新的键
    for key, value in updates.items():
        if key not in updated_keys:
            new_lines.append(f"{key}={value}\n")
            
    with open(ENV_PATH, "w", encoding="utf-8") as f:
        f.writelines(new_lines)
