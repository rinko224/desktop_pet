package com.desktoppet.backend.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import jakarta.annotation.PostConstruct;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;

@Service
public class ConfigService {

    @Value("${config.user-path}")
    private String userConfigPath;

    @Value("${config.costume-path}")
    private String costumeConfigPath;

    @Value("${config.persona-path}")
    private String personaPath;

    private final ObjectMapper objectMapper = new ObjectMapper();

    public JsonNode getUserConfig() throws IOException {
        return readJson(userConfigPath);
    }

    public void saveUserConfig(JsonNode config) throws IOException {
        writeJson(userConfigPath, config);
    }

    public JsonNode getCostumeConfig() throws IOException {
        return readJson(costumeConfigPath);
    }

    public JsonNode getPersona(String name) throws IOException {
        Path path = Path.of(personaPath, name + ".json");
        if (!Files.exists(path)) {
            return objectMapper.createObjectNode();
        }
        String content = Files.readString(path, StandardCharsets.UTF_8);
        return objectMapper.readTree(content);
    }

    private JsonNode readJson(String pathStr) throws IOException {
        Path path = Path.of(pathStr);
        if (!Files.exists(path)) {
            return objectMapper.createObjectNode();
        }
        String content = Files.readString(path, StandardCharsets.UTF_8);
        return objectMapper.readTree(content);
    }

    private void writeJson(String pathStr, JsonNode node) throws IOException {
        Path path = Path.of(pathStr);
        Files.createDirectories(path.getParent());
        String content = objectMapper.writerWithDefaultPrettyPrinter().writeValueAsString(node);
        Files.writeString(path, content, StandardCharsets.UTF_8);
    }
}
