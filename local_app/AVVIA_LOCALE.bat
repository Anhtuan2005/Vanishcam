@echo off
setlocal
cd /d "%~dp0\.."

set "VENV_DIR=.venv-local"
set "VENV_PY=%VENV_DIR%\Scripts\python.exe"

if not exist "%VENV_PY%" (
  echo [Vanish Lab] Creating the local Python environment...
  where py >nul 2>nul
  if not errorlevel 1 (
    py -3 -m venv "%VENV_DIR%"
  ) else (
    python -m venv "%VENV_DIR%"
  )
  if errorlevel 1 goto :error
)

rem Migrate the old CPU-only wheel in the project venv; never change system Python.
"%VENV_PY%" -m pip show onnxruntime >nul 2>nul
if not errorlevel 1 (
  "%VENV_PY%" -m pip uninstall -y onnxruntime onnxruntime-directml
  if errorlevel 1 goto :error
)
"%VENV_PY%" -c "import cv2, mediapipe, numpy, pyvirtualcam, pygame, PySide6, onnxruntime, psutil, pygrabber; assert 'DmlExecutionProvider' in onnxruntime.get_available_providers()" >nul 2>nul
if errorlevel 1 (
  echo [Vanish Lab] Installing required components. Internet is needed only this time...
  "%VENV_PY%" -m pip install --upgrade pip
  if errorlevel 1 goto :error
  "%VENV_PY%" -m pip install -r "local_app\requirements.txt"
  if errorlevel 1 goto :error
)

echo [Vanish Lab] Starting the webcam...
if not exist "local_app\models\rtmdet-ins_tiny_640x640_top20.onnx" (
  echo Missing person-selection model. Run local_app\SETUP_MODELS.bat first.
  goto :error
)
"%VENV_PY%" -B -c "from local_app.identity_assets import verify_models; verify_models()"
if errorlevel 1 goto :error
"%VENV_PY%" "local_app\vanish_cam.py" %*
if errorlevel 1 goto :error
exit /b 0

:error
echo.
echo Unable to start Vanish Lab. See local_app\README.md for common solutions.
pause
exit /b 1
