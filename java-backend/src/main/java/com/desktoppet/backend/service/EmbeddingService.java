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
import java.util.List;
import java.util.Map;

/**
 * MiniMax Embedding API 客户端
 * 将文本转为向量，供记忆检索使用
 */
@Service
public class EmbeddingService {

    @Value("${minimax.api-key}")
    private String apiKey;

    @Value("${minimax.base-url}")
    private String baseUrl;

    @Value("${minimax.embedding-model}")
    private String embeddingModel;

    private final ObjectMapper objectMapper = new ObjectMapper();
    private HttpClient httpClient;

    @PostConstruct
    public void init() {
        httpClient = HttpClient.newHttpClient();
    }

    /**
     * 将单条文本转为 embedding 向量
     * @param type 向量用途："db" (存入数据库) 或 "query" (用户检索)
     */
    public float[] embed(String text, String type) throws Exception {
        Map<String, Object> body = Map.of(
                "model", embeddingModel,
                "texts", List.of(text),
                "type", type
        );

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
        JsonNode vectorsArray = root.get("vectors");
        if (vectorsArray == null || !vectorsArray.isArray() || vectorsArray.isEmpty()) {
            throw new RuntimeException("Embedding API 返回格式异常(找不到vectors): " + response.body());
        }

        JsonNode embeddingNode = vectorsArray.get(0);
        if (embeddingNode == null || !embeddingNode.isArray()) {
            throw new RuntimeException("Embedding API 返回无向量数据: " + response.body());
        }

        float[] embedding = new float[embeddingNode.size()];
        for (int i = 0; i < embeddingNode.size(); i++) {
            embedding[i] = (float) embeddingNode.get(i).asDouble();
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
