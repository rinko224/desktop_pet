package com.desktoppet.backend.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Lazy;
import org.springframework.scheduling.annotation.Async;
import org.springframework.stereotype.Service;

import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;

/**
 * 记忆管理服务
 * 负责：记忆检索（小规模全量注入 + 多轮上下文混合检索）+ 异步 Mem0 风格记忆提取与合并
 */
@Service
public class MemoryService {

    private final EmbeddingService embeddingService;
    private final MemoryRepository memoryRepository;
    private final ChatService chatService;
    private final ObjectMapper objectMapper = new ObjectMapper();
    private final Set<String> extractingSessions = ConcurrentHashMap.newKeySet();

    @Value("${memory.retrieval-top-k}")
    private int retrievalTopK;

    @Value("${memory.full-inject-threshold:25}")
    private int fullInjectThreshold;

    @Value("${memory.extraction-interval}")
    private int extractionInterval;

    @Value("${memory.similarity-threshold}")
    private double similarityThreshold;

    /**
     * 轻量 Mem0 记忆提取与合并 System Prompt
     */
    private static final String EXTRACTION_PROMPT = """
            你是桌宠的长期记忆管理员。请根据【已有记忆列表】、【前序背景对话】和【待提取的新对话】，判断需要新增、更新或删除哪些长期记忆。

            【对话角色说明】：
            - "用户" (User)：正在与桌宠对话的人。
            - "助手" (Assistant/桌宠)：桌宠角色本身。

            【提取与整理规则】：
            1. 分别提取关于【用户】和【助手】的有长期价值的事实、偏好、习惯、人物/宠物关系等，忽略日常寒暄（如"你好"、"谢谢"、"早安"等）。
            2. 必须明确区分主体，每条记忆必须是一个完整的简短陈述句，主语明确为"用户"或"助手"。
            3. 【前序背景对话】仅用于理解【待提取的新对话】中的代词或省略（例如"它"、"那个名字"），不要重复提取前序对话里早已记录的事实。
            4. 必须对照【已有记忆列表】决定操作类型：
               - ADD：全新的、现有记忆未涵盖的重要事实。格式：{"action": "ADD", "content": "..."}
               - UPDATE：为某条已有记忆补充新细节或修改已变化的信息（例如已有 [ID=3] "用户之前养过一只仓鼠"，新对话提到叫"小春"，应合并更新为 "用户之前养过一只叫小春的仓鼠"；或已有喜好发生改变）。格式：{"action": "UPDATE", "id": 3, "content": "..."}
               - DELETE：某条已有记忆已明确过时、被否定，或已被合并到另一条 UPDATE 记忆中而成为冗余碎片。格式：{"action": "DELETE", "id": 5}
            5. 如果新对话没有需要新增、更新或删除的记忆，直接返回空数组 []。

            严格以纯 JSON 数组格式输出，不要包含任何 Markdown 标记（如 ```json）或解释性文字。
            示例输出：
            [
              {"action": "UPDATE", "id": 3, "content": "用户之前养过一只叫小春的仓鼠"},
              {"action": "ADD", "content": "用户喜欢吃微辣的川菜"}
            ]
            """;

    private record MemoryOp(String action, Integer id, String content) {}

    public MemoryService(EmbeddingService embeddingService,
                         MemoryRepository memoryRepository,
                         @Lazy ChatService chatService) {
        this.embeddingService = embeddingService;
        this.memoryRepository = memoryRepository;
        this.chatService = chatService;
    }

    // ==================== 记忆检索（同步，在对话前调用） ====================

    /**
     * 根据单条用户消息检索相关记忆（保留兼容接口）
     */
    public List<String> retrieveRelevantMemories(String userMessage) {
        return executeRetrieval(userMessage);
    }

    /**
     * 根据最近多轮对话历史检索相关记忆（小规模全量注入 + 混合检索）
     */
    public List<String> retrieveRelevantMemories(List<Map<String, String>> messageHistory) {
        return executeRetrieval(buildRetrievalQuery(messageHistory));
    }

    private List<String> executeRetrieval(String query) {
        try {
            int memoryCount = memoryRepository.getMemoryCount();
            if (memoryCount == 0) {
                return List.of();
            }
            if (memoryCount <= fullInjectThreshold) {
                return memoryRepository.listMemories().stream()
                        .map(MemoryRepository.MemoryEntry::content)
                        .toList();
            }
            if (query == null || query.isBlank()) {
                return List.of();
            }

            float[] queryEmbedding = embeddingService.embed(query, "query");
            List<MemoryRepository.MemoryEntry> results =
                    memoryRepository.searchHybrid(queryEmbedding, query, retrievalTopK);

            return results.stream()
                    .filter(entry -> entry.similarity() > 0.25)
                    .map(MemoryRepository.MemoryEntry::content)
                    .toList();
        } catch (Exception e) {
            System.err.println("[MemoryService] 记忆检索失败（不影响主流程）: " + e.getMessage());
            return List.of();
        }
    }

