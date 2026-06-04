package com.desktoppet.backend.service;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.context.annotation.Lazy;
import org.springframework.scheduling.annotation.Async;
import org.springframework.stereotype.Service;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/**
 * 记忆管理服务
 * 负责：记忆检索（RAG）+ 异步记忆提取 + 对话历史持久化
 */
@Service
public class MemoryService {

    private final EmbeddingService embeddingService;
    private final MemoryRepository memoryRepository;
    private final ChatService chatService;
    private final ObjectMapper objectMapper = new ObjectMapper();

    @Value("${memory.retrieval-top-k}")
    private int retrievalTopK;

    @Value("${memory.extraction-interval}")
    private int extractionInterval;

    @Value("${memory.similarity-threshold}")
    private double similarityThreshold;

    /**
     * 记忆提取的 System Prompt
     */
    private static final String EXTRACTION_PROMPT = """
            请从以下对话中分别提取关于【用户】和【助手】的关键事实、偏好和重要信息。

            【对话角色说明】：
            - "用户" (User)：正在与桌宠对话的人。在对话中以 "用户:" 表示。
            - "助手" (Assistant/桌宠)：桌宠角色本身。在对话中以 "助手:" 表示。

            【提取规则】：
            1. 分别提取关于【用户】和【助手】的有意义的、值得长期记住的信息。
            2. 必须明确区分说话者和信息的主体：
               - "用户:" 说的 "我..." 指的是用户本身。例如，"用户: 我今天很开心"，提取为："用户今天很开心"。
               - "助手:" 说的 "我..." 指的是助手本身。例如，"助手: 我最喜欢吃草莓了"，提取为："助手最喜欢吃草莓"。
            3. 忽略日常寒暄和无意义的闲聊（如"你好"、"谢谢"、"真棒"等）。
            4. 每条记忆必须是一个简短的陈述句，主语必须明确为“用户”或“助手”。
               示例：
               - "用户平时喜欢打羽毛球"
               - "助手性格比较害羞"
            5. 如果对话中没有新的、值得记住的信息，请返回空数组 []。

            以纯 JSON 数组格式输出，不要包含任何 Markdown 标记（如 ```json）或解释性文字。
            示例格式：["用户是一名程序员", "助手名字叫小爱", "用户养了一只猫叫小橘", "助手喜欢吃草莓"]

            以下是对话内容：
            """;

    public MemoryService(EmbeddingService embeddingService,
                         MemoryRepository memoryRepository,
                         @Lazy ChatService chatService) {
        this.embeddingService = embeddingService;
        this.memoryRepository = memoryRepository;
        this.chatService = chatService;
    }

    // ==================== 记忆检索（同步，在对话前调用） ====================

    /**
     * 根据用户最新消息，检索相关记忆
     * @param userMessage 用户最新发送的消息
     * @return 相关记忆文本列表（已按相似度排序）
     */
    public List<String> retrieveRelevantMemories(String userMessage) {
        try {
            int memoryCount = memoryRepository.getMemoryCount();
            if (memoryCount == 0) {
                return List.of();
            }

            float[] queryEmbedding = embeddingService.embed(userMessage, "query");
            List<MemoryRepository.MemoryEntry> results =
                    memoryRepository.searchSimilar(queryEmbedding, retrievalTopK);

            // 过滤掉相似度过低的结果（< 0.3 基本不相关）
            return results.stream()
                    .filter(entry -> entry.similarity() > 0.3)
                    .map(MemoryRepository.MemoryEntry::content)
                    .toList();
        } catch (Exception e) {
            System.err.println("[MemoryService] 记忆检索失败（不影响主流程）: " + e.getMessage());
            return List.of();
        }
    }

    // ==================== 对话持久化 ====================

    /**
     * 保存一条用户消息到历史记录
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

    // ==================== 异步记忆提取 ====================

    /**
     * 异步从最近对话中提取记忆
     * 使用 @Async 注解，在单独的线程池中执行，不阻塞主对话流程
     */
    @Async
    public void asyncExtractMemories(String sessionId) {
        try {
            System.out.println("[MemoryService] 开始异步提取记忆, sessionId=" + sessionId);

            // 1. 获取未提取的消息
            List<MemoryRepository.ChatMessage> messages =
                    memoryRepository.getUnextractedMessages(sessionId);
            if (messages.isEmpty()) {
                return;
            }

            // 2. 构建对话文本
            StringBuilder conversationText = new StringBuilder();
            for (MemoryRepository.ChatMessage msg : messages) {
                String roleName = "user".equals(msg.role()) ? "用户" : "助手";
                conversationText.append(roleName).append(": ").append(msg.content()).append("\n");
            }

            // 3. 调用 LLM 提取关键事实
            List<Map<String, String>> extractionMessages = List.of(
                    Map.of("role", "system", "content", EXTRACTION_PROMPT),
                    Map.of("role", "user", "content", conversationText.toString())
            );

            // 使用 ChatService 的 LLM 调用能力（复用已有的 streaming 逻辑）
            Map<String, String> result = chatService.chatRaw(extractionMessages);
            String responseText = result.get("response");

            // 4. 解析提取出的事实
            List<String> facts = parseFactsFromResponse(responseText);
            System.out.println("[MemoryService] 提取到 " + facts.size() + " 条记忆");

            // 5. 向量化并存储（带去重）
            int stored = 0;
            for (String fact : facts) {
                try {
                    float[] embedding = embeddingService.embed(fact, "db");

                    // 去重：检查是否已有高度相似的记忆
                    if (!memoryRepository.hasSimularMemory(embedding, similarityThreshold)) {
                        memoryRepository.saveMemory(fact, embedding, "session:" + sessionId);
                        stored++;
                        System.out.println("[MemoryService] 存储新记忆: " + fact);
                    } else {
                        System.out.println("[MemoryService] 跳过重复记忆: " + fact);
                    }
                } catch (Exception e) {
                    System.err.println("[MemoryService] 存储单条记忆失败: " + e.getMessage());
                }
            }

            // 6. 记录提取进度
            long lastMsgId = messages.get(messages.size() - 1).id();
            memoryRepository.logExtraction(sessionId, lastMsgId);

            System.out.println("[MemoryService] 记忆提取完成, 新增 " + stored + " 条, 总计 "
                    + memoryRepository.getMemoryCount() + " 条");

        } catch (Exception e) {
            System.err.println("[MemoryService] 异步记忆提取失败: " + e.getMessage());
            e.printStackTrace();
        }
    }

    /**
     * 从 LLM 回复中解析事实数组
     */
    private List<String> parseFactsFromResponse(String response) {
        List<String> facts = new ArrayList<>();
        try {
            // 清理可能的 <think>...</think> 标签
            String cleaned = response.replaceAll("<think>.*?</think>", "").trim();

            // 尝试找到 JSON 数组
            int start = cleaned.indexOf('[');
            int end = cleaned.lastIndexOf(']');
            if (start != -1 && end != -1 && end > start) {
                String jsonArray = cleaned.substring(start, end + 1);
                JsonNode node = objectMapper.readTree(jsonArray);
                if (node.isArray()) {
                    for (JsonNode item : node) {
                        String fact = item.asText().trim();
                        if (!fact.isEmpty()) {
                            facts.add(fact);
                        }
                    }
                }
            }
        } catch (Exception e) {
            System.err.println("[MemoryService] 解析事实失败: " + e.getMessage());
        }
        return facts;
    }
}
