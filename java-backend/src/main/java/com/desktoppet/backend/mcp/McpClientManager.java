package com.desktoppet.backend.mcp;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import jakarta.annotation.PostConstruct;
import org.springframework.ai.tool.ToolCallback;
import org.springframework.ai.tool.ToolCallbackProvider;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Component;

import java.util.*;

/**
 * MCP Client Manager
 *
 * 统一管理所有通过 Spring AI MCP Client 自动发现的 MCP 工具。
 * 提供以下核心能力：
 * 1. 获取所有已注册工具的定义（转换为 OpenAI 兼容的 tools 格式）
 * 2. 根据工具名称路由并执行工具调用
 * 3. 检查工具是否可用
 *
 * Spring AI 自动配置会扫描 application.properties 中声明的 MCP Server 连接，
 * 并通过 ToolCallbackProvider 将发现的工具暴露为 ToolCallback 实例。
 */
@Component
public class McpClientManager {

    private final ObjectMapper objectMapper = new ObjectMapper();

    /**
     * Spring AI 自动注入的 ToolCallbackProvider
     * 如果 MCP Server 未连接（如 Python 端未启动），此 bean 可能不存在
     */
    @Autowired(required = false)
    private ToolCallbackProvider toolCallbackProvider;

    /**
     * 工具名称 -> ToolCallback 映射（启动时构建）
     */
    private final Map<String, ToolCallback> toolCallbackMap = new LinkedHashMap<>();

    @PostConstruct
    public void init() {
        if (toolCallbackProvider == null) {
            System.out.println("[McpClientManager] ToolCallbackProvider 未注入（MCP Server 可能未连接）");
            return;
        }

        try {
            ToolCallback[] callbacks = toolCallbackProvider.getToolCallbacks();
            for (ToolCallback cb : callbacks) {
                String name = cb.getToolDefinition().name();
                toolCallbackMap.put(name, cb);
                System.out.println("[McpClientManager] 已注册工具: " + name);
            }
            System.out.println("[McpClientManager] 共注册 " + toolCallbackMap.size() + " 个 MCP 工具");
        } catch (Exception e) {
            System.err.println("[McpClientManager] 初始化工具列表失败: " + e.getMessage());
        }
    }

    /**
     * 检查是否有任何 MCP 工具可用
     */
    public boolean hasTools() {
        return !toolCallbackMap.isEmpty();
    }

    /**
     * 获取所有工具名称
     */
    public Set<String> getToolNames() {
        return toolCallbackMap.keySet();
    }

    /**
     * 将所有已注册工具转换为 OpenAI 兼容的 tools JSON 格式。
     * 用于附加到 LLM API 请求体的 "tools" 字段。
     *
     * 格式示例:
     * [
     *   {
     *     "type": "function",
     *     "function": {
     *       "name": "set_expression",
     *       "description": "更改桌宠当前的 Live2D 表情",
     *       "parameters": { ... }
     *     }
     *   }
     * ]
     */
    public List<Map<String, Object>> getToolsAsLlmFormat() {
        List<Map<String, Object>> tools = new ArrayList<>();

        for (ToolCallback cb : toolCallbackMap.values()) {
            var toolDef = cb.getToolDefinition();

            Map<String, Object> function = new LinkedHashMap<>();
            function.put("name", toolDef.name());
            function.put("description", toolDef.description());

            // inputSchema 转为 Map 格式
            try {
                String inputSchemaJson = toolDef.inputSchema();
                if (inputSchemaJson != null && !inputSchemaJson.isBlank()) {
                    Map<String, Object> params = objectMapper.readValue(inputSchemaJson, Map.class);
                    function.put("parameters", params);
                } else {
                    function.put("parameters", Map.of("type", "object", "properties", Map.of()));
                }
            } catch (Exception e) {
                function.put("parameters", Map.of("type", "object", "properties", Map.of()));
            }

            Map<String, Object> tool = new LinkedHashMap<>();
            tool.put("type", "function");
            tool.put("function", function);

            tools.add(tool);
        }

        return tools;
    }

    /**
     * 执行指定工具调用
     *
     * @param toolName  工具名称
     * @param arguments 工具参数 (JSON 字符串)
     * @return 工具执行结果文本
     * @throws IllegalArgumentException 如果工具不存在
     */
    public String executeTool(String toolName, String arguments) {
        ToolCallback callback = toolCallbackMap.get(toolName);
        if (callback == null) {
            throw new IllegalArgumentException("Unknown MCP tool: " + toolName);
        }

        try {
            System.out.println("[McpClientManager] 执行工具: " + toolName + ", 参数: " + arguments);
            String result = callback.call(arguments);
            System.out.println("[McpClientManager] 工具执行结果: " + result);
            return result;
        } catch (Exception e) {
            String errorMsg = "Tool execution failed [" + toolName + "]: " + e.getMessage();
            System.err.println("[McpClientManager] " + errorMsg);
            return errorMsg;
        }
    }

    /**
     * 刷新工具列表（重新从 MCP Server 获取）
     * 可在 MCP Server 重启后调用
     */
    public void refreshTools() {
        toolCallbackMap.clear();
        init();
    }
}
