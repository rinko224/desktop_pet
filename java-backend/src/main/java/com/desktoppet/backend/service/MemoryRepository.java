package com.desktoppet.backend.service;

import jakarta.annotation.PostConstruct;
import jakarta.annotation.PreDestroy;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Repository;

import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.file.Files;
import java.nio.file.Path;
import java.sql.*;
import java.util.ArrayList;
import java.util.List;

/**
 * 本地 SQLite 记忆存储库
 * 使用纯 Java 余弦相似度进行向量检索（桌宠量级 < 10K 条，无需 SIMD 加速）
 */
@Repository
public class MemoryRepository {

    @Value("${memory.db-path}")
    private String dbPath;

    private Connection connection;

    @PostConstruct
    public void init() throws Exception {
        // 确保目录存在
        Path path = Path.of(dbPath);
        if (path.getParent() != null) {
            Files.createDirectories(path.getParent());
        }

        // 建立连接
        connection = DriverManager.getConnection("jdbc:sqlite:" + dbPath);
        connection.setAutoCommit(true);

        // 创建表
        try (Statement stmt = connection.createStatement()) {
            stmt.execute("""
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    content TEXT NOT NULL,
                    embedding BLOB NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    source TEXT
                )
            """);

            stmt.execute("""
                CREATE TABLE IF NOT EXISTS chat_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """);

            stmt.execute("""
                CREATE TABLE IF NOT EXISTS extraction_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    last_message_id INTEGER,
                    extracted_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """);

            stmt.execute("CREATE INDEX IF NOT EXISTS idx_chat_session ON chat_messages(session_id)");
        }

        System.out.println("[MemoryRepository] 数据库初始化完成: " + dbPath);
    }

    @PreDestroy
    public void close() {
        try {
            if (connection != null && !connection.isClosed()) {
                connection.close();
            }
        } catch (SQLException e) {
            System.err.println("[MemoryRepository] 关闭数据库连接失败: " + e.getMessage());
        }
    }

    // ==================== 记忆操作 ====================

    /**
     * 存储一条记忆（文本 + 向量）
     */
    public void saveMemory(String content, float[] embedding, String source) throws SQLException {
        String sql = "INSERT INTO memories (content, embedding, source) VALUES (?, ?, ?)";
        try (PreparedStatement ps = connection.prepareStatement(sql)) {
            ps.setString(1, content);
            ps.setBytes(2, floatsToBytes(embedding));
            ps.setString(3, source);
            ps.executeUpdate();
        }
    }

    /**
     * 余弦相似度检索最相关的 topK 条记忆
     * 对于 < 10K 条记忆，暴力搜索耗时 < 10ms
     */
    public List<MemoryEntry> searchSimilar(float[] queryEmbedding, int topK) throws SQLException {
        List<MemoryEntry> allMemories = new ArrayList<>();

        String sql = "SELECT id, content, embedding, created_at FROM memories";
        try (Statement stmt = connection.createStatement();
             ResultSet rs = stmt.executeQuery(sql)) {
            while (rs.next()) {
                float[] storedEmbedding = bytesToFloats(rs.getBytes("embedding"));
                try {
                    double similarity = cosineSimilarity(queryEmbedding, storedEmbedding);
                    allMemories.add(new MemoryEntry(
                            rs.getInt("id"),
                            rs.getString("content"),
                            similarity,
                            rs.getString("created_at")
                    ));
                } catch (IllegalArgumentException e) {
                    // 向量维度不匹配，说明用户切换了 Embedding 模型
                    System.err.println("[MemoryRepository] 检测到向量维度不匹配，正在自动清空旧的记忆表以适应新模型: " + e.getMessage());
                    clearMemories();
                    return List.of();
                }
            }
        }

        // 按相似度降序，取 topK
        return allMemories.stream()
                .sorted((a, b) -> Double.compare(b.similarity(), a.similarity()))
                .limit(topK)
                .toList();
    }

    /**
     * 检查是否存在高度相似的记忆（用于去重）
     */
    public boolean hasSimularMemory(float[] embedding, double threshold) throws SQLException {
        String sql = "SELECT embedding FROM memories";
        try (Statement stmt = connection.createStatement();
             ResultSet rs = stmt.executeQuery(sql)) {
            while (rs.next()) {
                float[] stored = bytesToFloats(rs.getBytes("embedding"));
                try {
                    if (cosineSimilarity(embedding, stored) >= threshold) {
                        return true;
                    }
                } catch (IllegalArgumentException e) {
                    // 向量维度不匹配，说明用户切换了 Embedding 模型
                    System.err.println("[MemoryRepository] 检测到向量维度不匹配，正在自动清空旧的记忆表以适应新模型: " + e.getMessage());
                    clearMemories();
                    return false;
                }
            }
        }
        return false;
    }

    /**
     * 清空记忆表（当切换 embedding 模型导致维度冲突时调用）
     */
    public void clearMemories() {
        String sql = "DELETE FROM memories";
        try (Statement stmt = connection.createStatement()) {
            stmt.execute(sql);
            System.out.println("[MemoryRepository] 已清空 memories 表 (因为模型维度冲突)");
        } catch (SQLException e) {
            System.err.println("[MemoryRepository] 清空 memories 表失败: " + e.getMessage());
        }
    }

