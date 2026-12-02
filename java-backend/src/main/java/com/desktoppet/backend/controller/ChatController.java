package com.desktoppet.backend.controller;

import com.desktoppet.backend.dto.ChatRequest;
import com.desktoppet.backend.service.ChatService;
import com.desktoppet.backend.service.MemoryService;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;
import org.springframework.web.servlet.mvc.method.annotation.SseEmitter;

import java.util.List;
import java.util.Map;
import java.util.UUID;

@RestController
@RequestMapping("/api/chat")
public class ChatController {

    private final ChatService chatService;
    private final MemoryService memoryService;

    public ChatController(ChatService chatService, MemoryService memoryService) {
        this.chatService = chatService;
        this.memoryService = memoryService;
    }

    @PostMapping
    public ResponseEntity<Map<String, String>> chat(@RequestBody ChatRequest request) {
        try {
            // 1. 获取用户最新消息
            String latestUserMessage = getLatestUserMessage(request.getMessageHistory());

            // 2. 检索相关记忆（结合多轮上下文）
            List<String> memories = memoryService.retrieveRelevantMemories(request.getMessageHistory());

            // 3. 带记忆的对话
            Map<String, String> result = chatService.chatWithMemory(
                    request.getMessageHistory(),
                    request.getPersonaName(),
                    memories
            );

            // 4. 持久化对话消息 + 触发记忆提取检查（异步）
            String sessionId = request.getSessionId() != null
                    ? request.getSessionId()
                    : UUID.randomUUID().toString();

            memoryService.saveChatMessage(sessionId, "user", latestUserMessage);
            memoryService.saveChatMessage(sessionId, "assistant", result.get("response"));
            memoryService.checkAndExtractMemories(sessionId);

            return ResponseEntity.ok(result);
        } catch (Exception e) {
            return ResponseEntity.status(HttpStatus.INTERNAL_SERVER_ERROR)
                    .body(Map.of("error", e.getMessage()));
        }
    }

    @PostMapping(value = "/stream", produces = MediaType.TEXT_EVENT_STREAM_VALUE)
    public SseEmitter streamChat(@RequestBody ChatRequest request) {
        SseEmitter emitter = new SseEmitter(300_000L); // 5分钟超时
        String latestUserMessage = getLatestUserMessage(request.getMessageHistory());
        List<String> memories = memoryService.retrieveRelevantMemories(request.getMessageHistory());
        String sessionId = request.getSessionId() != null
                ? request.getSessionId()
                : UUID.randomUUID().toString();

        chatService.streamChatWithMemory(
                request.getMessageHistory(),
                request.getPersonaName(),
                memories,
                emitter,
                assistantReply -> {
                    memoryService.saveChatMessage(sessionId, "user", latestUserMessage);
                    memoryService.saveChatMessage(sessionId, "assistant", assistantReply);
                    memoryService.checkAndExtractMemories(sessionId);
                }
        );
        return emitter;
    }

    private String getLatestUserMessage(List<Map<String, String>> history) {
        if (history == null || history.isEmpty()) {
            return "";
        }
        // 从后往前找第一条 user 消息
        for (int i = history.size() - 1; i >= 0; i--) {
            Map<String, String> msg = history.get(i);
            if ("user".equals(msg.get("role"))) {
                return msg.get("content");
            }
        }
        return history.get(history.size() - 1).get("content");
    }
}
