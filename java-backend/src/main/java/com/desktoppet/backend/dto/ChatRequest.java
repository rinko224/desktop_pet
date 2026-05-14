package com.desktoppet.backend.dto;

import java.util.List;
import java.util.Map;

public class ChatRequest {
    private List<Map<String, String>> messageHistory;
    private String personaName;
    private String sessionId;

    public List<Map<String, String>> getMessageHistory() {
        return messageHistory;
    }

    public void setMessageHistory(List<Map<String, String>> messageHistory) {
        this.messageHistory = messageHistory;
    }

    public String getPersonaName() {
        return personaName;
    }

    public void setPersonaName(String personaName) {
        this.personaName = personaName;
    }

    public String getSessionId() {
        return sessionId;
    }

    public void setSessionId(String sessionId) {
        this.sessionId = sessionId;
    }
}
