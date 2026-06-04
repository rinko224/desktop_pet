# MCP (Model Context Protocol) 官方标准架构设计方案

## 1. 架构概览

本项目严格遵循 Anthropic 官方提出的 **Model Context Protocol (MCP)** 标准规范。

在此架构中，**桌宠应用本身（Python 前端 UI + Java 后端）共同作为 MCP Client (客户端)**。而**所有的工具能力（不管是本地文件读取、记忆检索，还是 Live2D 动作控制）均作为独立的 MCP Server (服务端)**，它们在地位上是平等的。Java 后端作为 Client Manager 统一连接和调度这些 Server。

```
                       ┌──────────────────────────────┐
                       │        LLM (MiniMax)         │
                       └──────────────────────────────┘
                                       ▲
                                       │ 1. 对话与工具决策
                                       ▼
    ┌─────────────────────────────────────────────────────────────────┐
    │                    Desktop Pet Client Core                      │
    │                                                                 │
    │  ┌──────────────────────────┐     ┌──────────────────────────┐  │
    │  │  Python Front UI (Chat)  │     │   Java Backend (Client)  │  │
    │  │  - 聊天气泡, 用户输入     │ <-> │   - Client Manager       │  │
    │  └──────────────────────────┘     └──────────────────────────┘  │
    └─────────────────────────────────────────────────┬───────────────┘
                                                      │
                            2. 发送标准 JSON-RPC 消息  │ (通过 SSE / Stdio 传输)
                                                      ▼
        ┌─────────────────────────────────────────────────────────────┐
        │                 MCP Tools Servers (地位平等)                 │
        ├──────────────────────────────┬──────────────────────────────┤
        │  Live2D Action Server        │  Filesystem Server           │
        │  (Python, 提供动作/表情控制)  │  (Java/Node, 提供文件读写)   │
        ├──────────────────────────────┼──────────────────────────────┤
        │  Memory/RAG Server           │  Web Search Server           │
        │  (Java/SQLite, 提供记忆检索) │  (Node/Python, 提供网页搜索) │
        └──────────────────────────────┴──────────────────────────────┘
```

### 1.1 架构角色划分

* **MCP Client (客户端)**：由 **Java 后端**（包含 `McpClientManager`）和 **Python 聊天窗口** 共同构成。Java 后端充当大脑的核心控制器，解析 LLM 的工具调用决策并路由分发。
* **MCP Server (服务端)**：
  1. **Live2D 动作与 UI 控制服务端 (Python)**：运行在 Python 主进程的后台线程，通过 SSE 协议为 Java 提供 Live2D 动画和 UI 表情贴纸服务。它通过通用 Qt 信号 `sig_execute` 将工具执行路由到 GUI 主线程中。
  2. **文件系统服务端 (Java/Node)**：以 Stdio 或内联进程启动，为 Java 提供受沙箱保护的文件读写工具。
  3. **记忆 RAG 服务端 (Java/SQLite)**：暴露向量检索和记忆抽取工具。
  4. **其他第三方服务端 (Web 搜索、系统操作等)**：直接通过标准 Stdio/SSE 协议热插拔挂载到 Java 客户端。

---

## 2. 协议层通信规范 (JSON-RPC 2.0 over SSE)

Python 前端与 Java 后端通过本地网络进行 SSE 双向通信，端口号固定为 `19999`。

### 2.1 建立连接
Java 客户端请求 Python 端的 SSE 入口：
* **GET `/sse`**：建立长连接，用于接收 Python 服务端下发的 Event 信息。获取响应头中包含的 `Link` 头（如 `Link: </messages>; rel="message-uri"`），该 URL 用于客户端向服务端发送请求。

### 2.2 工具发现 (`tools/list`)
Java 客户端向 `/messages` 发送 JSON-RPC 请求，查询可用工具：
```json
{
  "jsonrpc": "2.0",
  "method": "tools/list",
  "id": 1
}
```
Python 服务端通过 SSE 通道返回符合 **JSON Schema** 规范的工具列表。

### 2.3 工具调用 (`tools/call`)
当大模型决策调用工具时，Java 客户端向 `/messages` 发送调用请求：
```json
{
  "jsonrpc": "2.0",
  "method": "tools/call",
  "params": {
    "name": "play_motion",
    "arguments": {
      "group": "tap_body",
      "index": 0
    }
  },
  "id": 2
}
```
Python 服务端在主线程安全执行后，返回执行结果：
```json
{
  "jsonrpc": "2.0",
  "result": {
    "content": [
      {
        "type": "text",
        "text": "Successfully played motion: tap_body[0]"
      }
    ]
  },
  "id": 2
}
```

---

## 3. 核心组件设计 (Python 端)

Python 端利用官方的 `mcp` Python 库，并在后台线程拉起 FastAPI/Uvicorn 服务来承载 SSE。

### 3.1 目录结构
```
core/mcp/
├── __init__.py
├── context.py              # 全局应用上下文 (存储 PetWindow、ChatDialog 引用)
├── bridge.py               # 跨线程桥接器 (单信号通用分发，线程安全 Queue 同步)
├── server.py               # 官方 MCP Server 初始化与 SSE Transport 路由
├── registry.py             # 工具路由注册表 (TOOL_REGISTRY)
└── tools/                  # 模块化工具函数实现目录
    ├── __init__.py
    ├── live2d_tools.py     # Live2D 渲染器交互工具
    └── ui_tools.py         # GUI 聊天界面交互工具 (发送表情贴纸、截图等)
```

