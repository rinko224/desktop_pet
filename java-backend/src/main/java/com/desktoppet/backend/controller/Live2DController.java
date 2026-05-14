package com.desktoppet.backend.controller;

import com.desktoppet.backend.service.Live2DService;
import org.springframework.http.MediaType;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.annotation.*;

import java.util.Map;

@RestController
@RequestMapping("/api/live2d")
public class Live2DController {

    private final Live2DService live2DService;

    public Live2DController(Live2DService live2DService) {
        this.live2DService = live2DService;
    }

    @GetMapping(value = "/{costumeId}", produces = MediaType.IMAGE_PNG_VALUE)
    public ResponseEntity<byte[]> getByCostumeId(@PathVariable int costumeId) {
        try {
            byte[] image = live2DService.getLive2DByCostumeId(costumeId);
            return ResponseEntity.ok(image);
        } catch (Exception e) {
            return ResponseEntity.internalServerError().build();
        }
    }

    @GetMapping(value = "/random", produces = MediaType.IMAGE_PNG_VALUE)
    public ResponseEntity<byte[]> getRandom() {
        return getRandomInternal(null);
    }

    @GetMapping(value = "/random/{characterId}", produces = MediaType.IMAGE_PNG_VALUE)
    public ResponseEntity<byte[]> getRandomByCharacter(@PathVariable int characterId) {
        return getRandomInternal(characterId);
    }

    private ResponseEntity<byte[]> getRandomInternal(Integer characterId) {
        try {
            Map<String, Object> result = live2DService.getRandomLive2D(characterId);
            byte[] image = (byte[]) result.get("image");
            return ResponseEntity.ok()
                    .header("X-Costume-Id", String.valueOf(result.get("costumeId")))
                    .header("X-Character-Id", String.valueOf(result.get("characterId")))
                    .body(image);
        } catch (Exception e) {
            return ResponseEntity.internalServerError().build();
        }
    }
}
