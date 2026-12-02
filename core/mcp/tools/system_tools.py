"""
System Tools Module

Provides tools for interacting with the local filesystem and executing terminal commands.
These are critical for Agentic capabilities.
"""

import os
import subprocess
from core.mcp.registry import register_tool

def _read_file(arguments: dict) -> str:
    path = arguments.get("path")
    if not path:
        return "Error: 'path' is required"
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    except Exception as e:
        return f"Error reading file: {str(e)}"

def _write_file(arguments: dict) -> str:
    path = arguments.get("path")
    content = arguments.get("content")
    if not path or content is None:
        return "Error: 'path' and 'content' are required"
    try:
        # Create directories if they don't exist
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        return f"Successfully wrote to {path}"
    except Exception as e:
        return f"Error writing file: {str(e)}"

def _execute_bash(arguments: dict) -> str:
    command = arguments.get("command")
    if not command:
        return "Error: 'command' is required"
    try:
        # On Windows, we use powershell for better script support
        result = subprocess.run(
            ["powershell", "-Command", command],
            capture_output=True,
            text=True,
            timeout=30 # 30 seconds timeout
        )
        output = result.stdout
        if result.stderr:
            output += f"\n--- STDERR ---\n{result.stderr}"
        return output.strip() if output.strip() else f"Command executed successfully (exit code {result.returncode}) with no output."
    except subprocess.TimeoutExpired:
        return "Error: Command execution timed out after 30 seconds."
    except Exception as e:
        return f"Error executing command: {str(e)}"

# ==================== 注册工具 ====================

register_tool(
    name="read_file",
    description="读取本地文件的内容",
    input_schema={
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "要读取的文件的绝对路径或相对路径"
            }
        },
        "required": ["path"]
    },
    handler=_read_file
)

register_tool(
    name="write_file",
    description="将内容写入本地文件。如果文件存在将被覆盖，如果目录不存在将自动创建。",
    input_schema={
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "要写入的文件的绝对路径或相对路径"
            },
            "content": {
                "type": "string",
                "description": "要写入的文本内容"
            }
        },
        "required": ["path", "content"]
    },
    handler=_write_file
)

register_tool(
    name="execute_bash",
    description="执行本地终端/系统命令 (Windows 下使用 PowerShell) 并返回执行结果和标准输出。",
    input_schema={
        "type": "object",
        "properties": {
            "command": {
                "type": "string",
                "description": "要执行的命令行字符串"
            }
        },
        "required": ["command"]
    },
    handler=_execute_bash
)
