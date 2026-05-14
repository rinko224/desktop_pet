@echo off
chcp 65001 >nul
cd /d "%~dp0"

if not exist "java-backend\target\backend-1.0.0.jar" (
    echo [error] can't find java backend, please compile it first:
    echo   cd java-backend
    echo   mvn package -DskipTests
    pause
    exit /b 1
)

echo [info] Starting Java Backend...
java -jar "java-backend\target\backend-1.0.0.jar"