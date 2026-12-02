package com.desktoppet.backend.service;

import com.desktoppet.backend.mcp.McpClientManager;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.annotation.PostConstruct;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.util.*;
import java.util.regex.Pattern;

@Service
public class ChatService {

    @Value("${llm.api-key}")
    private String apiKey;

    @Value("${llm.base-url}")
    private String baseUrl;

    @Value("${llm.model}")
    private String model;

    @Value("${memory.max-sliding-window}")
    private int maxSlidingWindow;

    private final ObjectMapper objectMapper = new ObjectMapper();
    private HttpClient httpClient;

    /**
     * MCP Client Manager — 提供 MCP 工具定义和工具执行能力
     * 使用 required=false，在 MCP Server 未连接时仍可正常运行
     */
    @Autowired(required = false)
    private McpClientManager mcpClientManager;

    private static final String OUTPUT_PROMPT = """
            在与用户的对话中，你在生成回答后，可以自行判断下你的回答的情感类型，包括：
            anger、joy、sad、fear、surprise、neutral，并最后以JSON格式输出，格式如下：
            {
                "emotion": "判断的情感类型(anger、joy、sad、fear、surprise、neutral)",
                "response": "你的回答内容"
            }
            注意：回答中严禁输出 <think>...</think> 标签及其内部内容，只输出最终结果。
            """;

    /**
     * 当 MCP 工具可用时，追加到 system prompt 的工具使用说明。
     * 让 LLM 知道它可以主动调用工具来控制桌宠。
     */
    private static final String TOOL_USAGE_PROMPT = """
            
            你可以使用以下工具来与桌宠交互：
            - set_expression: 改变桌宠的 Live2D 表情
            - play_motion: 让桌宠执行动作（如点头、摇头等）
            - send_sticker: 在聊天窗口发送表情贴纸
            - get_model_info: 获取桌宠模型状态
            
            在适当的时候主动调用这些工具，让对话更加生动。例如：
            - 当你表达开心时，可以调用 set_expression 切换开心表情
            - 当用户说了有趣的事，可以调用 play_motion 做出反应
            - 在表达情绪时，可以调用 send_sticker 发送对应的表情贴纸
            """;

    private static final Pattern THINK_PATTERN = Pattern.compile("<think>.*?</think>", Pattern.DOTALL);

    /** Agent 循环最大迭代次数，防止无限循环 */
    private static final int MAX_AGENT_ITERATIONS = 5;

    @PostConstruct
    public void init() {
        httpClient = HttpClient.newHttpClient();
    }

    private Map<String, String> processResponse(StringBuilder fullResponse) {
        String raw = THINK_PATTERN.matcher(fullResponse.toString()).replaceAll("").trim();

        String responseText;
        String emotion = "neutral";

        JsonNode parsed = tryParseJson(raw);
        if (parsed != null) {
            responseText = parsed.has("response") ? parsed.get("response").asText() : raw;
            emotion = parsed.has("emotion") ? parsed.get("emotion").asText() : "neutral";
        } else {
            responseText = raw;
        }

        responseText = responseText.trim();
        return Map.of("response", responseText, "emotion", emotion);
    }

