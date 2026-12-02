# Desktop Pet 项目文档

## 项目概述

Desktop Pet 是一个桌面宠物程序，通过调用大模型 API 实现与用户的对话，并支持 Live2D 模型桌宠展示。

技术架构采用 **Java 后端 + Python 前端** 分离设计，通过本地 HTTP（`127.0.0.1:8080`）通信。

---

## 已完成的功能

### 1. 整体架构

| 层级 | 技术 | 职责 |
|------|------|------|
| Python 前端 | PySide2 + qfluentwidgets | Qt UI 展示、窗口管理、交互，以及作为 **MCP Server** 提供本地系统/UI控制工具 |
| Java 后端 | Spring Boot | 大模型对话、RAG 记忆、Live2D 资源配置，以及作为 **MCP Client** (Agent 大脑) 调度工具调用 |
| 通信 | HTTP REST / SSE (JSON-RPC) | 前后端基础数据交互 / MCP 工具调用通信 |

### 2. 前端 (Python)

- **PetWindow（主窗口）**：无边框窗口、置顶、拖拽移动、双击唤醒聊天、右键菜单与系统托盘图标（支持隐藏到托盘、显示/隐藏、聊天、设置、退出）
  - 支持两种渲染模式切换：**LiveSD 模式**（静态图片）和 **Live2D 模式**（WebEngine 渲染）
  - 缩放比例自动持久化与启动恢复，聊天窗口单实例复用
- **ChatDialog（聊天窗口）**：微信风格气泡聊天 UI
  - 工具栏：表情/角色贴纸选择器、框选截图、文件上传（含拖拽）、图片选择（气泡内自动渲染缩略图预览）
  - 顶栏支持对话记录导出（Markdown/TXT）与清空，关闭窗口时安全取消进行中的请求
  - 打字机式流式回复、滚动区域自动定位
  - 情绪表情图片展示（anger/joy/sad/fear/surprise）
- **SetWindow（设置窗口）**：角色选择、衣服选择、尺寸调节、渲染模式切换、人设文件导入与切换、长期记忆管理入口（启动自动回显已保存的角色/服装/缩放配置）
- **MemoryManagerWindow（长期记忆管理）**：查看、关键词筛选、单条删除与清空 SQLite 中存储的 RAG 长期记忆
- **LiveSDManager**：从后端获取 Live2D 服装图片，支持按服装 ID 或随机获取
- **Live2DManager**：加载本地 Live2D 模型目录，通过本地 HTTP 服务器为 WebEngine 提供模型文件

### 3. 后端 (Java Spring Boot)

- **ChatController**：对话接口 `/api/chat` 与 SSE 流式对话接口 `/api/chat/stream`（均已接入 RAG 记忆检索与异步记忆提取）
- **MemoryController**：长期记忆管理接口 `GET /api/memories`、`DELETE /api/memories/{id}`、`DELETE /api/memories`
- **ConfigController**：用户配置、服装配置、人设文件读写
- **Live2DController**：指定/随机服装图片获取

#### RAG 记忆系统

- **MemoryService**：记忆检索（Embedding 相似度匹配）+ 异步记忆提取（支持跨行 `<think>` 清理）
- **EmbeddingService**：调用外部或本地 BGE Embedding API 生成向量
- **MemoryRepository**：SQLite 线程安全存储记忆向量与聊天历史，支持去重与查询/删除

### 4. Live2D 支持

- 前端通过 `QWebEngineView` 加载 `resource/live2d_renderer/index.html` 渲染 Live2D 模型
- 后端管理服装配置（角色、衣服 ID 映射）
- 表情跟随对话情绪变化

### 5. MCP (Model Context Protocol) 架构与 Function Calling

- **解耦的工具调用架构**：基于 Anthropic MCP 标准，Java 后端作为 Client Manager，Python 前端作为 Server，通过 SSE + JSON-RPC 通信。
- **Agent 思考循环**：`ChatService` 内置最多 5 次迭代的 Agent Loop，大模型可自主决策并连续调用工具。
- **已内置的工具集 (Tools)**：
  - **Live2D 本体控制**：`set_expression` (更改表情), `play_motion` (执行动作), `get_model_info` (获取模型状态)
  - **UI 交互**：`send_sticker` (聊天气泡发送情绪贴纸)
  - **系统级操作 (Agent 核心能力)**：`read_file` (读取文件), `write_file` (写入文件), `execute_bash` (执行终端 PowerShell 命令)

### 6. 角色人设

- 内置美竹兰（Afterglow 主唱）人设 `resource/persona/ran.json`
- 支持系统提示词、情感输出格式约束

---

## 未来可扩展方向

### 功能扩展

1. **多角色支持**
   - 增加角色选择器，支持切换不同角色（当前固定 `ran`）
   - 每个角色独立的人设文件和情绪映射

2. **记忆持久化增强**
   - 当前 SQLite 仅存储向量，可增加记忆分类（偏好/事实/习惯）
   - 提供记忆管理界面，让用户查看/删除/编辑记忆
   - 支持记忆导出/导入

3. **聊天功能完善**
   - 表情选择器：替代当前占位按钮
   - 截图发送、图片发送、文件上传
   - 对话内容持久化（历史记录回放）
   - 多会话管理（不同 session_id）

4. **Live2D 交互增强**
   - 拖拽交互：拖动宠物触发动作/表情
   - 定时动作：idle 动画、眨眼、随机动作
   - 语音识别输入（语音对话）

### 技术扩展

1. **流式输出优化**
   - 当前 SSE 逐字符发送，可考虑 sentence-level 流式以优化显示

2. **多后端支持**
   - 将 MiniMax API 抽象为可插拔的 LLM Provider
   - 支持 OpenAI Claude 等其他大模型

3. **系统集成**
   - 系统托盘模式（隐藏到托盘）
   - 开机自启
   - 桌面通知
   - 全局快捷键唤醒聊天

4. **性能优化**
   - 模型资源懒加载
   - 图片缓存策略优化
   - 后端冷启动优化（预热）

### 用户体验

1. **可配置项**
   - 透明度/不透明度调节
   - 开机启动开关
   - 宠物名称自定义

2. **主题与外观**
   - 更多 Live2D 皮肤/服装
   - 气泡样式主题切换

3. **辅助功能**
   - 勿扰模式
   - 对话导出为文本/图片