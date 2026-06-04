package com.desktoppet.backend.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import jakarta.annotation.PostConstruct;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.nio.charset.StandardCharsets;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * 通用 Embedding API 客户端
 * 自动兼容 OpenAI 格式和 MiniMax 格式，将文本转为向量供记忆检索使用。
 *
 * 支持的 API 服务：
 * - OpenAI / DashScope / DeepSeek 等（标准 OpenAI 兼容格式）
 * - MiniMax（自有格式）
 *
 * 自动检测响应格式，无需手动指定厂商。
 */
@Service
public class EmbeddingService {

    @Value("${embedding.api-key}")
    private String apiKey;

    @Value("${embedding.base-url}")
    private String baseUrl;

    @Value("${embedding.model}")
    private String embeddingModel;

    private final ObjectMapper objectMapper = new ObjectMapper();
    private HttpClient httpClient;

    @PostConstruct
    public void init() {
        httpClient = HttpClient.newHttpClient();
    }

    /**
     * 将单条文本转为 embedding 向量。
     * 自动检测 API 响应格式（OpenAI / MiniMax），无需手动配置。
     *
     * @param text 待向量化的文本
     * @param type 向量用途标记，仅 MiniMax 使用（"db" 或 "query"），其他厂商忽略此参数
     */
    public float[] embed(String text, String type) throws Exception {
        // 构建请求体：同时包含 OpenAI 和 MiniMax 的字段
        // OpenAI 兼容接口需要 "input" 字段，MiniMax 需要 "texts" + "type" 字段
        // 大多数 API 会忽略不认识的字段，因此可以安全地同时发送
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("model", embeddingModel);
        body.put("input", List.of(text));   // OpenAI 格式
        body.put("texts", List.of(text));   // MiniMax 格式
        body.put("type", type);             // MiniMax 格式（其他厂商忽略）

        String jsonBody = objectMapper.writeValueAsString(body);

        HttpRequest request = HttpRequest.newBuilder()
                .uri(URI.create(baseUrl + "/embeddings"))
                .header("Authorization", "Bearer " + apiKey)
                .header("Content-Type", "application/json")
                .POST(HttpRequest.BodyPublishers.ofString(jsonBody, StandardCharsets.UTF_8))
                .build();

        HttpResponse<String> response = httpClient.send(request, HttpResponse.BodyHandlers.ofString());

        if (response.statusCode() != 200) {
            throw new RuntimeException("Embedding API 调用失败, status=" + response.statusCode()
                    + ", body=" + response.body());
        }

        JsonNode root = objectMapper.readTree(response.body());
        return parseEmbeddingResponse(root, response.body());
    }

    /**
     * 自动检测并解析 Embedding API 响应。
     *
     * 支持两种格式：
     * 1. OpenAI 格式:  {"data": [{"embedding": [0.1, 0.2, ...]}]}
     * 2. MiniMax 格式: {"vectors": [[0.1, 0.2, ...]]}
     */
    private float[] parseEmbeddingResponse(JsonNode root, String rawBody) {
        // 1. 尝试 OpenAI 兼容格式: data[0].embedding
        JsonNode dataArray = root.get("data");
        if (dataArray != null && dataArray.isArray() && !dataArray.isEmpty()) {
            JsonNode embeddingNode = dataArray.get(0).get("embedding");
            if (embeddingNode != null && embeddingNode.isArray() && !embeddingNode.isEmpty()) {
                return jsonArrayToFloats(embeddingNode);
            }
        }

        // 2. 尝试 MiniMax 格式: vectors[0]
        JsonNode vectorsArray = root.get("vectors");
        if (vectorsArray != null && vectorsArray.isArray() && !vectorsArray.isEmpty()) {
            JsonNode embeddingNode = vectorsArray.get(0);
            if (embeddingNode != null && embeddingNode.isArray() && !embeddingNode.isEmpty()) {
                return jsonArrayToFloats(embeddingNode);
            }
        }

        // 3. 两种格式都没匹配到，检查是否有错误信息
        JsonNode baseResp = root.get("base_resp");
        if (baseResp != null && baseResp.has("status_msg")) {
            throw new RuntimeException("Embedding API 错误: " + baseResp.get("status_msg").asText());
        }

        throw new RuntimeException("Embedding API 返回格式无法识别（不是 OpenAI 也不是 MiniMax 格式）: " + rawBody);
    }

    /**
     * 将 JSON 数组节点转为 float[]
     */
    private float[] jsonArrayToFloats(JsonNode arrayNode) {
        float[] embedding = new float[arrayNode.size()];
        for (int i = 0; i < arrayNode.size(); i++) {
            embedding[i] = (float) arrayNode.get(i).asDouble();
        }
        return embedding;
    }

    /**
     * 批量 embedding（逐条调用，避免 batch 兼容性问题）
     */
    public List<float[]> embedBatch(List<String> texts, String type) throws Exception {
        return texts.stream()
                .map(text -> {
                    try {
                        return embed(text, type);
                    } catch (Exception e) {
                        throw new RuntimeException("批量 embedding 失败: " + text, e);
                    }
                })
                .toList();
    }
}
