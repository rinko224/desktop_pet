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

rem Load .env file into environment variables
if exist ".env" (
    echo [info] Loading .env ...
    for /f "usebackq tokens=1,* delims==" %%A in (".env") do (
        rem Skip comments and empty lines
        echo %%A| findstr /r "^#" >nul 2>&1 || (
            if not "%%A"=="" if not "%%B"=="" (
                set "%%A=%%B"
            )
        )
    )
    echo [info] .env loaded
) else (
    echo [warn] .env not found, using system env only
)

echo [info] Starting Java Backend...
java -jar "java-backend\target\backend-1.0.0.jar"