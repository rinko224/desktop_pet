@echo off
cd /d "%~dp0"

set "CSC=C:\Windows\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
if not exist "%CSC%" (
    echo [Error] .NET Framework 4 csc.exe not found: %CSC%
    exit /b 1
)

echo [Info] Compiling DesktopPet.exe ...
"%CSC%" /nologo /target:winexe /optimize+ /win32icon:launcher\app.ico /out:DesktopPet.exe launcher\DesktopPetLauncher.cs /reference:System.Windows.Forms.dll
if %ERRORLEVEL% NEQ 0 (
    echo [Error] Build failed!
    exit /b 1
)

echo [Info] Build succeeded: %~dp0DesktopPet.exe
