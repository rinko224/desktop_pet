package com.desktoppet.backend.dto;

public class ChatStreamChunk {
    private String type; // "text", "emotion", "error"
    private String content;

    public ChatStreamChunk() {}

    public ChatStreamChunk(String type, String content) {
        this.type = type;
        this.content = content;
    }

    public String getType() {
        return type;
    }

    public void setType(String type) {
        this.type = type;
    }

    public String getContent() {
        return content;
    }

    public void setContent(String content) {
        this.content = content;
    }
}
