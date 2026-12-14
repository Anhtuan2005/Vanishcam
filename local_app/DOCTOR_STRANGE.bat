@echo off
setlocal
cd /d "%~dp0"
if exist "dist\VanishCam\VanishCam.exe" (
  "dist\VanishCam\VanishCam.exe" --mode mystic %*
) else (
  call "AVVIA_LOCALE.bat" --mode mystic %*
)
