@echo off
rem Запуск Perfix с диском QnQ в QEMU.
rem Положите рядом perfix-min.iso и qnq-apps.img (или .zip).
setlocal
cd /d "%~dp0\.."

set "ISO=perfix-min.iso"
set "DISK=qnq-apps.img"

if not exist "%ISO%" (
  echo error: нет %ISO% - скачайте perfix-min.iso с GitHub releases Perfix
  exit /b 1
)

if not exist "%DISK%" (
  if exist "%DISK%.zip" (
    powershell -NoProfile -Command "Expand-Archive -Path '%DISK%.zip' -DestinationPath . -Force"
  ) else (
    echo error: нет %DISK% - см. perfix\disk\README.md
    exit /b 1
  )
)

start "Perfix + QnQ" qemu-system-i386.exe -m 128 ^
  -cdrom "%ISO%" ^
  -drive "file=%DISK%,format=raw,if=ide,index=0" ^
  -boot order=d
