package com.desktoppet.backend.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.annotation.PostConstruct;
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
import java.util.List;
import java.util.Map;
import java.util.regex.Pattern;

@Service
public class ChatService {

    @Value("${minimax.api-key}")
    private String apiKey;

    @Value("${minimax.base-url}")
    private String baseUrl;

    @Value("${minimax.model}")
    private String model;

    @Value("${memory.max-sliding-window}")
    private int maxSlidingWindow;

    private final ObjectMapper objectMapper = new ObjectMapper();
    private HttpClient httpClient;

    private static final String OUTPUT_PROMPT = """
            在与用户的对话中，你在生成回答后，可以自行判断下你的回答的情感类型，包括：
            anger、joy、sad、fear、surprise、neutral，并最后以JSON格式输出，格式如下：
            {
                "emotion": "判断的情感类型(anger、joy、sad、fear、surprise、neutral)",
                "response": "你的回答内容"
            }
            注意：回答中严禁输出 <think>...</think> 标签及其内部内容，只输出最终结果。
            """;

    private static final Pattern THINK_PATTERN = Pattern.compile("<think>.*?</think>", Pattern.DOTALL);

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
     * 带 RAG 记忆的对话方法
     * @param messageHistory 前端传来的完整消息列表
     * @param personaName 角色名
     * @param relevantMemories 检索到的相关记忆（由 MemoryService 提供）
     */
    public Map<String, String> chatWithMemory(List<Map<String, String>> messageHistory,
                                               String personaName,
                                               List<String> relevantMemories) throws Exception {
        String persona = loadPersona(personaName);

        // 构建系统提示词：输出格式 + 角色设定 + 相关记忆
        StringBuilder systemPrompt = new StringBuilder(OUTPUT_PROMPT);
        systemPrompt.append(persona);

        if (relevantMemories != null && !relevantMemories.isEmpty()) {
            systemPrompt.append("\n\n【关于用户的已知信息（来自以往对话的记忆）】\n");
            for (String memory : relevantMemories) {
                systemPrompt.append("- ").append(memory).append("\n");
            }
            systemPrompt.append("请在合适的时候自然地引用这些信息，让用户感觉你记得他们，但不要生硬地复述。\n");
        }

        // 滑动窗口截断
        List<Map<String, String>> truncatedHistory = truncateHistory(messageHistory);

        List<Map<String, String>> messages = new java.util.ArrayList<>();
        messages.add(Map.of("role", "system", "content", systemPrompt.toString()));
        messages.addAll(truncatedHistory);

        return callLLM(messages);
    }

    /**
     * 原始的对话方法（保持向后兼容，同时也被 MemoryService 的记忆提取使用）
     */
    public Map<String, String> chat(List<Map<String, String>> messageHistory, String personaName) throws Exception {
        String persona = loadPersona(personaName);
        String systemPrompt = OUTPUT_PROMPT + persona;

        List<Map<String, String>> messages = new java.util.ArrayList<>();
        messages.add(Map.of("role", "system", "content", systemPrompt));
        messages.addAll(messageHistory);

        return callLLM(messages);
    }

    /**
     * 直接发送已构建好的 messages（供 MemoryService 记忆提取使用）
     * 不添加 OUTPUT_PROMPT，不解析 emotion
     */
    public Map<String, String> chatRaw(List<Map<String, String>> messages) throws Exception {
        Map<String, Object> body = Map.of(
                "model", model,
                "messages", messages,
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
                    JsonNode choices = node.get("choices");
                    if (choices != null && choices.isArray() && choices.size() > 0) {
                        JsonNode delta = choices.get(0).get("delta");
                        if (delta != null && delta.has("content")) {
                            String content = delta.get("content").asText();
                            if (content != null) {
                                fullResponse.append(content);
                            }
                        }
                    }
                }
            }
            String raw = THINK_PATTERN.matcher(fullResponse.toString()).replaceAll("").trim();
            return Map.of("response", raw);
        }
    }

    /**
     * 内部方法：调用 LLM 并处理 stream 响应
     */
    private Map<String, String> callLLM(List<Map<String, String>> messages) throws Exception {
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
                    JsonNode choices = node.get("choices");
                    if (choices != null && choices.isArray() && choices.size() > 0) {
                        JsonNode delta = choices.get(0).get("delta");
                        if (delta != null && delta.has("content")) {
                            String content = delta.get("content").asText();
                            if (content != null) {
                                fullResponse.append(content);
                            }
                        }
                    }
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
        try {
            Map<String, String> result = chat(messageHistory, personaName);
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

    private String escapeJson(String s) {
        if (s == null) return "";
        return s.replace("\\", "\\\\")
                .replace("\"", "\\\"")
                .replace("\n", "\\n")
                .replace("\r", "\\r")
                .replace("\t", "\\t");
    }
}
