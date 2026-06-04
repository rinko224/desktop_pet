"""
MCP SSE Server (使用 FastMCP)

基于 MCP 官方 Python SDK 的 FastMCP 高级接口，在后台 daemon 线程中
启动 Uvicorn 服务，通过 SSE 协议向 Java 后端暴露工具服务。

架构:
  - FastMCP 挂载到 FastAPI app 的 /mcp 路径
  - Java 端通过 http://127.0.0.1:19999/mcp/sse 建立 SSE 连接
  - 工具调用通过 McpBridge 安全转发到 Qt GUI 主线程执行

用法:
  在 main.py 中 PetWindow 创建后调用 start_mcp_server()
"""

import threading
import queue
import asyncio

MCP_PORT = 19999
MCP_HOST = "127.0.0.1"

_server_thread = None


def _create_app():
    """创建并配置 FastAPI + FastMCP 应用"""
    from fastapi import FastAPI
    from mcp.server.fastmcp import FastMCP

    from core.mcp.bridge import mcp_bridge
    # 触发工具注册（导入 tools 包会执行所有 register_tool 调用）
    import core.mcp.tools  # noqa: F401
    from core.mcp.registry import TOOL_REGISTRY, TOOL_DEFINITIONS

    # 1. 创建 FastMCP 实例
    mcp = FastMCP("desktop-pet-server")

    # 2. 为每个注册的工具创建 FastMCP 工具包装器
    # FastMCP 的 @mcp.tool() 装饰器用于简单场景，但我们需要跨线程桥接，
    # 所以我们使用底层 Server API 注册 list_tools 和 call_tool handler
    from mcp.server import Server
    import mcp.types as types

    # 获取底层 Server 对象
    server: Server = mcp._mcp_server

    # 覆盖 list_tools handler
    @server.list_tools()
    async def handle_list_tools() -> list[types.Tool]:
        tools = []
        for tool_def in TOOL_DEFINITIONS:
            tools.append(types.Tool(
                name=tool_def["name"],
                description=tool_def["description"],
                inputSchema=tool_def["inputSchema"],
            ))
        return tools

    # 覆盖 call_tool handler — 通过 McpBridge 跨线程执行
    @server.call_tool()
    async def handle_call_tool(name: str, arguments: dict) -> list[types.TextContent]:
        result_queue = queue.Queue()

        # 通过 Qt 信号安全发送至 GUI 主线程
        mcp_bridge.sig_execute.emit(name, arguments, result_queue)

        # 异步等待主线程执行结果（使用 asyncio 避免阻塞事件循环）
        loop = asyncio.get_event_loop()
        try:
            success, response = await loop.run_in_executor(
                None, lambda: result_queue.get(timeout=10.0)
            )
            if success:
                return [types.TextContent(type="text", text=str(response))]
            else:
                raise RuntimeError(str(response))
        except queue.Empty:
            raise RuntimeError(f"GUI execution timeout for tool: {name}")

    # 3. 创建 FastAPI app 并挂载 MCP SSE 端点
    app = FastAPI(title="Desktop Pet MCP Server")
    app.mount("/mcp", mcp.sse_app())

    # 添加健康检查端点
    @app.get("/health")
    async def health():
        return {"status": "ok", "tools": len(TOOL_DEFINITIONS)}

    # 添加本地 Embedding 兼容 API
    global _embedding_model
    _embedding_model = None

    @app.on_event("startup")
    async def startup_event():
        from core.util.env_manager import read_env
        env = read_env()
        emb_url = env.get("EMBEDDING_BASE_URL", "")
        if "127.0.0.1:19999" in emb_url or "localhost:19999" in emb_url:
            print("[MCP Server] 检测到使用本地 Embedding，正在后台初始化模型...")
            import asyncio
            asyncio.create_task(_preload_embedding_model())

    async def _preload_embedding_model():
        global _embedding_model
        import os
        import asyncio
        cache_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "models")
        os.makedirs(cache_dir, exist_ok=True)
        os.environ["FASTEMBED_CACHE_PATH"] = cache_dir
        os.environ["HF_ENDPOINT"] = "https://hf-mirror.com" 
        
        # 尝试使用已下载好的本地模型目录，以避免在网络差的情况下请求 HuggingFace 超时或报错
        local_model_dir = os.path.join(cache_dir, "fast-bge-small-zh-v1.5")
        
        try:
            from fastembed import TextEmbedding
            loop = asyncio.get_event_loop()
            if os.path.exists(local_model_dir) and os.path.isdir(local_model_dir):
                print(f"[MCP Server] 检测到已存在本地模型缓存目录，正在进行离线加载...")
                _embedding_model = await loop.run_in_executor(
                    None, 
                    lambda: TextEmbedding("BAAI/bge-small-zh-v1.5", cache_dir=cache_dir, specific_model_path=local_model_dir)
                )
            else:
                print(f"[MCP Server] 开始加载本地 Embedding 模型 (bge-small-zh-v1.5)... 这可能需要下载约100MB数据。")
                _embedding_model = await loop.run_in_executor(
                    None, 
                    lambda: TextEmbedding("BAAI/bge-small-zh-v1.5", cache_dir=cache_dir)
                )
            print(f"[MCP Server] 本地模型初始化完成！准备就绪！")
        except Exception as e:
            print(f"[MCP Server] 本地模型加载失败: {e}")

    @app.post("/v1/embeddings")
    async def embeddings(request: dict):
        global _embedding_model
        # 提取输入文本（兼容 input 或 texts 字段）
        inputs = request.get("input") or request.get("texts")
        if isinstance(inputs, str):
            inputs = [inputs]
        elif not inputs:
            return {"error": "Missing 'input' parameter"}

        print(f"[MCP Server] 收到本地 Embedding 请求，文本数: {len(inputs)}")
        try:
            # 检查模型是否加载完毕
            if _embedding_model is None:
                msg = "本地向量模型仍在后台下载或加载中，请稍等片刻再试。"
                print(f"[MCP Server] 拒绝请求: {msg}")
                # 注意：Java的RestClient默认会把非200的当成异常。但为了格式兼容，我们也可以抛出异常。
                return {"error": {"message": msg, "type": "model_loading", "code": 503}}

            # 生成向量
            embeddings_gen = _embedding_model.embed(inputs)
            embeddings_list = list(embeddings_gen)
            
            data = []
            for i, emb in enumerate(embeddings_list):
                data.append({
                    "object": "embedding",
                    "embedding": emb.tolist(),
                    "index": i
                })

            # 组装为 OpenAI 兼容格式
            return {
                "object": "list",
                "data": data,
                "model": "bge-small-zh-v1.5",
                "usage": {
                    "prompt_tokens": 0,
                    "total_tokens": 0
                }
            }
        except Exception as e:
            import traceback
            traceback.print_exc()
            return {"error": str(e)}

    return app


def _run_server():
    """在后台线程中运行 Uvicorn"""
    import uvicorn

    app = _create_app()
    print(f"[MCP Server] 正在启动 SSE 服务: http://{MCP_HOST}:{MCP_PORT}")
    print(f"[MCP Server] MCP SSE 端点: http://{MCP_HOST}:{MCP_PORT}/mcp/sse")

    uvicorn.run(
        app,
        host=MCP_HOST,
        port=MCP_PORT,
        log_level="warning",
        # 禁用 uvicorn 信号处理，避免与 Qt 主线程冲突
        # 仅在子线程中运行时需要
    )


def start_mcp_server():
    """
    在后台 daemon 线程中启动 MCP SSE Server。
    该函数立即返回，不阻塞 Qt 事件循环。
    """
    global _server_thread

    if _server_thread is not None and _server_thread.is_alive():
        print("[MCP Server] 服务已在运行中")
        return

    _server_thread = threading.Thread(
        target=_run_server,
        name="MCP-SSE-Server",
        daemon=True,  # 随主进程退出
    )
    _server_thread.start()
    print("[MCP Server] 后台线程已启动")