    private String buildRetrievalQuery(List<Map<String, String>> messageHistory) {
        if (messageHistory == null || messageHistory.isEmpty()) {
            return "";
        }

        List<String> recentUsers = new ArrayList<>();
        int latestUserIndex = -1;

        for (int i = messageHistory.size() - 1; i >= 0 && recentUsers.size() < 3; i--) {
            Map<String, String> msg = messageHistory.get(i);
            String role = msg.get("role");
            String content = msg.get("content");
            if ("user".equals(role) && content != null && !content.isBlank()) {
                if (latestUserIndex == -1) {
                    latestUserIndex = i;
                }
                recentUsers.add(content.trim());
            }
        }

        Collections.reverse(recentUsers);
        if (recentUsers.isEmpty()) {
            return "";
        }

        String latestUserMsg = recentUsers.get(recentUsers.size() - 1);
        List<String> parts = new ArrayList<>(recentUsers);

        // 对短追问/指代句补充紧邻上一条助手回复，保留话题主体上下文
        if (latestUserMsg.length() < 15 && latestUserIndex > 0) {
            for (int i = latestUserIndex - 1; i >= 0; i--) {
                Map<String, String> prev = messageHistory.get(i);
                if ("assistant".equals(prev.get("role"))) {
                    String assistantContent = prev.get("content");
                    if (assistantContent != null && !assistantContent.isBlank()) {
                        String trimmed = assistantContent.trim();
                        if (trimmed.length() > 80) {
                            trimmed = trimmed.substring(0, 80);
                        }
                        parts.add(Math.max(0, parts.size() - 1), trimmed);
                    }
                    break;
                }
            }
        }

        return String.join("\n", parts);
    }

    // ==================== 对话持久化 ====================

    /**
     * 保存一条对话消息到历史记录
     */
    public void saveChatMessage(String sessionId, String role, String content) {
        try {
            memoryRepository.saveChatMessage(sessionId, role, content);
        } catch (Exception e) {
            System.err.println("[MemoryService] 保存对话消息失败: " + e.getMessage());
        }
    }

    /**
     * 检查是否需要触发记忆提取，如果需要则异步执行
     */
    public void checkAndExtractMemories(String sessionId) {
        try {
            int unextracted = memoryRepository.getUnextractedMessageCount(sessionId);
            if (unextracted >= extractionInterval) {
                asyncExtractMemories(sessionId);
            }
        } catch (Exception e) {
            System.err.println("[MemoryService] 检查提取条件失败: " + e.getMessage());
        }
    }

    // ==================== 异步记忆提取（轻量 Mem0） ====================

    /**
     * 异步从最近对话中提取、合并或清理记忆
     */
    @Async
    public void asyncExtractMemories(String sessionId) {
        if (!extractingSessions.add(sessionId)) {
            return;
        }
        try {
            System.out.println("[MemoryService] 开始异步提取记忆, sessionId=" + sessionId);

            // 1. 获取未提取的新消息
            List<MemoryRepository.ChatMessage> messages =
                    memoryRepository.getUnextractedMessages(sessionId);
            if (messages.isEmpty()) {
                return;
            }

            // 2. 获取前序重叠上下文（最多 2 条）
            List<MemoryRepository.ChatMessage> overlap =
                    memoryRepository.getRecentMessagesBefore(sessionId, messages.get(0).id(), 2);

            String newConversationText = formatConversation(messages);
            String overlapText = formatConversation(overlap);

            // 3. 获取已有候选记忆供合并/去重参考
            List<MemoryRepository.MemoryEntry> existingMemories = loadCandidateMemories(newConversationText);
            Set<Integer> validExistingIds = new HashSet<>();
            StringBuilder existingSection = new StringBuilder();
            if (existingMemories.isEmpty()) {
                existingSection.append("(暂无)");
            } else {
                for (MemoryRepository.MemoryEntry entry : existingMemories) {
                    validExistingIds.add(entry.id());
                    existingSection.append("[ID=").append(entry.id()).append("] ")
                            .append(entry.content()).append("\n");
                }
            }

            // 4. 构建提取请求
            StringBuilder userPrompt = new StringBuilder();
            userPrompt.append("【已有记忆列表】：\n").append(existingSection).append("\n");
            if (!overlapText.isBlank()) {
                userPrompt.append("【前序背景对话（仅供理解指代，无需重复提取）】：\n")
                        .append(overlapText).append("\n");
            }
            userPrompt.append("【待提取的新对话】：\n").append(newConversationText);

            List<Map<String, String>> extractionMessages = List.of(
                    Map.of("role", "system", "content", EXTRACTION_PROMPT),
                    Map.of("role", "user", "content", userPrompt.toString())
            );

            Map<String, String> result = chatService.chatRaw(extractionMessages);
            String responseText = result.get("response");

            // 5. 解析并执行 ADD / UPDATE / DELETE 操作
            List<MemoryOp> ops = parseMemoryOps(responseText);
            System.out.println("[MemoryService] 解析到 " + ops.size() + " 条记忆操作");

            int added = 0;
            int updated = 0;
            int deleted = 0;

            for (MemoryOp op : ops) {
                try {
                    switch (op.action()) {
                        case "ADD" -> {
                            if (op.content().isBlank()) {
                                continue;
                            }
                            float[] embedding = embeddingService.embed(op.content(), "db");
                            if (!memoryRepository.hasSimularMemory(embedding, similarityThreshold)) {
                                memoryRepository.saveMemory(op.content(), embedding, "session:" + sessionId);
                                added++;
                                System.out.println("[MemoryService] 新增记忆: " + op.content());
                            } else {
                                System.out.println("[MemoryService] 跳过重复记忆: " + op.content());
                            }
                        }
                        case "UPDATE" -> {
                            if (op.id() == null || !validExistingIds.contains(op.id()) || op.content().isBlank()) {
                                continue;
                            }
                            float[] embedding = embeddingService.embed(op.content(), "db");
                            if (memoryRepository.updateMemory(op.id(), op.content(), embedding)) {
                                updated++;
                                System.out.println("[MemoryService] 更新记忆 [ID=" + op.id() + "]: " + op.content());
                            }
                        }
                        case "DELETE" -> {
                            if (op.id() == null || !validExistingIds.contains(op.id())) {
                                continue;
                            }
                            if (memoryRepository.deleteMemory(op.id())) {
                                deleted++;
                                System.out.println("[MemoryService] 删除记忆 [ID=" + op.id() + "]");
                            }
                        }
                        default -> {
                        }
                    }
                } catch (Exception e) {
                    System.err.println("[MemoryService] 执行记忆操作失败 (" + op.action() + "): " + e.getMessage());
                }
            }

            // 6. 记录提取进度
            long lastMsgId = messages.get(messages.size() - 1).id();
            memoryRepository.logExtraction(sessionId, lastMsgId);

            System.out.println("[MemoryService] 记忆提取完成, 新增 " + added + " 条, 更新 " + updated
                    + " 条, 删除 " + deleted + " 条, 总计 " + memoryRepository.getMemoryCount() + " 条");

        } catch (Exception e) {
            System.err.println("[MemoryService] 异步记忆提取失败: " + e.getMessage());
            e.printStackTrace();
        } finally {
            extractingSessions.remove(sessionId);
        }
    }

