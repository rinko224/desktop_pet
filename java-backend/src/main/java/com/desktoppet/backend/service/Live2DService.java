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
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.Random;
import java.util.concurrent.ConcurrentHashMap;

@Service
public class Live2DService {

    @Value("${bestdori.base-url}")
    private String bestdoriBaseUrl;

    private HttpClient httpClient;
    private final ObjectMapper objectMapper = new ObjectMapper();
    private final Random random = new Random();

    // 缓存所有服装信息
    private volatile JsonNode allCostumesCache = null;

    @PostConstruct
    public void init() {
        httpClient = HttpClient.newHttpClient();
    }

    public byte[] getLive2DByCostumeId(int costumeId) throws Exception {
        JsonNode info = fetchCostumeInfo(costumeId);
        return fetchLiveImage(info);
    }

    public Map<String, Object> getRandomLive2D(Integer characterId) throws Exception {
        if (allCostumesCache == null) {
            loadAllCostumes();
        }

        int selectedCostumeId;
        int selectedCharacterId;

        if (characterId != null) {
            List<String> costumeList = new ArrayList<>();
            allCostumesCache.fields().forEachRemaining(entry -> {
                JsonNode costume = entry.getValue();
                if (costume.has("characterId") && costume.get("characterId").asInt() == characterId) {
                    costumeList.add(entry.getKey());
                }
            });
            if (costumeList.isEmpty()) {
                throw new RuntimeException("No costumes found for character " + characterId);
            }
            selectedCostumeId = Integer.parseInt(costumeList.get(random.nextInt(costumeList.size())));
            selectedCharacterId = characterId;
        } else {
            List<String> allIds = new ArrayList<>();
            allCostumesCache.fieldNames().forEachRemaining(allIds::add);
            if (allIds.isEmpty()) {
                throw new RuntimeException("No costumes available");
            }
            selectedCostumeId = Integer.parseInt(allIds.get(random.nextInt(allIds.size())));
            JsonNode costume = allCostumesCache.get(String.valueOf(selectedCostumeId));
            selectedCharacterId = costume.has("characterId") ? costume.get("characterId").asInt() : selectedCostumeId / 1000;
        }

        JsonNode info = fetchCostumeInfo(selectedCostumeId);
        byte[] imageBytes = fetchLiveImage(info);

        Map<String, Object> result = new ConcurrentHashMap<>();
        result.put("image", imageBytes);
        result.put("costumeId", selectedCostumeId);
        result.put("characterId", selectedCharacterId);
        return result;
    }

    private void loadAllCostumes() throws Exception {
        HttpRequest request = HttpRequest.newBuilder()
                .uri(URI.create(bestdoriBaseUrl + "/api/costumes/all.5.json"))
                .GET()
                .build();
        HttpResponse<String> response = httpClient.send(request, HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8));
        allCostumesCache = objectMapper.readTree(response.body());
    }

    private JsonNode fetchCostumeInfo(int costumeId) throws Exception {
        HttpRequest request = HttpRequest.newBuilder()
                .uri(URI.create(bestdoriBaseUrl + "/api/costumes/" + costumeId + ".json"))
                .GET()
                .build();
        HttpResponse<String> response = httpClient.send(request, HttpResponse.BodyHandlers.ofString(StandardCharsets.UTF_8));
        return objectMapper.readTree(response.body());
    }

    private byte[] fetchLiveImage(JsonNode info) throws Exception {
        String server = determineServer(info);
        String sdResourceName = info.get("sdResourceName").asText();
        String url = bestdoriBaseUrl + "/assets/" + server + "/characters/livesd/" + sdResourceName + "_rip/sdchara.png";

        HttpRequest request = HttpRequest.newBuilder()
                .uri(URI.create(url))
                .GET()
                .build();
        HttpResponse<byte[]> response = httpClient.send(request, HttpResponse.BodyHandlers.ofByteArray());
        return response.body();
    }

    private String determineServer(JsonNode info) {
        JsonNode publishedAt = info.get("publishedAt");
        if (publishedAt != null && publishedAt.isArray()) {
            if (!publishedAt.get(0).isNull()) return "jp";
            if (!publishedAt.get(1).isNull()) return "en";
            if (!publishedAt.get(2).isNull()) return "tw";
            if (!publishedAt.get(3).isNull()) return "cn";
            if (!publishedAt.get(4).isNull()) return "kr";
        }
        return "jp";
    }

}