    /**
     * 带 RAG 记忆 + MCP 工具的 Agent 对话方法
     * @param messageHistory 前端传来的完整消息列表
     * @param personaName 角色名
     * @param relevantMemories 检索到的相关记忆（由 MemoryService 提供）
     */
    public Map<String, String> chatWithMemory(List<Map<String, String>> messageHistory,
                                               String personaName,
                                               List<String> relevantMemories) throws Exception {
        String persona = loadPersona(personaName);

        // 构建系统提示词：输出格式 + 角色设定 + 相关记忆 + 工具说明
        StringBuilder systemPrompt = new StringBuilder(OUTPUT_PROMPT);
        systemPrompt.append(persona);

        if (relevantMemories != null && !relevantMemories.isEmpty()) {
            List<String> userMemories = new ArrayList<>();
            List<String> assistantMemories = new ArrayList<>();
            for (String memory : relevantMemories) {
                if (memory.startsWith("助手") || memory.startsWith("桌宠")) {
                    assistantMemories.add(memory);
                } else {
                    userMemories.add(memory);
                }
            }

            if (!userMemories.isEmpty()) {
                systemPrompt.append("\n\n【关于用户的已知信息（来自以往对话的记忆）】\n");
                for (String memory : userMemories) {
                    systemPrompt.append("- ").append(memory).append("\n");
                }
            }
            if (!assistantMemories.isEmpty()) {
                systemPrompt.append("\n\n【关于你（助手/桌宠）的已知设定/记忆】\n");
                for (String memory : assistantMemories) {
                    systemPrompt.append("- ").append(memory).append("\n");
                }
            }
            systemPrompt.append("请在合适的时候自然地引用这些信息，让对话更连贯真实，且显得你拥有长期记忆，但不要生硬地复述。\n");
        }

        // 如果 MCP 工具可用，追加工具使用说明
        boolean toolsAvailable = mcpClientManager != null && mcpClientManager.hasTools();
        if (toolsAvailable) {
            systemPrompt.append(TOOL_USAGE_PROMPT);
        }

        // 滑动窗口截断
        List<Map<String, String>> truncatedHistory = truncateHistory(messageHistory);

        List<Map<String, Object>> messages = new ArrayList<>();
        messages.add(Map.of("role", "system", "content", systemPrompt.toString()));
        for (Map<String, String> msg : truncatedHistory) {
            messages.add(new LinkedHashMap<>(msg));
        }

        // 使用 Agent 循环（带 tool_calls 处理）
        if (toolsAvailable) {
            return callLLMWithAgentLoop(messages);
        } else {
            return callLLMSimple(messages);
        }
    }

    /**
     * 原始的对话方法（保持向后兼容，同时也被 MemoryService 的记忆提取使用）
     */
    public Map<String, String> chat(List<Map<String, String>> messageHistory, String personaName) throws Exception {
        String persona = loadPersona(personaName);
        String systemPrompt = OUTPUT_PROMPT + persona;

        List<Map<String, Object>> messages = new ArrayList<>();
        messages.add(Map.of("role", "system", "content", systemPrompt));
        for (Map<String, String> msg : messageHistory) {
            messages.add(new LinkedHashMap<>(msg));
        }

        return callLLMSimple(messages);
    }

