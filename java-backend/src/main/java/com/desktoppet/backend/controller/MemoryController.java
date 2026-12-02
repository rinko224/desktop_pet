package com.desktoppet.backend.controller;

import com.desktoppet.backend.service.MemoryRepository;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

import java.util.List;
import java.util.Map;

/**
 * 长期记忆管理接口
 * 提供查看、删除、清空 RAG 记忆的能力
 */
@RestController
@RequestMapping("/api/memories")
public class MemoryController {

    private final MemoryRepository memoryRepository;

    public MemoryController(MemoryRepository memoryRepository) {
        this.memoryRepository = memoryRepository;
    }

    @GetMapping
    public ResponseEntity<?> listMemories() {
        try {
            List<MemoryRepository.MemoryEntry> memories = memoryRepository.listMemories();
            return ResponseEntity.ok(memories);
        } catch (Exception e) {
            return ResponseEntity.status(HttpStatus.INTERNAL_SERVER_ERROR)
                    .body(Map.of("error", e.getMessage()));
        }
    }

    @DeleteMapping("/{id}")
    public ResponseEntity<?> deleteMemory(@PathVariable int id) {
        try {
            boolean deleted = memoryRepository.deleteMemory(id);
            if (deleted) {
                return ResponseEntity.ok(Map.of("deleted", true, "id", id));
            }
            return ResponseEntity.status(HttpStatus.NOT_FOUND)
                    .body(Map.of("error", "Memory not found: " + id));
        } catch (Exception e) {
            return ResponseEntity.status(HttpStatus.INTERNAL_SERVER_ERROR)
                    .body(Map.of("error", e.getMessage()));
        }
    }

    @DeleteMapping
    public ResponseEntity<?> clearMemories() {
        try {
            memoryRepository.clearMemories();
            return ResponseEntity.ok(Map.of("cleared", true));
        } catch (Exception e) {
            return ResponseEntity.status(HttpStatus.INTERNAL_SERVER_ERROR)
                    .body(Map.of("error", e.getMessage()));
        }
    }
}