### 3.2 官方 SDK 服务端初始化 (`core/mcp/server.py`)
```python
import uvicorn
from fastapi import FastAPI
from mcp.server import Server
from mcp.server.sse import SseServerTransport
import mcp.types as types

from core.mcp.bridge import mcp_bridge
from core.mcp.registry import TOOL_REGISTRY

# 1. 初始化标准 MCP 服务端
mcp_server = Server("desktop-pet-server")
app = FastAPI()
sse_transport = SseServerTransport("/messages")

# 2. 声明工具列表 (对齐官方规范)
@mcp_server.list_tools()
async def handle_list_tools() -> list[types.Tool]:
    return [
        types.Tool(
            name="set_expression",
            description="更改桌宠当前的 Live2D 情绪表情",
            inputSchema={
                "type": "object",
                "properties": {
                    "expression": {
                        "type": "string",
                        "enum": ["joy", "sad", "anger", "fear", "surprise", "neutral"],
                        "description": "目标情绪表情名称"
                    }
                },
                "required": ["expression"]
            }
        ),
        types.Tool(
            name="play_motion",
            description="让桌宠角色执行指定的 Live2D 肢体动作",
            inputSchema={
                "type": "object",
                "properties": {
                    "group": {
                        "type": "string",
                        "description": "动作组名称，如 'tap_body'"
                    },
                    "index": {
                        "type": "integer",
                        "description": "动作在组内的索引，默认为 0"
                    }
                },
                "required": ["group"]
            }
        )
    ]

# 3. 统一工具执行入口 (跨线程路由)
@mcp_server.call_tool()
async def handle_call_tool(name: str, arguments: dict) -> list[types.TextContent]:
    import queue
    result_queue = queue.Queue()
    
    # 通过 Qt 桥接信号安全发送至 GUI 主线程
    mcp_bridge.sig_execute.emit(name, arguments, result_queue)
    
    try:
        # 同步等待主线程执行反馈 (超时时间 3.0s)
        success, response = result_queue.get(timeout=3.0)
        if success:
            return [types.TextContent(type="text", text=str(response))]
        else:
            raise RuntimeError(str(response))
    except queue.Empty:
        raise RuntimeError("GUI execution timeout")

# 4. SSE 路由绑定
@app.get("/sse")
async def handle_sse():
    async with sse_transport.connect_sse() as (read_stream, write_stream):
        await mcp_server.run(
            read_stream,
            write_stream,
            mcp_server.create_initialization_options()
        )

@app.post("/messages")
async def handle_messages():
    await sse_transport.handle_post_message()
```

---

## 4. 核心组件设计 (Java 端)

Java 端作为 MCP Client，可以利用 Spring AI MCP Client 或通过 HttpClient 封装标准的 JSON-RPC SSE 通信。

### 4.1 核心流程类 `McpClientManager.java`
负责连接本地的 Python MCP 端口，以及根据需要连接外部 Standard MCP 服务。

```java
@Component
public class McpClientManager implements DisposableBean {
    private final List<McpClient> activeClients = new ArrayList<>();

    public void init() {
        // 1. 连接本地的 Python 客户端 (GUI 控制端)
        McpClient pythonClient = new SseMcpClient("http://127.0.0.1:19999/sse");
        pythonClient.connect();
        activeClients.add(pythonClient);

        // 2. (可选) 加载标准外部 stdio 进程服务
        // McpClient sqliteClient = new StdioMcpClient("npx", "-y", "@modelcontextprotocol/server-sqlite", "--db", "pet.db");
        // sqliteClient.connect();
        // activeClients.add(sqliteClient);
    }

    public List<ToolDefinition> getAllRegisteredTools() {
        return activeClients.stream()
                .flatMap(client -> client.listTools().stream())
                .collect(Collectors.toList());
    }

    public ToolResult executeTool(String toolName, Map<String, Object> arguments) {
        // 自动路由到拥有该 toolName 的 Client 进行调用
        for (McpClient client : activeClients) {
            if (client.hasTool(toolName)) {
                return client.callTool(toolName, arguments);
            }
        }
        throw new IllegalArgumentException("Unknown tool: " + toolName);
    }
}
```

---

## 5. 实施路线图

1. **第一阶段：Python 端 SDK 搭建**
   - 在 Python 端安装依赖：`uv pip install mcp fastapi uvicorn`。
   - 实现 `core/mcp/context.py`、`core/mcp/bridge.py` 以及通用分发机制。
   - 编写 `core/mcp/server.py`，暴露标准 SSE 接口，并在后台线程拉起 Uvicorn 服务。

2. **第二阶段：Java 端标准 MCP 客户端集成**
   - 引入 `spring-ai-mcp` 依赖库。
   - 编写 `McpClientManager` 连接 Python 端 SSE 接口，实现工具的动态获取与执行路由。

3. **第三阶段：Agent 循环的 Tool Calling 整合**
   - 重构 [ChatService.java](file:///d:/desktop_pet/java-backend/src/main/java/com/desktoppet/backend/service/ChatService.java)，在调用 LLM时自动拉取 `McpClientManager.getAllRegisteredTools()` 并附带为 tools 参数。
   - 实现符合规范的 `tool_calls` 执行循环，并最终整合进 SSE 聊天推流。