    private List<MemoryRepository.MemoryEntry> loadCandidateMemories(String conversationText) throws Exception {
        int total = memoryRepository.getMemoryCount();
        if (total == 0) {
            return List.of();
        }
        if (total <= fullInjectThreshold) {
            return memoryRepository.listMemories();
        }
        try {
            float[] convEmbedding = embeddingService.embed(conversationText, "query");
            return memoryRepository.searchHybrid(convEmbedding, conversationText, 10);
        } catch (Exception e) {
            System.err.println("[MemoryService] 加载候选记忆失败，回退为最近记忆: " + e.getMessage());
            return memoryRepository.listMemories().stream().limit(10).toList();
        }
    }

    private String formatConversation(List<MemoryRepository.ChatMessage> messages) {
        if (messages == null || messages.isEmpty()) {
            return "";
        }
        StringBuilder sb = new StringBuilder();
        for (MemoryRepository.ChatMessage msg : messages) {
            String roleName = "user".equals(msg.role()) ? "用户" : "助手";
            sb.append(roleName).append(": ").append(msg.content()).append("\n");
        }
        return sb.toString();
    }

    /**
     * 从 LLM 回复中解析结构化记忆操作数组（兼容旧式纯字符串数组）
     */
    private List<MemoryOp> parseMemoryOps(String response) {
        List<MemoryOp> ops = new ArrayList<>();
        if (response == null || response.isBlank()) {
            return ops;
        }
        try {
            String cleaned = response.replaceAll("(?s)<think>.*?</think>", "").trim();
            int start = cleaned.indexOf('[');
            int end = cleaned.lastIndexOf(']');
            if (start == -1 || end == -1 || end <= start) {
                return ops;
            }
            String jsonArray = cleaned.substring(start, end + 1);
            JsonNode node = objectMapper.readTree(jsonArray);
            if (!node.isArray()) {
                return ops;
            }
            for (JsonNode item : node) {
                if (item.isTextual()) {
                    String fact = item.asText().trim();
                    if (!fact.isEmpty()) {
                        ops.add(new MemoryOp("ADD", null, fact));
                    }
                } else if (item.isObject()) {
                    String action = item.hasNonNull("action")
                            ? item.get("action").asText("").trim().toUpperCase()
                            : "";
                    Integer id = item.hasNonNull("id") ? item.get("id").asInt() : null;
                    String content = item.hasNonNull("content")
                            ? item.get("content").asText("").trim()
                            : "";
                    if (!action.isEmpty()) {
                        ops.add(new MemoryOp(action, id, content));
                    }
                }
            }
        } catch (Exception e) {
            System.err.println("[MemoryService] 解析记忆操作失败: " + e.getMessage());
        }
        return ops;
    }
}