    /**
     * 直接发送已构建好的 messages（供 MemoryService 记忆提取使用）
     * 不添加 OUTPUT_PROMPT，不解析 emotion
     */
    public Map<String, String> chatRaw(List<Map<String, String>> messages) throws Exception {
        List<Map<String, Object>> msgList = new ArrayList<>();
        for (Map<String, String> msg : messages) {
            msgList.add(new LinkedHashMap<>(msg));
        }

        Map<String, Object> body = Map.of(
                "model", model,
                "messages", msgList,
                "max_tokens", 2048,
                "stream", true
        );

        String jsonBody = objectMapper.writeValueAsString(body);

        HttpRequest request = HttpRequest.newBuilder()
                .uri(URI.create(baseUrl + "/chat/completions"))
                .header("Authorization", "Bearer " + apiKey)
                .header("Content-Type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofString(jsonBody, StandardCharsets.UTF_8))
                .build();

        HttpResponse<java.io.InputStream> response = httpClient.send(request, HttpResponse.BodyHandlers.ofInputStream());

        if (response.statusCode() != 200) {
            String errBody = new String(response.body().readAllBytes(), StandardCharsets.UTF_8);
            throw new RuntimeException("LLM API 请求失败 (HTTP " + response.statusCode() + "): " + errBody);
        }

        try (BufferedReader reader = new BufferedReader(
                new InputStreamReader(response.body(), StandardCharsets.UTF_8))) {
            StringBuilder fullResponse = new StringBuilder();
            String line;
            while ((line = reader.readLine()) != null) {
                if (line.startsWith("data: ")) {
                    String data = line.substring(6);
                    if ("[DONE]".equals(data.trim())) {
                        break;
                    }
                    JsonNode node = objectMapper.readTree(data);
                    appendDeltaContent(node, fullResponse);
                }
            }
            String raw = THINK_PATTERN.matcher(fullResponse.toString()).replaceAll("").trim();
            return Map.of("response", raw);
        }
    }

    // ==================== Agent Loop 核心逻辑 ====================

    /**
     * 带工具调用的 Agent 循环
     *
     * 流程：
     * 1. 发送消息 + tools 定义给 LLM
     * 2. 如果 LLM 响应包含 tool_calls，执行工具并将结果追加为 tool 消息
     * 3. 重新发送给 LLM，直到获得最终文本回复（或达到最大迭代次数）
     *
     * @param messages 完整的消息列表（包含 system prompt）
     * @return 包含 response 和 emotion 的结果
     */
    private Map<String, String> callLLMWithAgentLoop(List<Map<String, Object>> messages) throws Exception {
        List<Map<String, Object>> tools = mcpClientManager.getToolsAsLlmFormat();

        for (int iteration = 0; iteration < MAX_AGENT_ITERATIONS; iteration++) {
            System.out.println("[Agent Loop] 迭代 " + (iteration + 1) + "/" + MAX_AGENT_ITERATIONS);

            // 调用 LLM（带 tools 定义，不使用 stream 以获取完整的 tool_calls）
            JsonNode llmResponse = callLLMForToolCalling(messages, tools);

            if (llmResponse == null) {
                System.err.println("[Agent Loop] LLM 返回空响应");
                return Map.of("response", "抱歉，我遇到了一些问题。", "emotion", "neutral");
            }

            JsonNode choices = llmResponse.get("choices");
            if (choices == null || !choices.isArray() || choices.isEmpty()) {
                return Map.of("response", "抱歉，我遇到了一些问题。", "emotion", "neutral");
            }

            JsonNode firstChoice = choices.get(0);
            JsonNode message = firstChoice.get("message");
            String finishReason = firstChoice.has("finish_reason")
                    ? firstChoice.get("finish_reason").asText()
                    : "";

            // 检查是否有 tool_calls
            if (message.has("tool_calls") && message.get("tool_calls").isArray()
                    && message.get("tool_calls").size() > 0) {

                System.out.println("[Agent Loop] LLM 请求工具调用，数量: " + message.get("tool_calls").size());

                // 将 assistant 的 tool_calls 消息追加到历史
                Map<String, Object> assistantMsg = new LinkedHashMap<>();
                assistantMsg.put("role", "assistant");
                // content 可能为 null
                if (message.has("content") && !message.get("content").isNull()) {
                    assistantMsg.put("content", message.get("content").asText());
                } else {
                    assistantMsg.put("content", "");
                }
                // 保留原始 tool_calls 结构
                List<Map<String, Object>> toolCallsList = new ArrayList<>();
                for (JsonNode tc : message.get("tool_calls")) {
                    Map<String, Object> toolCall = new LinkedHashMap<>();
                    toolCall.put("id", tc.get("id").asText());
                    toolCall.put("type", "function");
                    Map<String, Object> function = new LinkedHashMap<>();
                    function.put("name", tc.get("function").get("name").asText());
                    function.put("arguments", tc.get("function").get("arguments").asText());
                    toolCall.put("function", function);
                    toolCallsList.add(toolCall);
                }
                assistantMsg.put("tool_calls", toolCallsList);
                messages.add(assistantMsg);

                // 执行每个工具调用并追加结果
                for (JsonNode tc : message.get("tool_calls")) {
                    String toolCallId = tc.get("id").asText();
                    String toolName = tc.get("function").get("name").asText();
                    String toolArgs = tc.get("function").get("arguments").asText();

                    System.out.println("[Agent Loop] 执行工具: " + toolName + ", 参数: " + toolArgs);

                    String toolResult;
                    try {
                        toolResult = mcpClientManager.executeTool(toolName, toolArgs);
                    } catch (Exception e) {
                        toolResult = "Error: " + e.getMessage();
                        System.err.println("[Agent Loop] 工具执行失败: " + e.getMessage());
                    }

                    // 追加 tool 结果消息
                    Map<String, Object> toolResultMsg = new LinkedHashMap<>();
                    toolResultMsg.put("role", "tool");
                    toolResultMsg.put("tool_call_id", toolCallId);
                    toolResultMsg.put("content", toolResult);
                    messages.add(toolResultMsg);

                    System.out.println("[Agent Loop] 工具结果: " + toolResult);
                }

                // 继续循环，让 LLM 看到工具执行结果
                continue;
            }

            // 没有 tool_calls，提取最终文本回复
            String content = message.has("content") && !message.get("content").isNull()
                    ? message.get("content").asText()
                    : "";

            System.out.println("[Agent Loop] 获得最终回复，长度: " + content.length());
            StringBuilder responseBuilder = new StringBuilder(content);
            return processResponse(responseBuilder);
        }

        // 达到最大迭代次数，使用最后的消息内容
        System.out.println("[Agent Loop] 达到最大迭代次数 " + MAX_AGENT_ITERATIONS);
        return Map.of("response", "抱歉，处理超时了。", "emotion", "neutral");
    }

    /**
     * 调用 LLM API（非流式，用于 Agent 循环中获取完整的 tool_calls 响应）
     *
     * @param messages 消息列表
     * @param tools    工具定义列表（OpenAI 格式）
     * @return LLM 完整响应 JSON
     */
    private JsonNode callLLMForToolCalling(List<Map<String, Object>> messages,
                                            List<Map<String, Object>> tools) throws Exception {
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("model", model);
        body.put("messages", messages);
        body.put("max_tokens", 4096);
        body.put("stream", false);  // Agent 循环中不使用 stream

        if (tools != null && !tools.isEmpty()) {
            body.put("tools", tools);
            body.put("tool_choice", "auto");
        }

        String jsonBody = objectMapper.writeValueAsString(body);

        HttpRequest request = HttpRequest.newBuilder()
                .uri(URI.create(baseUrl + "/chat/completions"))
                .header("Authorization", "Bearer " + apiKey)
                .header("Content-Type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofString(jsonBody, StandardCharsets.UTF_8))
                .build();

        HttpResponse<String> response = httpClient.send(request, HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8));

        if (response.statusCode() != 200) {
            System.err.println("[Agent Loop] LLM API 错误: " + response.statusCode() + " - " + response.body());
            return null;
        }

        return objectMapper.readTree(response.body());
    }

    // ==================== 简单调用（无 Agent 循环，向后兼容） ====================

    /**
     * 内部方法：调用 LLM 并处理 stream 响应（不带工具调用）
     */
    private Map<String, String> callLLMSimple(List<Map<String, Object>> messages) throws Exception {
        Map<String, Object> body = Map.of(
                "model", model,
                "messages", messages,
                "max_tokens", 4096,
                "stream", true
        );

        String jsonBody = objectMapper.writeValueAsString(body);

        HttpRequest request = HttpRequest.newBuilder()
                .uri(URI.create(baseUrl + "/chat/completions"))
                .header("Authorization", "Bearer " + apiKey)
                .header("Content-Type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofString(jsonBody, StandardCharsets.UTF_8))
                .build();

        HttpResponse<java.io.InputStream> response = httpClient.send(request, HttpResponse.BodyHandlers.ofInputStream());

        if (response.statusCode() != 200) {
            String errBody = new String(response.body().readAllBytes(), StandardCharsets.UTF_8);
            throw new RuntimeException("LLM API 请求失败 (HTTP " + response.statusCode() + "): " + errBody);
        }

        try (BufferedReader reader = new BufferedReader(
                new InputStreamReader(response.body(), StandardCharsets.UTF_8))) {
            StringBuilder fullResponse = new StringBuilder();
            String line;
            while ((line = reader.readLine()) != null) {
                if (line.startsWith("data: ")) {
                    String data = line.substring(6);
                    if ("[DONE]".equals(data.trim())) {
                        break;
                    }
                    JsonNode node = objectMapper.readTree(data);
                    appendDeltaContent(node, fullResponse);
                }
            }
            return processResponse(fullResponse);
        }
    }

    /**
     * 滑动窗口截断：只保留最近 N 条消息
     */
    private List<Map<String, String>> truncateHistory(List<Map<String, String>> history) {
        if (history.size() <= maxSlidingWindow) {
            return history;
        }
        return history.subList(history.size() - maxSlidingWindow, history.size());
    }

    public void streamChat(List<Map<String, String>> messageHistory, String personaName, SseEmitter emitter) {
        streamChatWithMemory(messageHistory, personaName, List.of(), emitter, null);
    }

    public void streamChatWithMemory(List<Map<String, String>> messageHistory,
                                     String personaName,
                                     List<String> relevantMemories,
                                     SseEmitter emitter,
                                     java.util.function.Consumer<String> onComplete) {
        try {
            Map<String, String> result = chatWithMemory(messageHistory, personaName, relevantMemories);
            String responseText = result.get("response");
            String emotion = result.get("emotion");

            // Stream character by character - send as raw SSE format string
            for (char c : responseText.toCharArray()) {
                String sseData = "data: {\"type\":\"text\",\"content\":\"" + escapeJson(String.valueOf(c)) + "\"}\n\n";
                emitter.send(sseData);
            }

            String emotionSse = "data: {\"type\":\"emotion\",\"content\":\"" + escapeJson(emotion) + "\"}\n\n";
            emitter.send(emotionSse);
            emitter.complete();

            if (onComplete != null) {
                onComplete.accept(responseText);
            }
        } catch (Exception e) {
            emitter.completeWithError(e);
        }
    }

    private JsonNode tryParseJson(String text) {
        int start = text.indexOf('{');
        int end = text.lastIndexOf('}');
        if (start != -1 && end != -1 && end > start) {
            try {
                return objectMapper.readTree(text.substring(start, end + 1));
            } catch (Exception ignored) {
            }
        }
        try {
            return objectMapper.readTree(text);
        } catch (Exception ignored) {
        }
        return null;
    }

    private String loadPersona(String name) {
        if (name == null || name.isBlank()) {
            name = "ran";
        }
        try {
            java.nio.file.Path path = java.nio.file.Path.of("resource/persona", name + ".json");
            if (!java.nio.file.Files.exists(path)) {
                return "";
            }
            String content = java.nio.file.Files.readString(path, StandardCharsets.UTF_8);
            JsonNode node = objectMapper.readTree(content);
            if (node.has("system_prompt")) {
                return node.get("system_prompt").asText();
            }
            return "";
        } catch (Exception e) {
            return "";
        }
    }

    private void appendDeltaContent(JsonNode node, StringBuilder fullResponse) {
        JsonNode choices = node.get("choices");
        if (choices == null || !choices.isArray() || choices.isEmpty()) {
            return;
        }
        JsonNode delta = choices.get(0).get("delta");
        if (delta != null && delta.hasNonNull("content")) {
            fullResponse.append(delta.get("content").asText());
        }
    }

    private String escapeJson(String s) {
        if (s == null) return "";
        return s.replace("\\", "\\\\")
                .replace("\"", "\\\"")
                .replace("\n", "\\n")
                .replace("\r", "\\r")
                .replace("\t", "\\t");
    }
}
