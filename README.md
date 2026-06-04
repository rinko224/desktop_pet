## Desktop Pet

一个简单的桌面宠物，通过调用大模型的API，可以实现和用户的对话。

## 架构

- **Java后端**：负责大模型对话、Live2D图片获取与配置管理（Spring Boot）
- **Python前端**：负责Qt UI展示与交互（PySide2 + qfluentwidgets）

前后端通过本地HTTP（`127.0.0.1:8080`）通信。

## 功能

1. 调用大模型与用户进行对话
2. 接入live2d,实现live2d模型桌宠
3. 可以根据用户的对话，调整live2d模型的表情

## 环境要求

- Java 17+
- Maven 3.8+
- Python 3.10+
- 已配置Python依赖（PySide2、qfluentwidgets、requests等）

## 快速开始

### 1. 编译Java后端

```bash
cd java-backend
mvn package -DskipTests
```

编译完成后会在 `java-backend/target/` 生成 `backend-1.0.0.jar`。

### 2. 配置API密钥

复制 `.env.example` 为 `.env` 并填入你的 API Key：

```bash
cp .env.example .env
```

编辑 `.env` 文件，填入对话模型和向量模型的配置（支持 MiniMax / 通义千问 / Kimi / DeepSeek / OpenAI 等）：

```env
LLM_API_KEY=your-api-key
LLM_BASE_URL=https://api.minimaxi.com/v1
LLM_MODEL=MiniMax-M2.7
EMBEDDING_API_KEY=your-api-key
EMBEDDING_BASE_URL=https://api.minimaxi.com/v1
EMBEDDING_MODEL=embo-01
```

> 详见 `.env.example` 中各厂商的配置示例。

### 3. 启动

方式一：手动分别启动
- 先运行 `start_backend.bat` 启动Java后端
- 再运行 `python main.py` 启动Python前端

方式二：只启动Python前端（会自动检测并启动Java后端）
```bash
python main.py
```

## API说明

Java后端默认监听 `127.0.0.1:8080`：

| 接口 | 方法 | 说明 |
|------|------|------|
| `/api/chat/stream` | POST | SSE流式对话 |
| `/api/live2d/{costumeId}` | GET | 获取指定服装图片 |
| `/api/live2d/random` | GET | 随机获取图片 |
| `/api/live2d/random/{characterId}` | GET | 指定角色随机图片 |
| `/api/config/user` | GET/POST | 用户配置读写 |
| `/api/config/costume` | GET | 服装配置读取 |
| `/api/config/persona/{name}` | GET | 人设文件读取 |