    /**
     * 获取记忆总数
     */
    public int getMemoryCount() throws SQLException {
        try (Statement stmt = connection.createStatement();
             ResultSet rs = stmt.executeQuery("SELECT COUNT(*) FROM memories")) {
            return rs.next() ? rs.getInt(1) : 0;
        }
    }

    // ==================== 对话历史操作 ====================

    /**
     * 保存一条对话消息
     */
    public long saveChatMessage(String sessionId, String role, String content) throws SQLException {
        String sql = "INSERT INTO chat_messages (session_id, role, content) VALUES (?, ?, ?)";
        try (PreparedStatement ps = connection.prepareStatement(sql, Statement.RETURN_GENERATED_KEYS)) {
            ps.setString(1, sessionId);
            ps.setString(2, role);
            ps.setString(3, content);
            ps.executeUpdate();
            try (ResultSet keys = ps.getGeneratedKeys()) {
                return keys.next() ? keys.getLong(1) : -1;
            }
        }
    }

    /**
     * 获取指定会话的未提取消息数（从上次提取后累计）
     */
    public int getUnextractedMessageCount(String sessionId) throws SQLException {
        String sql = """
            SELECT COUNT(*) FROM chat_messages
            WHERE session_id = ? AND id > COALESCE(
                (SELECT last_message_id FROM extraction_log WHERE session_id = ? ORDER BY id DESC LIMIT 1),
                0
            )
        """;
        try (PreparedStatement ps = connection.prepareStatement(sql)) {
            ps.setString(1, sessionId);
            ps.setString(2, sessionId);
            try (ResultSet rs = ps.executeQuery()) {
                return rs.next() ? rs.getInt(1) : 0;
            }
        }
    }

    /**
     * 获取指定会话中自上次提取以来的消息
     */
    public List<ChatMessage> getUnextractedMessages(String sessionId) throws SQLException {
        String sql = """
            SELECT id, role, content, created_at FROM chat_messages
            WHERE session_id = ? AND id > COALESCE(
                (SELECT last_message_id FROM extraction_log WHERE session_id = ? ORDER BY id DESC LIMIT 1),
                0
            )
            ORDER BY id ASC
        """;
        List<ChatMessage> messages = new ArrayList<>();
        try (PreparedStatement ps = connection.prepareStatement(sql)) {
            ps.setString(1, sessionId);
            ps.setString(2, sessionId);
            try (ResultSet rs = ps.executeQuery()) {
                while (rs.next()) {
                    messages.add(new ChatMessage(
                            rs.getLong("id"),
                            rs.getString("role"),
                            rs.getString("content"),
                            rs.getString("created_at")
                    ));
                }
            }
        }
        return messages;
    }

    /**
     * 记录提取进度
     */
    public void logExtraction(String sessionId, long lastMessageId) throws SQLException {
        String sql = "INSERT INTO extraction_log (session_id, last_message_id) VALUES (?, ?)";
        try (PreparedStatement ps = connection.prepareStatement(sql)) {
            ps.setString(1, sessionId);
            ps.setLong(2, lastMessageId);
            ps.executeUpdate();
        }
    }

    // ==================== 工具方法 ====================

    /**
     * 余弦相似度计算
     */
    static double cosineSimilarity(float[] a, float[] b) {
        if (a.length != b.length) {
            throw new IllegalArgumentException("向量维度不匹配: " + a.length + " vs " + b.length);
        }
        double dot = 0.0, normA = 0.0, normB = 0.0;
        for (int i = 0; i < a.length; i++) {
            dot += a[i] * b[i];
            normA += a[i] * a[i];
            normB += b[i] * b[i];
        }
        double denominator = Math.sqrt(normA) * Math.sqrt(normB);
        return denominator == 0 ? 0 : dot / denominator;
    }

    /**
     * float[] → byte[]（用于 SQLite BLOB 存储）
     */
    static byte[] floatsToBytes(float[] floats) {
        ByteBuffer buffer = ByteBuffer.allocate(floats.length * 4);
        buffer.order(ByteOrder.LITTLE_ENDIAN);
        for (float f : floats) {
            buffer.putFloat(f);
        }
        return buffer.array();
    }

    /**
     * byte[] → float[]（从 SQLite BLOB 反序列化）
     */
    static float[] bytesToFloats(byte[] bytes) {
        ByteBuffer buffer = ByteBuffer.wrap(bytes);
        buffer.order(ByteOrder.LITTLE_ENDIAN);
        float[] floats = new float[bytes.length / 4];
        for (int i = 0; i < floats.length; i++) {
            floats[i] = buffer.getFloat();
        }
        return floats;
    }

    // ==================== 数据结构 ====================

    public record MemoryEntry(int id, String content, double similarity, String createdAt) {}

    public record ChatMessage(long id, String role, String content, String createdAt) {}
}
