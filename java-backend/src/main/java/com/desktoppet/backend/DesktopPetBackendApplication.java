package com.desktoppet.backend;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;
import org.springframework.scheduling.annotation.EnableAsync;

@SpringBootApplication
@EnableAsync
public class DesktopPetBackendApplication {
    public static void main(String[] args) {
        SpringApplication.run(DesktopPetBackendApplication.class, args);
    }
}
