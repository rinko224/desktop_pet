package com.desktoppet.backend.controller;

import com.desktoppet.backend.service.ConfigService;
import com.fasterxml.jackson.databind.JsonNode;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/config")
public class ConfigController {

    private final ConfigService configService;

    public ConfigController(ConfigService configService) {
        this.configService = configService;
    }

    @GetMapping("/user")
    public ResponseEntity<JsonNode> getUserConfig() {
        try {
            return ResponseEntity.ok(configService.getUserConfig());
        } catch (Exception e) {
            return ResponseEntity.internalServerError().build();
        }
    }

    @PostMapping("/user")
    public ResponseEntity<Void> saveUserConfig(@RequestBody JsonNode config) {
        try {
            configService.saveUserConfig(config);
            return ResponseEntity.ok().build();
        } catch (Exception e) {
            return ResponseEntity.internalServerError().build();
        }
    }

    @GetMapping("/costume")
    public ResponseEntity<JsonNode> getCostumeConfig() {
        try {
            return ResponseEntity.ok(configService.getCostumeConfig());
        } catch (Exception e) {
            return ResponseEntity.internalServerError().build();
        }
    }

    @GetMapping("/persona/{name}")
    public ResponseEntity<JsonNode> getPersona(@PathVariable String name) {
        try {
            return ResponseEntity.ok(configService.getPersona(name));
        } catch (Exception e) {
            return ResponseEntity.internalServerError().build();
        }
    }
}
